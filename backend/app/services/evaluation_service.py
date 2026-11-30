"""Coordinate isolated execution, trusted comparison, and history persistence."""

import logging
import time
from datetime import datetime, timedelta, timezone
from typing import Protocol, Sequence
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, joinedload, selectinload

from evaluator.comparator import compare_results

from ..execution.docker_runner import (
    ContainerOutputLimitError,
    ContainerTimedOutError,
    ExecutionInfrastructureError,
)
from ..execution.limits import MAX_SOURCE_BYTES
from ..execution.protocol import CaseExecution, CaseInput
from ..models import EvaluationRun, Exercise, Submission, TestCase, TestResult, TestSuite
from ..schemas import (
    EvaluationPageRead,
    EvaluationRead,
    EvaluationSummaryRead,
    SubmissionCreate,
    TestResultRead,
)
from .evaluation_recovery_service import EXECUTION_LEASE_SECONDS

ERROR_MESSAGES = {
    "syntax_error": "Submitted source contains a syntax error.",
    "missing_function": "The required exercise function was not defined.",
    "runtime_error": "The submitted function raised an exception.",
    "timeout": "Execution exceeded the configured time limit.",
    "output_limit": "Execution output exceeded the configured limit.",
}
ERROR_STATUSES = set(ERROR_MESSAGES)
INVALID_SUBMISSION_STATUSES = {"syntax_error", "missing_function"}
logger = logging.getLogger(__name__)


class ExecutionRunner(Protocol):
    """Small interface implemented by the fixed Docker execution adapter."""

    def execute(
        self,
        source_code: str,
        function_name: str,
        test_cases: Sequence[CaseInput],
    ) -> list[CaseExecution]: ...


class SuiteNotFoundError(Exception):
    """The requested official suite does not exist."""


class ExerciseNotFoundError(Exception):
    """The requested history filter does not match a known exercise."""


class ExecutionUnavailableError(Exception):
    """The isolated infrastructure failed; the evaluation ID is retained."""

    def __init__(self, evaluation_id: int) -> None:
        super().__init__("Isolated execution is unavailable.")
        self.evaluation_id = evaluation_id


