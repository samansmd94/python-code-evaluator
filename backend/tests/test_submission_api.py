"""Submission request, evaluation response, and history API tests."""

from fastapi.testclient import TestClient
from datetime import datetime, timedelta, timezone
from threading import Event, Thread

import pytest
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker

from backend.app.execution.docker_runner import (
    ContainerFailureError,
    ContainerOutputLimitError,
    ContainerTimedOutError,
    DockerUnavailableError,
)
from backend.app.execution.protocol import CaseExecution
from backend.app.main import create_app
from backend.app.models import EvaluationRun, Exercise, Submission, TestResult, TestSuite
from backend.app.schemas import SubmissionCreate
from backend.app.seed import seed_initial_data
from backend.app.services.evaluation_recovery_service import EvaluationRecoveryService
from backend.app.services.evaluation_service import EvaluationService


class StubRunner:
    def __init__(self, *, statuses=None, actual_values=None, error=None):
        self.statuses = statuses or {}
        self.actual_values = actual_values or {}
        self.error = error
        self.calls = []

    def execute(self, source_code, function_name, test_cases):
        self.calls.append((source_code, function_name, test_cases))
        if self.error is not None:
            raise self.error
        return [
            CaseExecution(
                case_number=case.case_number,
                status=self.statuses.get(case.case_number, "returned"),
                actual=(
                    self.actual_values.get(case.case_number, 0)
                    if self.statuses.get(case.case_number, "returned") == "returned"
                    else None
                ),
                duration_ms=4,
            )
            for case in test_cases
        ]


def _client(database_url, runner):
    return TestClient(
        create_app(database_url, execution_runner=runner)
    )


def _post(client, **overrides):
    payload = {
        "test_suite_slug": "addition-default-v1",
        "source_code": "def add(a, b):\n    return a + b\n",
    }
    payload.update(overrides)
    return client.post("/api/submissions", json=payload)


def test_correct_submission_is_compared_and_history_is_retrievable(database_url, migrated_database):
    runner = StubRunner(actual_values={1: 5, 2: 30, 3: 0, 4: 0})
    with _client(migrated_database, runner) as client:
        response = _post(client)
        assert response.status_code == 201
        body = response.json()
        assert body["status"] == "completed"
        assert body["total_tests"] == 4
        assert body["passed_tests"] == 4
        assert body["failed_tests"] == 0
        assert body["error_tests"] == 0
        assert body["success_rate"] == 100.0
        assert "execution_owner" not in body
        assert "lease_expires_at" not in body
        assert runner.calls[0][1] == "add"
        assert [case.case_number for case in runner.calls[0][2]] == [1, 2, 3, 4]

        history = client.get("/api/evaluations/{}".format(body["id"]))
        assert history.status_code == 200
        assert history.json()["source_code"] == body["source_code"]
        assert history.json()["test_results"][0]["expected_output"] == 5
        assert history.json()["test_results"][0]["actual_output"] == 5
        assert "execution_owner" not in history.json()
        assert "lease_expires_at" not in history.json()


def test_incorrect_answer_is_a_failed_test(migrated_database):
    runner = StubRunner(actual_values={1: 4, 2: 30, 3: 0, 4: 0})
    with _client(migrated_database, runner) as client:
        body = _post(client).json()
        assert body["status"] == "completed"
        assert body["passed_tests"] == 3
        assert body["failed_tests"] == 1
        assert body["error_tests"] == 0
        assert body["test_results"][0]["status"] == "failed"
        assert body["success_rate"] == 75.0


def test_zero_and_full_pass_rates_require_recorded_case_outcomes(migrated_database):
    failing = StubRunner(actual_values={1: -1, 2: -1, 3: -1, 4: -1})
    with _client(migrated_database, failing) as client:
        all_failed = _post(client).json()
        assert all_failed["total_tests"] == 4
        assert all_failed["passed_tests"] == 0
        assert all_failed["failed_tests"] == 4
        assert all_failed["success_rate"] == 0.0

    with _client(migrated_database, StubRunner(error=RuntimeError("private"))) as client:
        no_outcomes = _post(client).json()
        assert no_outcomes["status"] == "internal_error"
        assert no_outcomes["total_tests"] == 0
        assert no_outcomes["success_rate"] is None


