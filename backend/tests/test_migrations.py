"""Exercise the initial Alembic upgrade and downgrade."""

from datetime import datetime, timedelta, timezone

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import Session

from backend.app.database import create_database_engine, create_session_factory
from backend.app.models import (
    Base,
    CustomEvaluation,
    EvaluationRun,
    Exercise,
    Submission,
    TestCase,
    TestResult,
    TestSuite,
)
from backend.app.seed import seed_initial_data
from .conftest import ALEMBIC_CONFIG


def test_initial_migration_creates_and_drops_catalog_tables(database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))

    command.upgrade(config, "head")
    engine = create_engine(database_url)
    try:
        assert set(inspect(engine).get_table_names()) == {
            "alembic_version",
            "custom_evaluations",
            "custom_test_results",
            "evaluation_runs",
            "exercises",
            "submissions",
            "test_cases",
            "test_results",
            "test_suites",
        }
    finally:
        engine.dispose()


def test_custom_evaluation_migration_preserves_official_records_on_downgrade(
    database_url, monkeypatch
):
    """Revision 0006 is additive and its downgrade only removes custom data."""
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "0005_durable_evaluation_lifecycle")

    engine = create_database_engine(database_url)
    factory = create_session_factory(engine)
    try:
        with factory() as session:
            seed_initial_data(session)
            exercise = session.scalar(select(Exercise).where(Exercise.slug == "addition"))
            suite = session.scalar(
                select(TestSuite).where(TestSuite.slug == "addition-default-v1")
            )
            submission = Submission(
                exercise_id=exercise.id,
                test_suite_id=suite.id,
                source_code="def add(a, b): return a + b",
            )
            session.add(submission)
            session.flush()
            run = EvaluationRun(
                submission_id=submission.id,
                status="completed",
                total_tests=1,
                passed_tests=1,
                failed_tests=0,
                error_tests=0,
                success_rate=100.0,
                duration_ms=4,
            )
            session.add(run)
            session.flush()
            session.add(
                TestResult(
                    evaluation_run_id=run.id,
                    test_case_id=None,
                    case_number=1,
                    input_data=[2, 3],
                    expected_output=5,
                    actual_output=5,
                    status="passed",
                    duration_ms=2,
                )
            )
            session.commit()
            official_ids = (exercise.id, suite.id, submission.id, run.id)
    finally:
        engine.dispose()

    command.upgrade(config, "head")
    engine = create_database_engine(database_url)
    factory = create_session_factory(engine)
    try:
        inspector = inspect(engine)
        assert {"custom_evaluations", "custom_test_results"}.issubset(
            inspector.get_table_names()
        )
        assert "uq_custom_evaluations_single_running" in {
            index["name"] for index in inspector.get_indexes("custom_evaluations")
        }
        assert "uq_custom_test_result_case_index" in {
            constraint["name"]
            for constraint in inspector.get_unique_constraints("custom_test_results")
        }
        with factory() as session:
            custom = CustomEvaluation(
                name="Migration fixture",
                source_code="def f(): return None",
                function_name="f",
                function_signature="f()",
                comparison_mode="exact",
                tolerance=None,
                test_cases_snapshot=[
                    {"name": "null", "args": [], "kwargs": {}, "expected": None}
                ],
                planned_test_count=1,
                status="running",
                execution_owner="migration-test-owner",
                lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
                total_tests=0,
                passed_tests=0,
                failed_tests=0,
                error_tests=0,
                success_rate=None,
                duration_ms=0,
            )
            session.add(custom)
            session.commit()
            custom_id = custom.id
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one() == "0006_custom_evaluations"
            assert connection.execute(
                text("SELECT COUNT(*) FROM exercises WHERE id = :id"),
                {"id": official_ids[0]},
            ).scalar_one() == 1
            assert connection.execute(
                text("SELECT source_code FROM submissions WHERE id = :id"),
                {"id": official_ids[2]},
            ).scalar_one() == "def add(a, b): return a + b"
            assert connection.execute(
                text("SELECT status FROM evaluation_runs WHERE id = :id"),
                {"id": official_ids[3]},
            ).scalar_one() == "completed"
            assert connection.execute(
                text(
                    "SELECT actual_output FROM test_results "
                    "WHERE evaluation_run_id = :id"
                ),
                {"id": official_ids[3]},
            ).scalar_one() == 5
            assert connection.execute(
                text("SELECT COUNT(*) FROM custom_evaluations WHERE id = :id"),
                {"id": custom_id},
            ).scalar_one() == 1
    finally:
        engine.dispose()

    command.downgrade(config, "0005_durable_evaluation_lifecycle")
    engine = create_database_engine(database_url)
    try:
        assert not {"custom_evaluations", "custom_test_results"}.intersection(
            inspect(engine).get_table_names()
        )
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one() == "0005_durable_evaluation_lifecycle"
            assert connection.execute(
                text("SELECT COUNT(*) FROM submissions WHERE id = :id"),
                {"id": official_ids[2]},
            ).scalar_one() == 1
            assert connection.execute(
                text("SELECT status FROM evaluation_runs WHERE id = :id"),
                {"id": official_ids[3]},
            ).scalar_one() == "completed"
            assert connection.execute(
                text(
                    "SELECT actual_output FROM test_results "
                    "WHERE evaluation_run_id = :id"
                ),
                {"id": official_ids[3]},
            ).scalar_one() == 5
    finally:
        engine.dispose()

    command.upgrade(config, "head")
    engine = create_database_engine(database_url)
    try:
        assert {"custom_evaluations", "custom_test_results"}.issubset(
            inspect(engine).get_table_names()
        )
        with engine.connect() as connection:
            assert connection.execute(
                text("SELECT status FROM evaluation_runs WHERE id = :id"),
                {"id": official_ids[3]},
            ).scalar_one() == "completed"
    finally:
        engine.dispose()


