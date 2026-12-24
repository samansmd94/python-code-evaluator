"""Startup recovery compatibility tests against temporary 0005/0006 databases."""

from datetime import datetime, timedelta, timezone

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from backend.app.database import create_database_engine, create_session_factory
from backend.app.main import create_app
from backend.app.models import (
    CustomEvaluation,
    EvaluationRun,
    Exercise,
    Submission,
    TestSuite,
)
from backend.app.schemas import CustomEvaluationCreate, CustomExecutionOutcome
from backend.app.seed import seed_initial_data
from backend.app.services.custom_evaluation_service import CustomEvaluationService
from backend.app.services.custom_validation_service import prepare_custom_evaluation
from backend.tests.conftest import ALEMBIC_CONFIG


SOURCE = "def double(value):\n    return value * 2\n"
NOW = datetime.now(timezone.utc)


def _request():
    return CustomEvaluationCreate(
        name="Startup recovery test",
        source_code=SOURCE,
        function_name="double",
        test_cases=[
            {"name": "double one", "args": [1], "kwargs": {}, "expected": 2}
        ],
    )


def _create_custom(app, *, created_at, complete=False):
    service = app.state.custom_evaluation_service
    prepared = prepare_custom_evaluation(_request())
    with app.state.session_factory() as session:
        lease = service.create(session, prepared, now=created_at)
    if complete:
        with app.state.session_factory() as session:
            service.finalize(
                session,
                lease,
                [
                    CustomExecutionOutcome(
                        case_index=1,
                        status="returned",
                        actual=2,
                        duration_ms=1,
                    )
                ],
                duration_ms=3,
                now=created_at + timedelta(seconds=1),
            )
    return lease.evaluation_id


def _read_custom(app, evaluation_id):
    with app.state.session_factory() as session:
        row = session.get(CustomEvaluation, evaluation_id)
        return {
            "status": row.status,
            "owner": row.execution_owner,
            "lease": row.lease_expires_at,
            "total": row.total_tests,
            "success_rate": row.success_rate,
            "failure_message": row.failure_message,
            "completed_at": row.completed_at,
            "source": row.source_code,
            "snapshot": row.test_cases_snapshot,
            "result_count": len(row.test_results),
        }


def _downgrade_to_0005(database_url):
    config = Config(str(ALEMBIC_CONFIG))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.downgrade(config, "0005_durable_evaluation_lifecycle")


def _add_expired_official_run(session: Session, timestamp):
    seed_initial_data(session)
    exercise = session.scalar(select(Exercise).where(Exercise.slug == "addition"))
    suite = session.scalar(
        select(TestSuite).where(TestSuite.slug == "addition-default-v1")
    )
    submission = Submission(
        exercise_id=exercise.id,
        test_suite_id=suite.id,
        source_code="def add(a, b): return a + b",
        created_at=timestamp,
    )
    run = EvaluationRun(
        submission=submission,
        status="running",
        total_tests=0,
        passed_tests=0,
        failed_tests=0,
        error_tests=0,
        success_rate=None,
        duration_ms=0,
        execution_owner="official-owner",
        lease_expires_at=timestamp - timedelta(seconds=1),
    )
    session.add(run)
    session.commit()
    return run.id


def test_revision_0005_startup_skips_custom_recovery_and_keeps_official_recovery(
    migrated_database,
):
    _downgrade_to_0005(migrated_database)
    app = create_app(migrated_database, seed_data=False)
    created = NOW - timedelta(minutes=5)
    with app.state.session_factory() as session:
        official_run_id = _add_expired_official_run(session, created)

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

    with app.state.session_factory() as session:
        run = session.get(EvaluationRun, official_run_id)
        assert run.status == "interrupted"
        assert run.execution_owner is None
        assert run.lease_expires_at is None
    assert not inspect(app.state.engine).has_table("custom_evaluations")


def test_revision_0006_startup_recovers_expired_custom_record_idempotently(
    migrated_database,
):
    app = create_app(migrated_database, seed_data=False)
    created = NOW - timedelta(hours=1)
    evaluation_id = _create_custom(app, created_at=created)
    before = _read_custom(app, evaluation_id)
    assert before["status"] == "running"

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
    recovered = _read_custom(app, evaluation_id)
    assert recovered["status"] == "interrupted"
    assert recovered["owner"] is None
    assert recovered["lease"] is None
    assert recovered["total"] == 0
    assert recovered["success_rate"] is None
    assert recovered["result_count"] == 0
    assert recovered["source"] == SOURCE
    assert recovered["snapshot"] == before["snapshot"]
    assert recovered["failure_message"]
    first_completed_at = recovered["completed_at"]

    second_app = create_app(migrated_database, seed_data=False)
    with TestClient(second_app) as client:
        assert client.get("/health").status_code == 200
    second = _read_custom(second_app, evaluation_id)
    assert second["status"] == "interrupted"
    assert second["completed_at"] == first_completed_at
    assert second["result_count"] == 0


def test_revision_0006_startup_preserves_fresh_running_and_terminal_records(
    migrated_database,
):
    app = create_app(migrated_database, seed_data=False)
    completed_id = _create_custom(
        app, created_at=NOW - timedelta(hours=1), complete=True
    )
    fresh_id = _create_custom(app, created_at=datetime.now(timezone.utc))
    fresh_before = _read_custom(app, fresh_id)
    completed_before = _read_custom(app, completed_id)

    with TestClient(app) as client:
        assert client.get("/health").status_code == 200

    fresh_after = _read_custom(app, fresh_id)
    completed_after = _read_custom(app, completed_id)
    assert fresh_after["status"] == "running"
    assert fresh_after["owner"] == fresh_before["owner"]
    assert fresh_after["lease"] == fresh_before["lease"]
    assert completed_after == completed_before


def test_custom_startup_database_errors_are_not_suppressed(
    migrated_database, monkeypatch
):
    app = create_app(migrated_database, seed_data=False)

    def database_failure(_self, _session, *, now=None):
        raise OperationalError("UPDATE custom_evaluations", {}, RuntimeError("disk error"))

    monkeypatch.setattr(CustomEvaluationService, "recover", database_failure)
    with pytest.raises(OperationalError):
        with TestClient(app):
            pass