def test_syntax_and_missing_function_are_invalid_submissions(migrated_database):
    syntax_runner = StubRunner(statuses={1: "syntax_error", 2: "syntax_error", 3: "syntax_error", 4: "syntax_error"})
    with _client(migrated_database, syntax_runner) as client:
        syntax = _post(client, source_code="def add(:\n").json()
        assert syntax["status"] == "invalid_submission"
        assert syntax["passed_tests"] == 0
        assert syntax["error_tests"] == 4
        assert syntax["test_results"][0]["error_message"] == "Submitted source contains a syntax error."

    missing_runner = StubRunner(statuses={1: "missing_function", 2: "missing_function", 3: "missing_function", 4: "missing_function"})
    with _client(migrated_database, missing_runner) as client:
        missing = _post(client, source_code="def other():\n    return 0\n").json()
        assert missing["status"] == "invalid_submission"
        assert missing["test_results"][0]["status"] == "missing_function"


def test_runtime_errors_remain_errors_not_passes(migrated_database):
    runner = StubRunner(statuses={1: "runtime_error", 2: "runtime_error", 3: "runtime_error", 4: "runtime_error"})
    with _client(migrated_database, runner) as client:
        body = _post(client).json()
        assert body["passed_tests"] == 0
        assert body["failed_tests"] == 0
        assert body["error_tests"] == 4
        assert body["success_rate"] == 0.0
        assert body["test_results"][0]["status"] == "runtime_error"
        assert "exception" in body["test_results"][0]["error_message"]


def test_individual_case_timeout_is_a_recorded_error_outcome(migrated_database):
    runner = StubRunner(
        statuses={1: "timeout"}, actual_values={2: -1, 3: -1, 4: -1}
    )
    with _client(migrated_database, runner) as client:
        body = _post(client).json()
    assert body["status"] == "completed"
    assert body["total_tests"] == 4
    assert body["error_tests"] == 1
    assert body["success_rate"] == 0.0
    assert body["test_results"][0]["status"] == "timeout"


def test_timeouts_and_output_limits_are_distinct(migrated_database):
    with _client(migrated_database, StubRunner(error=ContainerTimedOutError())) as client:
        timed_out = _post(client).json()
        assert timed_out["status"] == "timed_out"
        assert timed_out["total_tests"] == 0
        assert timed_out["passed_tests"] == 0
        assert timed_out["failed_tests"] == 0
        assert timed_out["error_tests"] == 0
        assert timed_out["success_rate"] is None
        assert timed_out["test_results"] == []
        historical = client.get(f"/api/evaluations/{timed_out['id']}").json()
        assert historical["success_rate"] is None
        assert historical["test_results"] == []

    with _client(migrated_database, StubRunner(error=ContainerOutputLimitError())) as client:
        limited = _post(client).json()
        assert limited["status"] == "output_limit"
        assert limited["total_tests"] == 0
        assert limited["success_rate"] is None
        assert limited["test_results"] == []


def test_unknown_suite_and_invalid_request_are_rejected(migrated_database):
    with _client(migrated_database, StubRunner()) as client:
        assert _post(client, test_suite_slug="unknown").status_code == 404
        assert _post(client, source_code="").status_code == 422
        too_many_bytes = "é" * 16385
        assert _post(client, source_code=too_many_bytes).status_code == 422
        assert _post(client, docker_args=["--privileged"]).status_code == 422
        assert _post(client, function_name="eval").status_code == 422
        assert client.get("/api/evaluations/99999").status_code == 404


def test_docker_unavailable_returns_safe_503_and_persists_attempt(migrated_database):
    runner = StubRunner(error=DockerUnavailableError("private socket detail"))
    with _client(migrated_database, runner) as client:
        response = _post(client)
        assert response.status_code == 503
        detail = response.json()["detail"]
        assert detail["message"] == "Isolated execution is unavailable."
        assert "private socket detail" not in response.text
        history = client.get("/api/evaluations/{}".format(detail["evaluation_id"]))
        assert history.status_code == 200
        assert history.json()["status"] == "infrastructure_error"
        assert history.json()["total_tests"] == 0
        assert history.json()["success_rate"] is None


def test_container_failure_is_infrastructure_error(migrated_database):
    runner = StubRunner(error=ContainerFailureError("container internals"))
    with _client(migrated_database, runner) as client:
        response = _post(client)
        assert response.status_code == 503
        assert "container internals" not in response.text


def test_unexpected_runner_exception_gets_terminal_history(migrated_database):
    with _client(migrated_database, StubRunner(error=RuntimeError("private detail"))) as client:
        response = _post(client)
        assert response.status_code == 201
        body = response.json()
        assert body["status"] == "internal_error"
        assert body["total_tests"] == 0
        assert body["failure_message"] == "Evaluation could not be completed."
        assert "private detail" not in response.text
        assert client.get("/api/evaluations/{}".format(body["id"])).json()["status"] == "internal_error"

    _assert_terminal_failure_persisted(migrated_database)