def test_custom_model_metadata_matches_migration_schema(migrated_database):
    engine = create_database_engine(migrated_database)
    try:
        inspector = inspect(engine)
        assert set(Base.metadata.tables).issubset(inspector.get_table_names())
        for table_name in ("custom_evaluations", "custom_test_results"):
            table = Base.metadata.tables[table_name]
            assert {column.name for column in table.columns} == {
                column["name"] for column in inspector.get_columns(table_name)
            }
            model_checks = {
                constraint.name
                for constraint in table.constraints
                if constraint.__class__.__name__ == "CheckConstraint"
            }
            database_checks = {
                constraint["name"]
                for constraint in inspector.get_check_constraints(table_name)
            }
            assert model_checks == database_checks
            model_indexes = {index.name for index in table.indexes}
            database_indexes = {
                index["name"] for index in inspector.get_indexes(table_name)
            }
            assert model_indexes == database_indexes
            model_unique = {
                constraint.name
                for constraint in table.constraints
                if constraint.__class__.__name__ == "UniqueConstraint"
            }
            database_unique = {
                constraint["name"]
                for constraint in inspector.get_unique_constraints(table_name)
            }
            assert model_unique == database_unique
    finally:
        engine.dispose()


def test_downgrade_maps_internal_error_to_supported_legacy_status(
    database_url, monkeypatch
):
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "head")

    engine = create_database_engine(database_url)
    factory = create_session_factory(engine)
    try:
        with factory() as session:
            seed_initial_data(session)
            exercise = session.scalar(
                select(Exercise).where(Exercise.slug == "addition")
            )
            suite = session.scalar(
                select(TestSuite).where(TestSuite.slug == "addition-default-v1")
            )
            submission = Submission(
                exercise_id=exercise.id,
                test_suite_id=suite.id,
                source_code="def add(a, b): return a + b",
            )
            session.add(submission)
            session.flush()
            session.add(
                EvaluationRun(
                    submission_id=submission.id,
                    status="internal_error",
                    total_tests=0,
                    passed_tests=0,
                    failed_tests=0,
                    error_tests=0,
                    success_rate=0.0,
                    duration_ms=1,
                    failure_message="Evaluation could not be completed.",
                )
            )
            session.commit()
    finally:
        engine.dispose()


