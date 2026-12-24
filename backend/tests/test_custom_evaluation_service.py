"""Durable custom lifecycle tests using only mocked execution outcomes."""

from datetime import datetime, timedelta, timezone
import sqlite3

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.database import create_database_engine
from backend.app.models import (
    CustomEvaluation,
    CustomTestResult,
    EvaluationRun,
    Submission,
)
from backend.app.schemas import CustomEvaluationCreate, CustomExecutionOutcome
from backend.app.services.custom_evaluation_service import (
    ActiveCustomEvaluationError,
    CustomEvaluationLease,
    CustomEvaluationNotFoundError,
    CustomEvaluationOutcomeError,
    CustomEvaluationSessionError,
    CustomEvaluationService,
    CustomEvaluationTransitionError,
)
from backend.app.services.custom_validation_service import prepare_custom_evaluation


NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
SOURCE = "def calculate(value=1, *, label=None):\n    return value\n"


def _prepared(*, comparison=None, cases=None):
    request = CustomEvaluationCreate(
        name="Lifecycle fixture",
        original_filename="calculator.py",
        source_code=SOURCE,
        function_name="calculate",
        comparison=comparison or {"mode": "exact"},
        test_cases=cases
        or [
            {"name": "first", "args": [1], "kwargs": {}, "expected": 1},
            {
                "name": "second explicit null",
                "args": [],
                "kwargs": {"label": None},
                "expected": None,
            },
        ],
    )
    return prepare_custom_evaluation(request)


@pytest.fixture
def engine(migrated_database):
    database_engine = create_database_engine(migrated_database)
    yield database_engine
    database_engine.dispose()


def _returned(index: int, actual, duration: int = 2):
    return CustomExecutionOutcome(
        case_index=index, status="returned", actual=actual, duration_ms=duration
    )


def test_creation_commits_complete_snapshot_before_mocked_external_work(engine):
    service = CustomEvaluationService()
    prepared = _prepared()
    original_snapshot = [dict(case) for case in prepared.test_cases_snapshot]

    with Session(engine) as session:
        lease = service.create(session, prepared, now=NOW)
        assert not session.in_transaction()

        # This callback is a mock boundary only; no source is executed.
        def mocked_external_work():
            assert not session.in_transaction()
            with Session(engine) as independent:
                stored = independent.get(CustomEvaluation, lease.evaluation_id)
                assert stored is not None
                assert stored.status == "running"
                assert stored.total_tests == 0
                assert stored.success_rate is None
                assert stored.execution_owner == lease.execution_owner
                assert stored.lease_expires_at.replace(tzinfo=timezone.utc) == (
                    NOW + timedelta(seconds=120)
                )
                assert stored.test_results == []

        prepared.test_cases_snapshot[0]["expected"] = "mutated after create"
        mocked_external_work()

        with Session(engine) as independent:
            stored = independent.get(CustomEvaluation, lease.evaluation_id)
            assert stored.test_cases_snapshot == original_snapshot
            assert stored.source_code == SOURCE
            assert stored.function_signature == "calculate(value=1, *, label=None)"


