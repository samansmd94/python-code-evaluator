"""Deterministic tests for durable evaluation recovery."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.app.models import EvaluationRun, Exercise, Submission, TestSuite
from backend.app.services.evaluation_recovery_service import (
    EXECUTION_LEASE_SECONDS,
    INTERRUPTION_MESSAGE,
    LEGACY_ORPHAN_RECOVERY_AGE_SECONDS,
    EvaluationRecoveryService,
)
from backend.app.seed import seed_initial_data


def _catalog_submission(session: Session, *, created_at: datetime) -> Submission:
    exercise = session.scalar(select(Exercise).where(Exercise.slug == "addition"))
    suite = session.scalar(select(TestSuite).where(TestSuite.slug == "addition-default-v1"))
    submission = Submission(
        exercise_id=exercise.id,
        test_suite_id=suite.id,
        source_code="def add(a, b): return a + b",
        created_at=created_at,
    )
    session.add(submission)
    session.flush()
    return submission


def test_expired_runs_recover_idempotently_and_fresh_leases_stay_active(
    migrated_database, database_url
):
    from backend.app.database import create_database_engine, create_session_factory

    engine = create_database_engine(database_url)
    factory = create_session_factory(engine)
    now = datetime(2026, 10, 10, 12, tzinfo=timezone.utc)
    try:
        with factory() as session:
            seed_initial_data(session)
            expired_submission = _catalog_submission(session, created_at=now)
            expired = EvaluationRun(
                submission_id=expired_submission.id,
                status="running",
                total_tests=0,
                passed_tests=0,
                failed_tests=0,
                error_tests=0,
                success_rate=None,
                duration_ms=0,
                execution_owner="owner-expired",
                lease_expires_at=now - timedelta(seconds=1),
            )
            fresh_submission = _catalog_submission(session, created_at=now)
            fresh = EvaluationRun(
                submission_id=fresh_submission.id,
                status="running",
                total_tests=0,
                passed_tests=0,
                failed_tests=0,
                error_tests=0,
                success_rate=None,
                duration_ms=0,
                execution_owner="owner-fresh",
                lease_expires_at=now + timedelta(seconds=EXECUTION_LEASE_SECONDS),
            )
            session.add_all([expired, fresh])
            session.commit()
            expired_id, fresh_id = expired.id, fresh.id

        with factory() as session:
            count = EvaluationRecoveryService().recover(session, now=now)
            assert count == 1
        with factory() as session:
            recovered = session.get(EvaluationRun, expired_id)
            active = session.get(EvaluationRun, fresh_id)
            assert recovered.status == "interrupted"
            assert recovered.failure_message == INTERRUPTION_MESSAGE
            assert (recovered.total_tests, recovered.passed_tests, recovered.failed_tests, recovered.error_tests) == (0, 0, 0, 0)
            assert recovered.success_rate is None
            assert recovered.execution_owner is None
            assert recovered.lease_expires_at is None
            assert recovered.test_results == []
            assert active.status == "running"
            assert active.execution_owner == "owner-fresh"
            assert EvaluationRecoveryService().recover(session, now=now) == 0
    finally:
        engine.dispose()


def test_legacy_orphans_reconcile_once_without_changing_original_timestamp(
    migrated_database, database_url
):
    from backend.app.database import create_database_engine, create_session_factory

    engine = create_database_engine(database_url)
    factory = create_session_factory(engine)
    now = datetime(2026, 10, 10, 12, tzinfo=timezone.utc)
    old_time = now - timedelta(seconds=LEGACY_ORPHAN_RECOVERY_AGE_SECONDS + 2)
    fresh_time = now - timedelta(seconds=LEGACY_ORPHAN_RECOVERY_AGE_SECONDS - 2)
    try:
        with factory() as session:
            seed_initial_data(session)
            old = _catalog_submission(session, created_at=old_time)
            fresh = _catalog_submission(session, created_at=fresh_time)
            old_id, fresh_id = old.id, fresh.id
            session.commit()
        with factory() as session:
            assert EvaluationRecoveryService().recover(session, now=now) == 1
        with factory() as session:
            old_run = session.scalar(
                select(EvaluationRun).where(EvaluationRun.submission_id == old_id)
            )
            assert old_run.status == "interrupted"
            assert old_run.created_at.replace(tzinfo=timezone.utc) == old_time
            assert old_run.success_rate is None
            assert old_run.test_results == []
            assert session.scalar(
                select(func.count(EvaluationRun.id)).where(
                    EvaluationRun.submission_id == old_id
                )
            ) == 1
            assert session.scalar(
                select(EvaluationRun.id).where(EvaluationRun.submission_id == fresh_id)
            ) is None
            assert EvaluationRecoveryService().recover(session, now=now) == 0
    finally:
        engine.dispose()


def test_concurrent_recovery_creates_only_one_legacy_evaluation(
    migrated_database, database_url
):
    from backend.app.database import create_database_engine, create_session_factory

    engine = create_database_engine(database_url)
    factory = create_session_factory(engine)
    now = datetime(2026, 10, 10, 12, tzinfo=timezone.utc)
    barrier = Barrier(2)
    try:
        with factory() as session:
            seed_initial_data(session)
            submission = _catalog_submission(
                session,
                created_at=now - timedelta(seconds=LEGACY_ORPHAN_RECOVERY_AGE_SECONDS + 10),
            )
            submission_id = submission.id
            session.commit()

        def recover_together() -> int:
            with factory() as session:
                barrier.wait(timeout=3)
                return EvaluationRecoveryService().recover(session, now=now)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _index: recover_together(), range(2)))
        assert sum(results) == 1
        with factory() as session:
            assert session.scalar(
                select(func.count(EvaluationRun.id)).where(
                    EvaluationRun.submission_id == submission_id
                )
            ) == 1
    finally:
        engine.dispose()