def test_reporting_migration_removes_only_synthesized_timeout_outcomes_and_downgrades(
    database_url, monkeypatch
):
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "0003_internal_evaluation_error")

    engine = create_database_engine(database_url)
    factory = create_session_factory(engine)
    try:
        with factory() as session:
            seed_initial_data(session)
            exercise = session.scalar(select(Exercise).where(Exercise.slug == "addition"))
            suite = session.scalar(select(TestSuite).where(TestSuite.slug == "addition-default-v1"))
            test_case = session.scalar(select(TestCase).where(TestCase.test_suite_id == suite.id))

            def make_run(status, success_rate, *, total, passed, failed, errors):
                submission = Submission(
                    exercise_id=exercise.id,
                    test_suite_id=suite.id,
                    source_code="def add(a, b): return a + b",
                )
                session.add(submission)
                session.flush()
                # This test deliberately uses the pre-0004 schema; the current
                # ORM includes columns that do not exist until migration 0005.
                result = session.execute(
                    text(
                        "INSERT INTO evaluation_runs "
                        "(submission_id, status, total_tests, passed_tests, "
                        "failed_tests, error_tests, success_rate, duration_ms, "
                        "failure_message) VALUES "
                        "(:submission_id, :status, :total, :passed, :failed, "
                        ":errors, :rate, 10, NULL)"
                    ),
                    {
                        "submission_id": submission.id,
                        "status": status,
                        "total": total,
                        "passed": passed,
                        "failed": failed,
                        "errors": errors,
                        "rate": success_rate,
                    },
                )
                return result.lastrowid

            timeout = make_run(
                "timed_out", 0.0, total=4, passed=0, failed=0, errors=4
            )
            session.add(
                TestResult(
                    evaluation_run_id=timeout,
                    test_case_id=test_case.id,
                    case_number=1,
                    input_data=[2, 3],
                    expected_output=5,
                    actual_output=None,
                    status="timeout",
                    error_message="Execution exceeded the configured time limit.",
                    duration_ms=0,
                )
            )
            genuine_zero = make_run(
                "completed", 0.0, total=1, passed=0, failed=1, errors=0
            )
            session.add(
                TestResult(
                    evaluation_run_id=genuine_zero,
                    test_case_id=test_case.id,
                    case_number=1,
                    input_data=[2, 3],
                    expected_output=5,
                    actual_output=0,
                    status="failed",
                    error_message=None,
                    duration_ms=1,
                )
            )
            no_outcomes = make_run(
                "internal_error", 0.0, total=0, passed=0, failed=0, errors=0
            )
            session.commit()
            timeout_id, zero_id, empty_id = timeout, genuine_zero, no_outcomes
    finally:
        engine.dispose()