def test_finalize_uses_saved_snapshot_comparison_and_aggregates_atomically(engine):
    service = CustomEvaluationService()
    prepared = _prepared(
        comparison={"mode": "tolerance", "tolerance": 0.02},
        cases=[
            {"name": "near value", "args": [1], "kwargs": {}, "expected": 1.0},
            {"name": "wrong value", "args": [2], "kwargs": {}, "expected": 5},
            {"name": "returned null", "args": [], "kwargs": {}, "expected": None},
            {
                "name": "case runtime error",
                "args": [],
                "kwargs": {"label": "error"},
                "expected": 9,
            },
        ],
    )
    with Session(engine) as session:
        lease = service.create(session, prepared, now=NOW)
        prepared.test_cases_snapshot[0]["expected"] = -100
        report = service.finalize(
            session,
            lease,
            [
                _returned(1, 1.01, duration=4),
                _returned(2, 4),
                _returned(3, None),
                CustomExecutionOutcome(
                    case_index=4,
                    status="runtime_error",
                    actual=None,
                    duration_ms=7,
                ),
            ],
            duration_ms=25,
            now=NOW + timedelta(seconds=1),
        )

        assert report.status == "completed"
        assert (report.total_tests, report.passed_tests, report.failed_tests) == (4, 2, 1)
        assert report.error_tests == 1
        assert report.success_rate == 50.0
        assert [row.case_index for row in report.test_results] == [1, 2, 3, 4]
        assert [row.status for row in report.test_results] == [
            "passed",
            "failed",
            "passed",
            "runtime_error",
        ]
        assert report.test_results[2].actual_output is None
        assert report.test_results[2].status == "passed"
        assert report.test_results[3].actual_output is None
        assert report.test_results[3].status == "runtime_error"
        assert report.test_results[3].error_message
        assert report.test_results[0].expected_output == 1.0
        assert report.test_cases_snapshot[0]["expected"] == 1.0
        assert "execution_owner" not in report.model_dump()
        assert "lease_expires_at" not in report.model_dump()
        assert report.completed_at.replace(tzinfo=timezone.utc) == (
            NOW + timedelta(seconds=1)
        )

        with Session(engine) as independent:
            saved = independent.get(CustomEvaluation, lease.evaluation_id)
            assert saved.status == "completed"
            assert saved.execution_owner is None
            assert saved.lease_expires_at is None
            assert independent.query(CustomTestResult).filter_by(
                custom_evaluation_id=lease.evaluation_id
            ).count() == 4
            assert independent.query(Submission).count() == 0
            assert independent.query(EvaluationRun).count() == 0


@pytest.mark.parametrize("bad_outcomes", [
    [_returned(1, 1), _returned(1, 2)],
    [_returned(1, 1)],
    [_returned(1, 1), _returned(3, 2)],
    [{"case_index": 1, "status": "not-a-status", "actual": 1, "duration_ms": 1}],
    [{"case_index": 1, "status": "runtime_error", "actual": 1, "duration_ms": 1}, _returned(2, None)],
    [_returned(1, object()), _returned(2, None)],
    [_returned(1, float("nan")), _returned(2, None)],
    [_returned(1, "x" * 8193), _returned(2, None)],
])
def test_invalid_or_incomplete_outcomes_leave_run_running(engine, bad_outcomes):
    service = CustomEvaluationService()
    with Session(engine) as session:
        lease = service.create(session, _prepared(), now=NOW)
        with pytest.raises(CustomEvaluationOutcomeError):
            service.finalize(session, lease, bad_outcomes, duration_ms=10, now=NOW)
        with Session(engine) as independent:
            run = independent.get(CustomEvaluation, lease.evaluation_id)
            assert run.status == "running"
            assert run.total_tests == 0
            assert run.success_rate is None
            assert run.test_results == []


def test_wrong_owner_and_duplicate_finalization_are_rejected(engine):
    service = CustomEvaluationService()
    with Session(engine) as session:
        lease = service.create(session, _prepared(), now=NOW)
        wrong_owner = CustomEvaluationLease(lease.evaluation_id, "not-the-owner")
        with pytest.raises(CustomEvaluationTransitionError):
            service.finalize(
                session, wrong_owner, [_returned(1, 1), _returned(2, None)],
                duration_ms=5, now=NOW,
            )
        service.finalize(
            session, lease, [_returned(1, 1), _returned(2, None)],
            duration_ms=5, now=NOW,
        )
    with Session(engine) as duplicate_session:
        with pytest.raises(CustomEvaluationTransitionError):
            service.finalize(
                duplicate_session, lease,
                [_returned(1, 1), _returned(2, None)], duration_ms=5, now=NOW,
            )