def test_invalid_runner_result_set_gets_terminal_history(migrated_database):
    class IncompleteRunner:
        def execute(self, _source_code, _function_name, _test_cases):
            return [CaseExecution(case_number=1, status="returned", actual=5, duration_ms=1)]

    with _client(migrated_database, IncompleteRunner()) as client:
        response = _post(client)
        assert response.status_code == 201
        body = response.json()
        assert body["status"] == "internal_error"
        assert body["test_results"] == []
        assert body["failure_message"] == "Evaluation could not be completed."

    _assert_terminal_failure_persisted(migrated_database)


def test_submission_and_running_run_commit_before_runner_without_open_transaction(
    migrated_database,
):
    engine = create_engine(migrated_database)
    with Session(engine, expire_on_commit=False) as session:
        seed_initial_data(session)
        observed = {}

        class InspectingRunner:
            def execute(self, _source_code, _function_name, cases):
                assert not session.in_transaction()
                stored = session.scalar(select(EvaluationRun))
                assert stored is not None
                assert stored.status == "running"
                assert stored.success_rate is None
                assert stored.test_results == []
                observed["initial_id"] = stored.id
                return [
                    CaseExecution(
                        case_number=case.case_number,
                        status="returned",
                        actual={1: 5, 2: 30, 3: 0, 4: 0}[case.case_number],
                        duration_ms=1,
                    )
                    for case in cases
                ]

        report = EvaluationService(InspectingRunner()).submit(
            session,
            SubmissionCreate(
                test_suite_slug="addition-default-v1",
                source_code="def add(a, b): return a + b",
            ),
        )
        assert report.id == observed["initial_id"]
        assert report.status == "completed"
        assert session.scalar(select(func.count(Submission.id))) == 1
        assert session.scalar(select(func.count(EvaluationRun.id))) == 1
        assert session.scalar(select(func.count(TestResult.id))) == 4
    engine.dispose()


def test_initial_flush_failure_rolls_back_submission_and_running_run(migrated_database):
    engine = create_engine(migrated_database)
    with Session(engine, expire_on_commit=False) as session:
        seed_initial_data(session)

        def fail_running_run_flush(_session, _flush_context, instances):
            if any(
                isinstance(instance, EvaluationRun) and instance.status == "running"
                for instance in session.new
            ):
                raise RuntimeError("controlled initial transaction failure")

        event.listen(session, "before_flush", fail_running_run_flush)
        try:
            with pytest.raises(RuntimeError, match="controlled initial transaction failure"):
                EvaluationService(StubRunner()).submit(
                    session,
                    SubmissionCreate(
                        test_suite_slug="addition-default-v1",
                        source_code="def add(a, b): return a + b",
                    ),
                )
        finally:
            event.remove(session, "before_flush", fail_running_run_flush)
            session.rollback()

        assert session.scalar(select(func.count(Submission.id))) == 0
        assert session.scalar(select(func.count(EvaluationRun.id))) == 0
    engine.dispose()


def test_abrupt_runner_interruption_leaves_durable_running_record(migrated_database):
    class AbruptStop(BaseException):
        pass

    engine = create_engine(migrated_database)
    with Session(engine, expire_on_commit=False) as session:
        seed_initial_data(session)

        class InterruptingRunner:
            def execute(self, _source_code, _function_name, _cases):
                raise AbruptStop()

        with pytest.raises(AbruptStop):
            EvaluationService(InterruptingRunner()).submit(
                session,
                SubmissionCreate(
                    test_suite_slug="addition-default-v1",
                    source_code="def add(a, b): return a + b",
                ),
            )
        run = session.scalar(select(EvaluationRun))
        submission = session.scalar(select(Submission))
        assert submission.source_code == "def add(a, b): return a + b"
        assert run.status == "running"
        assert run.success_rate is None
        assert run.test_results == []
        assert run.execution_owner
        assert run.lease_expires_at
    engine.dispose()


