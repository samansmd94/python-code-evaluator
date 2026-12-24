"""Unified read APIs use temporary databases and never execute submitted code."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from backend.app.main import create_app
from backend.app.models import CustomEvaluation, EvaluationRun, Exercise, Submission, TestSuite
from backend.app.services.unified_evaluation_service import get_unified_dashboard


def _custom(name, created, status="completed", passed=1, failed=0, errors=0):
    running = status == "running"
    total = passed + failed + errors
    return CustomEvaluation(
        name=name, source_code="def f(): return 1", function_name="f", function_signature="f()",
        comparison_mode="exact", tolerance=None,
        test_cases_snapshot=[{"name": "case", "args": [], "kwargs": {}, "expected": 1}] * max(total, 1),
        planned_test_count=max(total, 1), status=status, total_tests=total, passed_tests=passed,
        failed_tests=failed, error_tests=errors, success_rate=passed / total * 100 if total else None,
        duration_ms=10, created_at=created, completed_at=None if running else created,
        execution_owner="fixture-owner" if running else None,
        lease_expires_at=created + timedelta(hours=1) if running else None,
    )


def _official(session, created, *, status="completed", passed=2, failed=1, errors=1):
    exercise = session.scalar(select(Exercise).where(Exercise.slug == "addition"))
    suite = session.scalar(select(TestSuite).where(TestSuite.exercise_id == exercise.id))
    submission = Submission(exercise_id=exercise.id, test_suite_id=suite.id, source_code="# fixture")
    session.add(submission)
    session.add(EvaluationRun(submission=submission, status=status, total_tests=passed + failed + errors,
        passed_tests=passed, failed_tests=failed, error_tests=errors,
        success_rate=passed / (passed + failed + errors) * 100 if passed + failed + errors else None,
        duration_ms=4, created_at=created))


def test_unified_empty_and_validation(migrated_database):
    with TestClient(create_app(migrated_database)) as client:
        assert client.get("/api/evaluation-history").json() == {"items": [], "total": 0, "limit": 20, "offset": 0}
        dashboard = client.get("/api/analytics/unified-dashboard?range=30d&kind=custom").json()
        assert len(dashboard["activity"]) == 30
        assert dashboard["overview"]["overall_test_pass_rate"] is None
        assert [x["metrics"]["total_evaluations"] for x in dashboard["kind_breakdown"]] == [0, 0]
        for query in ("kind=other", "status=bad", "limit=101", "offset=-1", "start_date=2026-02-02&end_date=2026-02-01"):
            assert client.get(f"/api/evaluation-history?{query}").status_code == 422
        assert client.get("/api/analytics/unified-dashboard?range=90d").status_code == 422


def test_unified_reads_work_on_legacy_schema(migrated_database):
    config = Config("backend/alembic.ini")
    command.downgrade(config, "0005_durable_evaluation_lifecycle")
    app = create_app(migrated_database)
    with TestClient(app) as client:
        with app.state.session_factory() as session:
            _official(session, datetime.now(timezone.utc))
            session.commit()
        assert client.get("/api/evaluation-history").json()["total"] == 1
        assert client.get("/api/evaluation-history?kind=custom").json()["total"] == 0
        overview = client.get("/api/analytics/unified-dashboard").json()["overview"]
        assert overview["official_evaluations"] == 1
        assert overview["custom_evaluations"] == 0


def test_unified_history_mixed_filters_pagination_and_private_fields(migrated_database):
    app = create_app(migrated_database)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    with TestClient(app) as client:
        with app.state.session_factory() as session:
            _official(session, now)
            session.add(_custom("Custom 100%", now, passed=1, failed=1, errors=1))
            session.add(_custom("Interrupted", now - timedelta(days=1), "interrupted", 0, 0, 0))
            session.add(_custom("Running", now - timedelta(days=2), "running", 0, 0, 0))
            session.commit()
        page = client.get("/api/evaluation-history?limit=2").json()
        assert page["total"] == 4
        assert [(x["kind"], x["id"]) for x in page["items"]] == [("custom", 1), ("official", 1)]
        assert page["items"][0]["success_rate"] == pytest.approx(100 / 3)
        assert page["items"][1]["success_rate"] == 50
        assert page["items"][1]["completed_at"] is None
        assert not {"source_code", "test_cases_snapshot", "execution_owner", "lease_expires_at", "actual_output"} & page["items"][0].keys()
        second = client.get("/api/evaluation-history?limit=2&offset=2").json()
        assert [x["status"] for x in second["items"]] == ["interrupted", "running"]
        assert all(x["success_rate"] is None for x in second["items"])
        assert client.get("/api/evaluation-history?kind=official").json()["total"] == 1
        assert client.get("/api/evaluation-history?kind=custom&search=100%25").json()["total"] == 1
        assert client.get("/api/evaluation-history?status=running&status=interrupted").json()["total"] == 2
        day = now.date().isoformat()
        assert client.get(f"/api/evaluation-history?start_date={day}&end_date={day}").json()["total"] == 2
        assert client.get("/api/evaluation-history?sort=oldest").json()["items"][0]["status"] == "running"
        assert client.get("/api/evaluations").json()["total"] == 1
        assert client.get("/api/custom-evaluations/1").status_code == 200


def test_unified_dashboard_weighted_counts_and_utc_boundaries(migrated_database):
    app = create_app(migrated_database)
    today = datetime.now(timezone.utc).date()
    midnight = datetime.combine(today, datetime.min.time(), timezone.utc)
    with TestClient(app) as client:
        with app.state.session_factory() as session:
            _official(session, midnight, passed=2, failed=1, errors=1)
            session.add(_custom("Mixed", midnight - timedelta(days=6), passed=1, failed=1, errors=0))
            session.add(_custom("Interrupted", midnight - timedelta(days=7), "interrupted", 0, 0, 0))
            session.add(_custom("Running", midnight + timedelta(hours=1), "running", 0, 0, 0))
            session.commit()
        seven = client.get("/api/analytics/unified-dashboard?range=7d").json()
        assert seven["overview"]["total_evaluations"] == 3
        assert seven["overview"]["completed_evaluations"] == 2
        assert seven["overview"]["running_evaluations"] == 1
        assert seven["overview"]["cases_with_recorded_outcomes"] == 6
        assert seven["overview"]["overall_test_pass_rate"] == 50
        assert seven["activity"][0]["evaluations"] == 1
        assert seven["activity"][-1]["evaluations"] == 2
        custom = client.get("/api/analytics/unified-dashboard?range=30d&kind=custom").json()
        assert custom["overview"]["total_evaluations"] == 3
        assert custom["overview"]["interrupted_evaluations"] == 1
        assert custom["overview"]["terminal_failure_evaluations"] == 1
        assert custom["overview"]["overall_test_pass_rate"] == 50
        assert all(row["kind"] == "custom" for row in custom["recent_evaluations"])
        with app.state.session_factory() as session:
            result = get_unified_dashboard(session, "7d", "all", today=today)
            assert result.overview.total_evaluations == 3