def test_final_result_insert_failure_rolls_back_transition_and_all_rows(engine):
    service = CustomEvaluationService()
    with Session(engine) as session:
        lease = service.create(session, _prepared(), now=NOW)

        def fail_second_result(_mapper, _connection, target):
            if target.case_index == 2:
                raise RuntimeError("simulated persistence failure")

        event.listen(CustomTestResult, "before_insert", fail_second_result)
        try:
            with pytest.raises(RuntimeError, match="simulated persistence failure"):
                service.finalize(
                    session,
                    lease,
                    [_returned(1, 1), _returned(2, None)],
                    duration_ms=10,
                    now=NOW,
                )
        finally:
            event.remove(CustomTestResult, "before_insert", fail_second_result)

        with Session(engine) as independent:
            saved = independent.get(CustomEvaluation, lease.evaluation_id)
            assert saved.status == "running"
            assert saved.execution_owner == lease.execution_owner
            assert saved.total_tests == 0
            assert saved.success_rate is None
            assert independent.query(CustomTestResult).filter_by(
                custom_evaluation_id=lease.evaluation_id
            ).count() == 0


@pytest.mark.parametrize(
    ("status", "expected_failure"),
    [
        ("timed_out", "time limit"),
        ("output_limit", "output limit"),
        ("infrastructure_error", "unavailable"),
        ("internal_error", "could not be completed"),
    ],
)
def test_run_level_failures_have_safe_messages_and_no_fabricated_results(
    engine, status, expected_failure
):
    service = CustomEvaluationService()
    with Session(engine) as session:
        lease = service.create(session, _prepared(), now=NOW)
        report = service.fail(
            session, lease, status=status, duration_ms=12, now=NOW
        )
        assert report.status == status
        assert report.failure_message is not None
        assert expected_failure in report.failure_message
        assert report.total_tests == 0
        assert report.passed_tests == report.failed_tests == report.error_tests == 0
        assert report.success_rate is None
        assert report.test_results == []


def test_invalid_submission_status_preserves_recorded_case_outcomes(engine):
    service = CustomEvaluationService()
    with Session(engine) as session:
        lease = service.create(session, _prepared(), now=NOW)
        report = service.finalize(
            session,
            lease,
            [
                CustomExecutionOutcome(
                    case_index=1,
                    status="syntax_error",
                    actual=None,
                    duration_ms=1,
                ),
                _returned(2, None),
            ],
            duration_ms=5,
            now=NOW,
        )
        assert report.status == "invalid_submission"
        assert report.total_tests == 2
        assert report.error_tests == 1
        assert report.success_rate == 50.0


def test_expired_recovery_is_idempotent_preserves_snapshot_and_rejects_late_results(engine):
    service = CustomEvaluationService()
    prepared = _prepared()
    expected_snapshot = [dict(case) for case in prepared.test_cases_snapshot]
    with Session(engine) as session:
        lease = service.create(session, prepared, now=NOW)
        expired_at = NOW + timedelta(seconds=121)
        assert service.recover(session, now=expired_at) == 1
        assert service.recover(session, now=expired_at) == 0
        recovered = service.get_report(session, lease.evaluation_id)
        assert recovered.status == "interrupted"
        assert recovered.test_cases_snapshot == expected_snapshot
        assert recovered.total_tests == 0
        assert recovered.success_rate is None
        assert recovered.test_results == []
        assert recovered.failure_message == (
            "Execution ended before an evaluation report was saved."
        )
        assert recovered.completed_at.replace(tzinfo=timezone.utc) == expired_at
    with Session(engine) as late_session:
        with pytest.raises(CustomEvaluationTransitionError):
            service.finalize(
                late_session, lease, [_returned(1, 1), _returned(2, None)],
                duration_ms=10, now=expired_at,
            )


def test_fresh_lease_is_not_recovered_and_report_lookup_is_service_scoped(engine):
    service = CustomEvaluationService()
    with Session(engine) as session:
        lease = service.create(session, _prepared(), now=NOW)
        assert service.recover(session, now=NOW + timedelta(seconds=119)) == 0
        report = service.get_report(session, lease.evaluation_id)
        assert report.status == "running"
        with pytest.raises(CustomEvaluationNotFoundError):
            service.get_report(session, 999999)