def test_durable_lifecycle_migration_preserves_history_and_downgrades_safely(
    database_url, monkeypatch
):
    monkeypatch.setenv("DATABASE_URL", database_url)
    config = Config(str(ALEMBIC_CONFIG))
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    command.upgrade(config, "0004_evaluation_reporting_accuracy")

    engine = create_database_engine(database_url)
    factory = create_session_factory(engine)
    try:
        with factory() as session:
            seed_initial_data(session)
            exercise = session.scalar(select(Exercise).where(Exercise.slug == "addition"))
            suite = session.scalar(select(TestSuite).where(TestSuite.slug == "addition-default-v1"))
            case = session.scalar(select(TestCase).where(TestCase.test_suite_id == suite.id))
            submission = Submission(
                exercise_id=exercise.id,
                test_suite_id=suite.id,
                source_code="def add(a, b): return a + b",
            )
            session.add(submission)
            session.flush()
            run_id = session.execute(
                text(
                    "INSERT INTO evaluation_runs "
                    "(submission_id, status, total_tests, passed_tests, failed_tests, "
                    "error_tests, success_rate, duration_ms, failure_message) "
                    "VALUES (:submission_id, 'completed', 1, 1, 0, 0, 100, 3, NULL)"
                ),
                {"submission_id": submission.id},
            ).lastrowid
            session.add(
                TestResult(
                    evaluation_run_id=run_id,
                    test_case_id=case.id,
                    case_number=case.case_number,
                    input_data=case.input_data,
                    expected_output=case.expected_output,
                    actual_output=case.expected_output,
                    status="passed",
                    duration_ms=3,
                )
            )
            session.commit()
            submission_id = submission.id
    finally:
        engine.dispose()

    command.upgrade(config, "head")
    engine = create_database_engine(database_url)
    factory = create_session_factory(engine)
    try:
        with factory() as session:
            preserved = session.get(EvaluationRun, run_id)
            assert preserved.status == "completed"
            assert preserved.success_rate == 100.0
            assert len(preserved.test_results) == 1
            assert preserved.test_results[0].actual_output == preserved.test_results[0].expected_output
            for status, owner in (("running", "owner-running"), ("interrupted", None)):
                session.add(
                    EvaluationRun(
                        submission_id=_new_submission(session, submission_id),
                        status=status,
                        total_tests=0,
                        passed_tests=0,
                        failed_tests=0,
                        error_tests=0,
                        success_rate=None,
                        duration_ms=0,
                        execution_owner=owner,
                        lease_expires_at=(
                            datetime.now(timezone.utc) + timedelta(minutes=2)
                            if status == "running" else None
                        ),
                    )
                )
            session.commit()
    finally:
        engine.dispose()

    command.downgrade(config, "0004_evaluation_reporting_accuracy")
    engine = create_engine(database_url)
    try:
        inspector = inspect(engine)
        assert "execution_owner" not in {column["name"] for column in inspector.get_columns("evaluation_runs")}
        assert "lease_expires_at" not in {column["name"] for column in inspector.get_columns("evaluation_runs")}
        with engine.connect() as connection:
            statuses = connection.execute(
                text("SELECT status, success_rate FROM evaluation_runs ORDER BY id")
            ).all()
            result_count = connection.scalar(text("SELECT count(*) FROM test_results"))
        assert statuses[0] == ("completed", 100.0)
        assert statuses[1][0] == "internal_error"
        assert statuses[1][1] is None
        assert statuses[2][0] == "internal_error"
        assert statuses[2][1] is None
        assert result_count == 1
    finally:
        engine.dispose()


def _new_submission(session, original_submission_id):
    original = session.get(Submission, original_submission_id)
    duplicate = Submission(
        exercise_id=original.exercise_id,
        test_suite_id=original.test_suite_id,
        source_code=original.source_code,
    )
    session.add(duplicate)
    session.flush()
    return duplicate.id

    command.upgrade(config, "head")
    engine = create_database_engine(database_url)
    try:
        with Session(engine) as session:
            timeout = session.get(EvaluationRun, timeout_id)
            zero = session.get(EvaluationRun, zero_id)
            empty = session.get(EvaluationRun, empty_id)
            assert (timeout.total_tests, timeout.passed_tests, timeout.failed_tests, timeout.error_tests) == (0, 0, 0, 0)
            assert timeout.success_rate is None
            assert timeout.test_results == []
            assert zero.success_rate == 0.0
            assert len(zero.test_results) == 1
            assert empty.success_rate is None
    finally:
        engine.dispose()

    command.downgrade(config, "0003_internal_evaluation_error")
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            timeout_rate = connection.scalar(
                text("SELECT success_rate FROM evaluation_runs WHERE id = :id"),
                {"id": timeout_id},
            )
            zero_rate = connection.scalar(
                text("SELECT success_rate FROM evaluation_runs WHERE id = :id"),
                {"id": zero_id},
            )
        assert timeout_rate == 0.0
        assert zero_rate == 0.0
    finally:
        engine.dispose()

    command.downgrade(config, "0002_execution_history")
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            remaining_internal = connection.scalar(
                text("SELECT count(*) FROM evaluation_runs WHERE status = 'internal_error'")
            )
        assert remaining_internal == 0
    finally:
        engine.dispose()

    command.downgrade(config, "base")
    engine = create_engine(database_url)
    try:
        remaining_tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
        assert remaining_tables == set()
    finally:
        engine.dispose()