class EvaluationService:
    """Execute one source submission against a suite and store its report."""

    def __init__(self, runner: ExecutionRunner) -> None:
        self._runner = runner

    def submit(
        self, session: Session, request: SubmissionCreate
    ) -> EvaluationRead:
        """Validate catalog membership, execute, compare, and persist a run."""
        source_size = len(request.source_code.encode("utf-8"))
        if source_size > MAX_SOURCE_BYTES:
            raise ValueError("Source code exceeds the configured limit")

        suite = session.scalar(
            select(TestSuite)
            .where(TestSuite.slug == request.test_suite_slug)
            .options(
                joinedload(TestSuite.exercise),
                selectinload(TestSuite.test_cases),
            )
        )
        if suite is None:
            raise SuiteNotFoundError

        test_cases = sorted(suite.test_cases, key=lambda case: case.case_number)
        if not test_cases:
            raise SuiteNotFoundError

        submission = Submission(
            exercise_id=suite.exercise_id,
            test_suite_id=suite.id,
            source_code=request.source_code,
            exercise=suite.exercise,
            test_suite=suite,
        )
        execution_owner = str(uuid4())
        run = EvaluationRun(
            submission=submission,
            status="running",
            total_tests=0,
            passed_tests=0,
            failed_tests=0,
            error_tests=0,
            success_rate=None,
            duration_ms=0,
            execution_owner=execution_owner,
            lease_expires_at=(
                datetime.now(timezone.utc)
                + timedelta(seconds=EXECUTION_LEASE_SECONDS)
            ),
        )
        session.add(submission)
        session.add(run)
        session.commit()

        started = time.monotonic()
        try:
            runner_cases = [
                CaseInput(case_number=case.case_number, input_data=case.input_data)
                for case in test_cases
            ]
            outcomes = self._runner.execute(
                request.source_code,
                suite.exercise.function_name,
                runner_cases,
            )
        except ContainerTimedOutError:
            duration_ms = _elapsed_ms(started)
            return self._persist_failure(
                session,
                submission,
                run,
                execution_owner,
                status="timed_out",
                failure_message="The full evaluation exceeded its time limit; no complete set of test outcomes was recorded.",
                duration_ms=duration_ms,
            )
        except ContainerOutputLimitError:
            duration_ms = _elapsed_ms(started)
            return self._persist_failure(
                session,
                submission,
                run,
                execution_owner,
                status="output_limit",
                failure_message="The evaluation exceeded the configured output limit; no complete set of test outcomes was recorded.",
                duration_ms=duration_ms,
            )
        except ExecutionInfrastructureError as error:
            duration_ms = _elapsed_ms(started)
            saved = self._persist_failure(
                session,
                submission,
                run,
                execution_owner,
                status="infrastructure_error",
                failure_message="Isolated execution is unavailable.",
                duration_ms=duration_ms,
            )
            # Do not surface the underlying Docker/OS exception to the API.
            raise ExecutionUnavailableError(saved.id) from error
        except Exception as error:
            return self._persist_internal_failure(
                session, submission, run, execution_owner, _elapsed_ms(started), error
            )

        duration_ms = _elapsed_ms(started)
        try:
            self._validate_outcomes(outcomes, test_cases)
        except Exception as error:
            return self._persist_internal_failure(
                session, submission, run, execution_owner, duration_ms, error
            )
        has_invalid_source = any(
            outcome.status in INVALID_SUBMISSION_STATUSES for outcome in outcomes
        )
        run_status = "invalid_submission" if has_invalid_source else "completed"
        try:
            return self._persist_completed(
                session,
                submission,
                run,
                execution_owner,
                suite,
                test_cases,
                outcomes,
                run_status=run_status,
                duration_ms=duration_ms,
            )
        except Exception as error:
            return self._persist_internal_failure(
                session, submission, run, execution_owner, duration_ms, error
            )

    def _persist_internal_failure(
        self,
        session: Session,
        submission: Submission,
        run: EvaluationRun,
        execution_owner: str,
        duration_ms: int,
        error: Exception,
    ) -> EvaluationRead:
        """Store a safe terminal record after an unexpected evaluation failure."""
        logger.error(
            "Evaluation failed internally for submission %s (%s)",
            submission.id,
            type(error).__name__,
        )
        return self._persist_failure(
            session,
            submission,
            run,
            execution_owner,
            status="internal_error",
            failure_message="Evaluation could not be completed.",
            duration_ms=duration_ms,
        )

    def _persist_failure(
        self,
        session: Session,
        submission: Submission,
        run: EvaluationRun,
        execution_owner: str,
        *,
        status: str,
        failure_message: str,
        duration_ms: int,
    ) -> EvaluationRead:
        """Replace partial results with one safe, terminal failure record."""
        session.rollback()
        transitioned = self._transition_run(
            session,
            run.id,
            execution_owner,
            status=status,
            total_tests=0,
            passed_tests=0,
            failed_tests=0,
            error_tests=0,
            success_rate=None,
            duration_ms=duration_ms,
            failure_message=failure_message,
        )
        if not transitioned:
            return self._current_evaluation(session, run.id)
        session.commit()
        run.status = status
        run.total_tests = 0
        run.passed_tests = 0
        run.failed_tests = 0
        run.error_tests = 0
        run.success_rate = None
        run.duration_ms = duration_ms
        run.failure_message = failure_message
        run.execution_owner = None
        run.lease_expires_at = None
        return _evaluation_read(run, submission=submission)

    @staticmethod
    def _transition_run(
        session: Session,
        evaluation_id: int,
        execution_owner: str,
        **values,
    ) -> bool:
        """Atomically claim a terminal transition for the current run owner."""
        result = session.execute(
            update(EvaluationRun)
            .where(
                EvaluationRun.id == evaluation_id,
                EvaluationRun.status == "running",
                EvaluationRun.execution_owner == execution_owner,
            )
            .values(execution_owner=None, lease_expires_at=None, **values)
            .execution_options(synchronize_session=False)
        )
        return result.rowcount == 1

    def _current_evaluation(
        self, session: Session, evaluation_id: int
    ) -> EvaluationRead:
        """Return a state won by recovery or another terminal writer."""
        session.rollback()
        current = self.get_evaluation(session, evaluation_id)
        if current is None:
            raise RuntimeError("Accepted evaluation record is missing")
        return current

    def get_evaluation(self, session: Session, evaluation_id: int) -> EvaluationRead | None:
        """Load one persisted report, including its source and test snapshots."""
        run = session.scalar(
            select(EvaluationRun)
            .where(EvaluationRun.id == evaluation_id)
            .options(
                joinedload(EvaluationRun.submission).joinedload(Submission.exercise),
                joinedload(EvaluationRun.submission).joinedload(Submission.test_suite),
                selectinload(EvaluationRun.test_results),
            )
        )
        return _evaluation_read(run) if run is not None else None

    @staticmethod
    def list_evaluations(
        session: Session,
        *,
        limit: int,
        offset: int,
        exercise_slug: str | None,
    ) -> EvaluationPageRead:
        """Return compact evaluation summaries, newest first, with pagination."""
        filters = []
        if exercise_slug is not None:
            exercise_id = session.scalar(
                select(Exercise.id).where(Exercise.slug == exercise_slug)
            )
            if exercise_id is None:
                raise ExerciseNotFoundError
            filters.append(Submission.exercise_id == exercise_id)

        count_query = (
            select(func.count(EvaluationRun.id))
            .join(EvaluationRun.submission)
            .where(*filters)
        )
        total = session.scalar(count_query) or 0

        rows = session.execute(
            select(
                EvaluationRun.id,
                Exercise.slug.label("exercise_slug"),
                Exercise.title.label("exercise_title"),
                TestSuite.slug.label("test_suite_slug"),
                TestSuite.name.label("test_suite_name"),
                EvaluationRun.created_at,
                EvaluationRun.status,
                EvaluationRun.passed_tests,
                EvaluationRun.failed_tests,
                EvaluationRun.total_tests,
                EvaluationRun.success_rate,
                EvaluationRun.duration_ms,
            )
            .join(EvaluationRun.submission)
            .join(Submission.exercise)
            .join(Submission.test_suite)
            .where(*filters)
            .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
            .limit(limit)
            .offset(offset)
        ).mappings()

        return EvaluationPageRead(
            items=[EvaluationSummaryRead.model_validate(row) for row in rows],
            total=total,
            limit=limit,
            offset=offset,
        )

    def _persist_completed(
        self,
        session: Session,
        submission: Submission,
        run: EvaluationRun,
        execution_owner: str,
        suite: TestSuite,
        test_cases: Sequence[TestCase],
        outcomes: Sequence[CaseExecution],
        *,
        run_status: str,
        duration_ms: int,
    ) -> EvaluationRead:
        cases_by_number = {case.case_number: case for case in test_cases}
        passed = failed = errors = 0
        records = []
        for outcome in outcomes:
            case = cases_by_number[outcome.case_number]
            if outcome.status == "returned":
                is_match = compare_results(outcome.actual, case.expected_output)
                status = "passed" if is_match else "failed"
                error_message = None
                actual_output = outcome.actual
                if is_match:
                    passed += 1
                else:
                    failed += 1
            else:
                status = outcome.status
                error_message = ERROR_MESSAGES[status]
                actual_output = None
                errors += 1
            records.append(
                TestResult(
                    test_case_id=case.id,
                    case_number=case.case_number,
                    input_data=case.input_data,
                    expected_output=case.expected_output,
                    actual_output=actual_output,
                    status=status,
                    error_message=error_message,
                    duration_ms=outcome.duration_ms,
                )
            )

        total = len(test_cases)
        session.rollback()
        transitioned = self._transition_run(
            session,
            run.id,
            execution_owner,
            status=run_status,
            total_tests=total,
            passed_tests=passed,
            failed_tests=failed,
            error_tests=errors,
            success_rate=(passed / total * 100.0) if total else None,
            duration_ms=duration_ms,
            failure_message=None,
        )
        if not transitioned:
            return self._current_evaluation(session, run.id)
        for record in records:
            record.evaluation_run_id = run.id
        session.add_all(records)
        session.commit()
        run.status = run_status
        run.total_tests = total
        run.passed_tests = passed
        run.failed_tests = failed
        run.error_tests = errors
        run.success_rate = (passed / total * 100.0) if total else None
        run.duration_ms = duration_ms
        run.failure_message = None
        run.execution_owner = None
        run.lease_expires_at = None
        return _evaluation_read(
            run, submission=submission, suite=suite, test_results=records
        )

    @staticmethod
    def _validate_outcomes(
        outcomes: Sequence[CaseExecution], test_cases: Sequence[TestCase]
    ) -> None:
        actual_numbers = [outcome.case_number for outcome in outcomes]
        expected_numbers = [case.case_number for case in test_cases]
        if sorted(actual_numbers) != sorted(expected_numbers):
            raise RuntimeError("Execution adapter returned an incomplete result set")


def _evaluation_read(
    run: EvaluationRun,
    *,
    submission: Submission | None = None,
    suite: TestSuite | None = None,
    test_results: Sequence[TestResult] | None = None,
) -> EvaluationRead:
    submission = submission or run.submission
    suite = suite or submission.test_suite
    return EvaluationRead(
        id=run.id,
        submission_id=submission.id,
        exercise_slug=submission.exercise.slug,
        test_suite_slug=suite.slug,
        source_code=submission.source_code,
        status=run.status,
        total_tests=run.total_tests,
        passed_tests=run.passed_tests,
        failed_tests=run.failed_tests,
        error_tests=run.error_tests,
        success_rate=run.success_rate,
        duration_ms=run.duration_ms,
        failure_message=run.failure_message,
        created_at=run.created_at,
        test_results=[
            TestResultRead.model_validate(result)
            for result in sorted(
                test_results if test_results is not None else run.test_results,
                key=lambda row: row.case_number,
            )
        ],
    )


def _elapsed_ms(started: float) -> int:
    return max(0, int((time.monotonic() - started) * 1000))