def test_partial_unique_index_blocks_independent_service_creations(migrated_database):
    database_engine = create_database_engine(migrated_database)
    service = CustomEvaluationService()
    try:
        with Session(database_engine) as first_session:
            service.create(first_session, _prepared(), now=NOW)
        with Session(database_engine) as second_session:
            with pytest.raises(ActiveCustomEvaluationError):
                service.create(second_session, _prepared(), now=NOW)

        with Session(database_engine) as lookup_session:
            active = lookup_session.scalar(
                select(CustomEvaluation).where(CustomEvaluation.status == "running")
            )
            lease = CustomEvaluationLease(active.id, active.execution_owner)
        with Session(database_engine) as terminal_session:
            service.fail(
                terminal_session,
                lease,
                status="internal_error",
                duration_ms=1,
                now=NOW,
            )
        with Session(database_engine) as next_session:
            next_lease = service.create(next_session, _prepared(), now=NOW)
            assert next_lease.evaluation_id != active.id
    finally:
        database_engine.dispose()


def test_new_creation_recovers_expired_slot_before_acquiring_it(engine):
    service = CustomEvaluationService()
    with Session(engine) as first_session:
        first = service.create(first_session, _prepared(), now=NOW)
    with Session(engine) as second_session:
        second = service.create(
            second_session,
            _prepared(),
            now=NOW + timedelta(seconds=121),
        )
    with Session(engine) as report_session:
        old_report = service.get_report(report_session, first.evaluation_id)
    with Session(engine) as report_session:
        new_report = service.get_report(report_session, second.evaluation_id)

    assert old_report.status == "interrupted"
    assert old_report.test_results == []
    assert old_report.success_rate is None
    assert new_report.status == "running"


def test_lifecycle_methods_reject_sessions_with_active_transactions(engine):
    service = CustomEvaluationService()
    with Session(engine) as session:
        session.execute(select(CustomEvaluation.id))
        with pytest.raises(CustomEvaluationSessionError):
            service.create(session, _prepared(), now=NOW)
        session.rollback()

        session.add(CustomEvaluation(
            name="pending",
            source_code=SOURCE,
            function_name="calculate",
            function_signature="calculate(value=1, *, label=None)",
            comparison_mode="exact",
            tolerance=None,
            test_cases_snapshot=[
                {"name": "one", "args": [1], "kwargs": {}, "expected": 1}
            ],
            planned_test_count=1,
            status="running",
            total_tests=0,
            passed_tests=0,
            failed_tests=0,
            error_tests=0,
            success_rate=None,
            duration_ms=0,
            execution_owner="pending-owner",
            lease_expires_at=NOW + timedelta(seconds=120),
            created_at=NOW,
            completed_at=None,
        ))
        with pytest.raises(CustomEvaluationSessionError):
            service.recover(session, now=NOW + timedelta(seconds=121))


def test_unrelated_integrity_error_is_not_reported_as_active_conflict(migrated_database):
    database_engine = create_database_engine(migrated_database)
    try:
        with Session(database_engine) as session:
            def fail_flush(_session, _flush_context, _instances):
                raise IntegrityError(
                    "insert", {}, sqlite3.IntegrityError(
                        "UNIQUE constraint failed: unrelated_table.value"
                    )
                )

            event.listen(session, "before_flush", fail_flush)
            try:
                with pytest.raises(IntegrityError) as raised:
                    CustomEvaluationService().create(session, _prepared(), now=NOW)
            finally:
                event.remove(session, "before_flush", fail_flush)
            assert not isinstance(raised.value, ActiveCustomEvaluationError)
            assert session.query(CustomEvaluation).count() == 0
    finally:
        database_engine.dispose()


def test_completed_custom_records_do_not_change_official_evaluation_records(engine):
    service = CustomEvaluationService()
    with Session(engine) as session:
        lease = service.create(session, _prepared(), now=NOW)
        service.finalize(
            session, lease, [_returned(1, 1), _returned(2, None)],
            duration_ms=5, now=NOW,
        )
        with Session(engine) as independent:
            assert independent.query(Submission).count() == 0
            assert independent.query(EvaluationRun).count() == 0
