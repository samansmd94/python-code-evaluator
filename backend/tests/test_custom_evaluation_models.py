"""Database constraints and relationships for custom evaluation snapshots."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.database import create_database_engine
from backend.app.models import CustomEvaluation, CustomTestResult


def _evaluation(**overrides) -> CustomEvaluation:
    values = {
        "name": "Keyword calculator",
        "original_filename": "calculator.py",
        "source_code": "def calculate(*, value):\n    return value\n",
        "function_name": "calculate",
        "function_signature": "calculate(*, value)",
        "comparison_mode": "exact",
        "tolerance": None,
        "test_cases_snapshot": [
            {
                "name": "explicit null",
                "args": [],
                "kwargs": {"value": None},
                "expected": None,
            }
        ],
        "planned_test_count": 1,
        "status": "running",
        "total_tests": 0,
        "passed_tests": 0,
        "failed_tests": 0,
        "error_tests": 0,
        "success_rate": None,
        "duration_ms": 0,
        "execution_owner": "owner-00000001",
        "lease_expires_at": datetime.now(timezone.utc) + timedelta(minutes=2),
        "completed_at": None,
    }
    values.update(overrides)
    return CustomEvaluation(**values)


def _file_engine(database_url: str):
    engine = create_database_engine(database_url)

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys=ON")

    return engine


def test_custom_evaluation_persists_complete_source_and_ordered_suite_snapshot(
    migrated_database,
):
    engine = create_database_engine(migrated_database)
    try:
        with Session(engine) as session:
            evaluation = _evaluation(
                source_code="# exact snapshot\ndef calculate(*, value): return value\n",
                test_cases_snapshot=[
                    {
                        "name": "first",
                        "args": [],
                        "kwargs": {"value": {"nested": [True, 1, "x"]}},
                        "expected": {"nested": [True, 1, "x"]},
                    },
                    {
                        "name": "second",
                        "args": [1],
                        "kwargs": {},
                        "expected": None,
                    },
                ],
                planned_test_count=2,
            )
            session.add(evaluation)
            session.commit()
            session.expire_all()

            saved = session.scalar(select(CustomEvaluation))
            assert saved.source_code == (
                "# exact snapshot\ndef calculate(*, value): return value\n"
            )
            assert saved.function_name == "calculate"
            assert saved.function_signature == "calculate(*, value)"
            assert saved.test_cases_snapshot[0]["kwargs"] == {
                "value": {"nested": [True, 1, "x"]}
            }
            assert saved.test_cases_snapshot[1]["expected"] is None
            assert saved.status == "running"
            assert saved.completed_at is None
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "overrides",
    [
        {"name": ""},
        {"name": "n" * 151},
        {"comparison_mode": "approximate"},
        {"comparison_mode": "exact", "tolerance": 0.1},
        {"comparison_mode": "tolerance", "tolerance": None},
        {"comparison_mode": "tolerance", "tolerance": -0.01},
        {"comparison_mode": "tolerance", "tolerance": float("inf")},
        {"status": "unknown"},
        {"planned_test_count": 51, "test_cases_snapshot": [{"name": "x"}] * 51},
        {
            "test_cases_snapshot": [
                {
                    "name": "large",
                    "args": ["x" * 262150],
                    "kwargs": {},
                    "expected": None,
                }
            ]
        },
        {"planned_test_count": 2},
        {"total_tests": -1},
        {"total_tests": 1},
        {"passed_tests": 1},
        {"success_rate": 0.0},
        {"duration_ms": -1},
        {"status": "running", "execution_owner": None},
        {"status": "running", "lease_expires_at": None},
        {"status": "running", "completed_at": datetime.now(timezone.utc)},
        {"status": "interrupted", "execution_owner": "still-owned"},
        {
            "status": "interrupted",
            "execution_owner": None,
            "lease_expires_at": None,
            "completed_at": datetime.now(timezone.utc),
            "total_tests": 1,
            "passed_tests": 1,
            "success_rate": 100.0,
        },
    ],
)
def test_custom_evaluation_database_constraints_reject_invalid_values(
    migrated_database, overrides
):
    engine = create_database_engine(migrated_database)
    try:
        with Session(engine) as session:
            session.add(_evaluation(**overrides))
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


def test_tolerance_zero_and_utf8_source_byte_limit_are_supported(migrated_database):
    engine = create_database_engine(migrated_database)
    source_prefix = "# é\n"
    exact_limit_source = source_prefix + (
        " " * (32768 - len(source_prefix.encode("utf-8")))
    )
    try:
        with Session(engine) as session:
            session.add(
                _evaluation(
                    comparison_mode="tolerance",
                    tolerance=0.0,
                    source_code=exact_limit_source,
                )
            )
            session.commit()

            session.add(
                _evaluation(
                    name="oversized source",
                    source_code=exact_limit_source + "é",
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    ("status", "total", "passed", "failed", "errors", "rate"),
    [
        ("timed_out", 0, 0, 0, 0, None),
        ("output_limit", 0, 0, 0, 0, None),
        ("infrastructure_error", 0, 0, 0, 0, None),
        ("internal_error", 0, 0, 0, 0, None),
        ("interrupted", 0, 0, 0, 0, None),
        ("invalid_submission", 1, 0, 0, 1, 0.0),
        ("completed", 1, 0, 0, 1, 0.0),
    ],
)
def test_terminal_statuses_preserve_recorded_outcome_semantics(
    migrated_database, status, total, passed, failed, errors, rate
):
    engine = create_database_engine(migrated_database)
    terminal_time = datetime.now(timezone.utc)
    try:
        with Session(engine) as session:
            evaluation = _evaluation(
                status=status,
                total_tests=total,
                passed_tests=passed,
                failed_tests=failed,
                error_tests=errors,
                success_rate=rate,
                execution_owner=None,
                lease_expires_at=None,
                completed_at=terminal_time,
            )
            session.add(evaluation)
            session.commit()
            assert evaluation.success_rate is rate or evaluation.success_rate == rate
    finally:
        engine.dispose()


def test_custom_results_are_ordered_and_status_disambiguates_json_null(
    migrated_database,
):
    engine = create_database_engine(migrated_database)
    try:
        with Session(engine) as session:
            evaluation = _evaluation(
                status="completed",
                total_tests=2,
                passed_tests=1,
                failed_tests=0,
                error_tests=1,
                success_rate=50.0,
                execution_owner=None,
                lease_expires_at=None,
                completed_at=datetime.now(timezone.utc),
                planned_test_count=2,
                test_cases_snapshot=[
                    {
                        "name": "returns null",
                        "args": [],
                        "kwargs": {},
                        "expected": None,
                    },
                    {"name": "runtime error", "args": [], "kwargs": {}, "expected": 1},
                ],
            )
            evaluation.test_results.extend(
                [
                    CustomTestResult(
                        case_index=2,
                        case_name="runtime error",
                        args_snapshot=[],
                        kwargs_snapshot={},
                        expected_output=1,
                        actual_output=None,
                        status="runtime_error",
                        error_message="The function raised an exception.",
                        duration_ms=2,
                    ),
                    CustomTestResult(
                        case_index=1,
                        case_name="returns null",
                        args_snapshot=[],
                        kwargs_snapshot={},
                        expected_output=None,
                        actual_output=None,
                        status="passed",
                        duration_ms=1,
                    ),
                ]
            )
            session.add(evaluation)
            session.commit()
            session.expire_all()

            saved = session.scalar(select(CustomEvaluation))
            assert [result.case_index for result in saved.test_results] == [1, 2]
            assert saved.test_results[0].expected_output is None
            assert saved.test_results[0].actual_output is None
            assert saved.test_results[0].status == "passed"
            assert saved.test_results[1].actual_output is None
            assert saved.test_results[1].status == "runtime_error"
            assert saved.test_cases_snapshot[0]["expected"] is None
    finally:
        engine.dispose()


@pytest.mark.parametrize(
    "result_overrides",
    [
        {"case_index": 0},
        {"case_name": ""},
        {"case_name": "n" * 101},
        {"status": "not-a-status"},
        {"duration_ms": -1},
        {"args_snapshot": ["x" * 16380]},
        {"expected_output": "x" * 8192},
        {"actual_output": "x" * 8192},
    ],
)
def test_custom_test_result_database_constraints_reject_invalid_values(
    migrated_database, result_overrides
):
    engine = create_database_engine(migrated_database)
    try:
        with Session(engine) as session:
            evaluation = _evaluation()
            session.add(evaluation)
            session.flush()
            result = {
                "case_index": 1,
                "case_name": "valid",
                "args_snapshot": [],
                "kwargs_snapshot": {},
                "expected_output": None,
                "actual_output": None,
                "status": "passed",
                "duration_ms": 0,
            }
            result.update(result_overrides)
            session.add(CustomTestResult(custom_evaluation_id=evaluation.id, **result))
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


def test_custom_results_require_parent_and_case_index_is_unique(migrated_database):
    engine = create_database_engine(migrated_database)
    try:
        with Session(engine) as session:
            session.add(
                CustomTestResult(
                    custom_evaluation_id=999999,
                    case_index=1,
                    case_name="orphan",
                    args_snapshot=[],
                    kwargs_snapshot={},
                    expected_output=None,
                    actual_output=None,
                    status="passed",
                    duration_ms=0,
                )
            )
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()

            evaluation = _evaluation()
            session.add(evaluation)
            session.flush()
            for case_name in ("first", "duplicate"):
                session.add(
                    CustomTestResult(
                        custom_evaluation_id=evaluation.id,
                        case_index=1,
                        case_name=case_name,
                        args_snapshot=[],
                        kwargs_snapshot={},
                        expected_output=None,
                        actual_output=None,
                        status="passed",
                        duration_ms=1,
                    )
                )
                if case_name == "first":
                    session.flush()
            with pytest.raises(IntegrityError):
                session.commit()
            session.rollback()
    finally:
        engine.dispose()


def test_partial_unique_index_enforces_one_running_custom_run_across_sessions(
    migrated_database,
):
    engine = _file_engine(migrated_database)
    try:
        with Session(engine) as first_session, Session(engine) as second_session:
            first = _evaluation()
            first_session.add(first)
            first_session.commit()

            second_session.add(_evaluation(name="competing run"))
            with pytest.raises(IntegrityError):
                second_session.commit()
            second_session.rollback()

            first.status = "completed"
            first.total_tests = 1
            first.passed_tests = 1
            first.success_rate = 100.0
            first.completed_at = datetime.now(timezone.utc)
            first.execution_owner = None
            first.lease_expires_at = None
            first_session.commit()

            second_session.add(_evaluation(name="next run"))
            second_session.commit()
            running_count = second_session.scalar(
                select(CustomEvaluation).where(CustomEvaluation.status == "running")
            )
            assert running_count is not None
            assert running_count.name == "next run"
    finally:
        engine.dispose()


def test_multiple_completed_custom_evaluations_are_allowed(migrated_database):
    engine = create_database_engine(migrated_database)
    try:
        with Session(engine) as session:
            for name in ("first", "second"):
                session.add(
                    _evaluation(
                        name=name,
                        status="completed",
                        total_tests=1,
                        passed_tests=1,
                        success_rate=100.0,
                        execution_owner=None,
                        lease_expires_at=None,
                        completed_at=datetime.now(timezone.utc),
                    )
                )
            session.commit()
            assert len(session.scalars(select(CustomEvaluation)).all()) == 2
    finally:
        engine.dispose()