def test_expired_run_recovery_wins_against_late_terminal_transition(migrated_database):
    engine = create_engine(migrated_database, connect_args={"check_same_thread": False})
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    entered_runner = Event()
    continue_runner = Event()
    result_holder = {}
    failure_holder = {}

    class PausedRunner:
        def execute(self, _source_code, _function_name, cases):
            entered_runner.set()
            if not continue_runner.wait(timeout=5):
                raise RuntimeError("test runner was not released")
            expected = {1: 5, 2: 30, 3: 0, 4: 0}
            return [
                CaseExecution(
                    case_number=case.case_number,
                    status="returned",
                    actual=expected[case.case_number],
                    duration_ms=1,
                )
                for case in cases
            ]

    def submit_in_thread():
        try:
            with factory() as session:
                result_holder["report"] = EvaluationService(PausedRunner()).submit(
                    session,
                    SubmissionCreate(
                        test_suite_slug="addition-default-v1",
                        source_code="def add(a, b): return a + b",
                    ),
                )
        except BaseException as error:
            failure_holder["error"] = error

    with factory() as session:
        seed_initial_data(session)
    thread = Thread(target=submit_in_thread)
    thread.start()
    try:
        assert entered_runner.wait(timeout=5)
        with factory() as session:
            run = session.scalar(select(EvaluationRun))
            evaluation_id = run.id
            expire_at = run.lease_expires_at.replace(tzinfo=timezone.utc)
        with factory() as session:
            EvaluationRecoveryService().recover(
                session, now=expire_at + timedelta(seconds=1)
            )
        continue_runner.set()
        thread.join(timeout=5)
        assert not thread.is_alive()
        assert "error" not in failure_holder
        assert result_holder["report"].id == evaluation_id
        assert result_holder["report"].status == "interrupted"
        with factory() as session:
            current = session.get(EvaluationRun, evaluation_id)
            assert current.status == "interrupted"
            assert current.test_results == []
            assert current.success_rate is None
    finally:
        continue_runner.set()
        thread.join(timeout=5)
        engine.dispose()


def test_expired_recovery_wins_against_late_run_level_failure(migrated_database):
    engine = create_engine(migrated_database)
    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as session:
        seed_initial_data(session)

    class TimedOutAfterRecovery:
        def execute(self, _source_code, _function_name, _cases):
            with factory() as recovery_session:
                run = recovery_session.scalar(select(EvaluationRun))
                expires_at = run.lease_expires_at.replace(tzinfo=timezone.utc)
                EvaluationRecoveryService().recover(
                    recovery_session, now=expires_at + timedelta(seconds=1)
                )
            raise ContainerTimedOutError()

    try:
        with factory() as session:
            report = EvaluationService(TimedOutAfterRecovery()).submit(
                session,
                SubmissionCreate(
                    test_suite_slug="addition-default-v1",
                    source_code="def add(a, b): return a + b",
                ),
            )
            assert report.status == "interrupted"
            assert report.success_rate is None
            assert report.test_results == []
    finally:
        engine.dispose()


def test_history_and_analytics_expose_lifecycle_status_without_owner_metadata(
    migrated_database,
):
    app = create_app(migrated_database, execution_runner=StubRunner())
    with TestClient(app) as client:
        with app.state.session_factory() as session:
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
            run = EvaluationRun(
                submission_id=submission.id,
                status="running",
                total_tests=0,
                passed_tests=0,
                failed_tests=0,
                error_tests=0,
                success_rate=None,
                duration_ms=0,
                execution_owner="private-owner-token",
                lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=2),
            )
            session.add(run)
            session.commit()
            evaluation_id = run.id

        detail = client.get(f"/api/evaluations/{evaluation_id}").json()
        summary = client.get("/api/evaluations").json()["items"][0]
        dashboard = client.get("/api/analytics/dashboard").json()
        assert detail["status"] == "running"
        assert detail["success_rate"] is None
        assert detail["test_results"] == []
        assert summary["status"] == "running"
        assert summary["success_rate"] is None
        assert "execution_owner" not in detail
        assert "lease_expires_at" not in detail
        assert "execution_owner" not in summary
        assert "lease_expires_at" not in summary
        assert dashboard["overview"]["total_evaluations"] == 1
        assert dashboard["overview"]["completed_evaluations"] == 0
        assert dashboard["overview"]["evaluations_with_errors"] == 0
        assert dashboard["overview"]["cases_with_recorded_outcomes"] == 0
        assert dashboard["overview"]["overall_test_pass_rate"] is None

        with app.state.session_factory() as session:
            run = session.get(EvaluationRun, evaluation_id)
            run.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            session.commit()
        recovered = client.get(f"/api/evaluations/{evaluation_id}").json()
        assert recovered["status"] == "interrupted"
        assert recovered["failure_message"] == "Execution ended before an evaluation report was saved."
        assert recovered["success_rate"] is None
        assert recovered["test_results"] == []
        analytics = client.get("/api/analytics/dashboard").json()["overview"]
        assert analytics["total_evaluations"] == 1
        assert analytics["completed_evaluations"] == 0
        assert analytics["evaluations_with_errors"] == 1
        assert analytics["failed_tests"] == 0
        assert analytics["cases_with_recorded_outcomes"] == 0


def _assert_terminal_failure_persisted(database_url):
    engine = create_engine(database_url)
    try:
        with Session(engine) as session:
            assert session.scalar(select(func.count(Submission.id))) == 1
            assert session.scalar(select(func.count(EvaluationRun.id))) == 1
            run = session.scalar(select(EvaluationRun))
            assert run.status == "internal_error"
            assert run.total_tests == 0
            assert run.test_results == []
    finally:
        engine.dispose()
