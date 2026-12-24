"""Durable lifecycle operations for custom evaluations.

This service persists and classifies outcomes supplied by a trusted caller. It
does not execute source code or connect to a runner.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import logging
import math
import sqlite3
from typing import Sequence
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from evaluator.comparator import compare_results

from ..custom_limits import (
    MAX_CUSTOM_SUITE_SNAPSHOT_BYTES,
    MAX_CUSTOM_VALUE_BYTES,
    MAX_INTEGER_DIGITS,
    MAX_JSON_DEPTH,
)
from ..models import CustomEvaluation, CustomTestResult
from ..schemas import (
    ComparisonSettings,
    CustomEvaluationCreate,
    CustomEvaluationRead,
    CustomExecutionOutcome,
    CustomTestCaseCreate,
    CustomTestResultRead,
    PreparedCustomEvaluation,
)
from .evaluation_recovery_service import (
    EXECUTION_LEASE_SECONDS,
    INTERRUPTION_MESSAGE,
)

logger = logging.getLogger(__name__)

_CASE_ERROR_MESSAGES = {
    "syntax_error": "The submitted source contains a syntax error.",
    "missing_function": "The selected function was not defined.",
    "runtime_error": "The selected function raised an exception.",
    "timeout": "The test case exceeded its execution time limit.",
    "output_limit": "The test case exceeded its output limit.",
}
_RUN_FAILURE_MESSAGES = {
    "timed_out": "The complete evaluation exceeded its time limit; no case outcomes were recorded.",
    "output_limit": "The evaluation exceeded its output limit; no case outcomes were recorded.",
    "infrastructure_error": "Isolated execution is unavailable.",
    "internal_error": "Evaluation could not be completed.",
}
_RUN_FAILURE_STATUSES = frozenset(_RUN_FAILURE_MESSAGES)
_INVALID_SUBMISSION_CASE_STATUSES = {"syntax_error", "missing_function"}


class ActiveCustomEvaluationError(Exception):
    """The database already contains the one permitted running custom run."""


class CustomEvaluationNotFoundError(Exception):
    """A requested custom evaluation does not exist."""


class CustomEvaluationTransitionError(Exception):
    """The owner no longer holds a running evaluation that can be finalized."""


class CustomEvaluationOutcomeError(ValueError):
    """Mocked or runner outcomes do not match the saved test snapshot."""


class CustomEvaluationSessionError(RuntimeError):
    """Lifecycle operations require a clean service-scoped SQLAlchemy session."""


@dataclass(frozen=True)
class CustomEvaluationLease:
    """Internal handle required to transition the row created by this service."""

    evaluation_id: int
    execution_owner: str = field(repr=False)


class CustomEvaluationService:
    """Create, finalize, recover, and retrieve custom evaluation records."""

    def create(
        self,
        session: Session,
        prepared: PreparedCustomEvaluation,
        *,
        now: datetime | None = None,
    ) -> CustomEvaluationLease:
        """Commit an immutable snapshot and running lease before external work."""
        self._prepare_session(session)
        canonical = _validate_prepared(prepared)
        snapshot = deepcopy(canonical.test_cases_snapshot)
        if len(snapshot) != canonical.planned_test_count:
            raise CustomEvaluationOutcomeError(
                "Prepared test count does not match its saved test snapshot."
            )
        if len(_json_bytes(snapshot)) > MAX_CUSTOM_SUITE_SNAPSHOT_BYTES:
            raise CustomEvaluationOutcomeError(
                "Prepared test snapshot exceeds the configured size limit."
            )

        created_at = _utc(now)
        # Free only expired custom leases before competing for the partial
        # unique index. Recovery commits separately from the new running row.
        self.recover(session, now=created_at)
        owner = str(uuid4())
        evaluation = CustomEvaluation(
            name=canonical.name,
            original_filename=canonical.original_filename,
            source_code=canonical.source_code,
            function_name=canonical.function_name,
            function_signature=canonical.function_signature,
            comparison_mode=canonical.comparison_mode,
            tolerance=canonical.tolerance,
            test_cases_snapshot=snapshot,
            planned_test_count=canonical.planned_test_count,
            status="running",
            total_tests=0,
            passed_tests=0,
            failed_tests=0,
            error_tests=0,
            success_rate=None,
            duration_ms=0,
            failure_message=None,
            execution_owner=owner,
            lease_expires_at=created_at
            + timedelta(seconds=EXECUTION_LEASE_SECONDS),
            created_at=created_at,
            completed_at=None,
        )
        try:
            with session.begin():
                session.add(evaluation)
                session.flush()
                evaluation_id = evaluation.id
        except IntegrityError as error:
            session.rollback()
            if _is_active_slot_violation(error):
                raise ActiveCustomEvaluationError(
                    "A custom evaluation is already running."
                ) from None
            raise

        return CustomEvaluationLease(evaluation_id, owner)

    def finalize(
        self,
        session: Session,
        lease: CustomEvaluationLease,
        outcomes: Sequence[CustomExecutionOutcome],
        *,
        duration_ms: int,
        now: datetime | None = None,
    ) -> CustomEvaluationRead:
        """Atomically transition the owned run and persist every case result."""
        self._prepare_session(session)
        _validate_duration(duration_ms)
        current_time = _utc(now)

        with session.begin():
            evaluation = session.scalar(
                select(CustomEvaluation)
                .where(CustomEvaluation.id == lease.evaluation_id)
                .options(selectinload(CustomEvaluation.test_results))
            )
            if evaluation is None:
                raise CustomEvaluationNotFoundError
            _require_current_owner(evaluation, lease)
            checked_outcomes = _validate_outcomes(outcomes, evaluation)
            records, passed, failed, errors = _build_results(
                evaluation, checked_outcomes
            )
            total = len(records)
            terminal_status = (
                "invalid_submission"
                if any(
                    item.status in _INVALID_SUBMISSION_CASE_STATUSES
                    for item in checked_outcomes
                )
                else "completed"
            )
            transitioned = session.execute(
                update(CustomEvaluation)
                .where(
                    CustomEvaluation.id == lease.evaluation_id,
                    CustomEvaluation.status == "running",
                    CustomEvaluation.execution_owner == lease.execution_owner,
                )
                .values(
                    status=terminal_status,
                    total_tests=total,
                    passed_tests=passed,
                    failed_tests=failed,
                    error_tests=errors,
                    success_rate=(passed / total * 100.0) if total else None,
                    duration_ms=duration_ms,
                    failure_message=None,
                    execution_owner=None,
                    lease_expires_at=None,
                    completed_at=current_time,
                )
                .execution_options(synchronize_session=False)
            )
            if transitioned.rowcount != 1:
                raise CustomEvaluationTransitionError(
                    "The custom evaluation is no longer running for this owner."
                )
            session.add_all(records)

        return self.get_report(session, lease.evaluation_id)

    def fail(
        self,
        session: Session,
        lease: CustomEvaluationLease,
        *,
        status: str,
        duration_ms: int,
        now: datetime | None = None,
    ) -> CustomEvaluationRead:
        """Persist a safe run-level failure without inventing case outcomes."""
        self._prepare_session(session)
        if status not in _RUN_FAILURE_STATUSES:
            raise ValueError("Unsupported custom evaluation run failure status.")
        _validate_duration(duration_ms)
        current_time = _utc(now)

        with session.begin():
            transitioned = session.execute(
                update(CustomEvaluation)
                .where(
                    CustomEvaluation.id == lease.evaluation_id,
                    CustomEvaluation.status == "running",
                    CustomEvaluation.execution_owner == lease.execution_owner,
                )
                .values(
                    status=status,
                    total_tests=0,
                    passed_tests=0,
                    failed_tests=0,
                    error_tests=0,
                    success_rate=None,
                    duration_ms=duration_ms,
                    failure_message=_RUN_FAILURE_MESSAGES[status],
                    execution_owner=None,
                    lease_expires_at=None,
                    completed_at=current_time,
                )
                .execution_options(synchronize_session=False)
            )
            if transitioned.rowcount != 1:
                self._raise_transition_or_not_found(session, lease.evaluation_id)

        return self.get_report(session, lease.evaluation_id)

    def recover(
        self, session: Session, *, now: datetime | None = None
    ) -> int:
        """Mark expired custom leases interrupted without rerunning source."""
        self._prepare_session(session)
        current_time = _utc(now)
        with session.begin():
            result = session.execute(
                update(CustomEvaluation)
                .where(
                    CustomEvaluation.status == "running",
                    CustomEvaluation.lease_expires_at <= current_time,
                )
                .values(
                    status="interrupted",
                    total_tests=0,
                    passed_tests=0,
                    failed_tests=0,
                    error_tests=0,
                    success_rate=None,
                    duration_ms=0,
                    failure_message=INTERRUPTION_MESSAGE,
                    execution_owner=None,
                    lease_expires_at=None,
                    completed_at=current_time,
                )
                .execution_options(synchronize_session=False)
            )
            return max(0, result.rowcount or 0)

    def get_report(
        self, session: Session, evaluation_id: int
    ) -> CustomEvaluationRead:
        """Retrieve immutable snapshots and ordered results without lease data."""
        evaluation = session.scalar(
            select(CustomEvaluation)
            .where(CustomEvaluation.id == evaluation_id)
            .options(selectinload(CustomEvaluation.test_results))
            .execution_options(populate_existing=True)
        )
        if evaluation is None:
            raise CustomEvaluationNotFoundError
        return CustomEvaluationRead(
            id=evaluation.id,
            kind="custom",
            name=evaluation.name,
            original_filename=evaluation.original_filename,
            source_code=evaluation.source_code,
            function_name=evaluation.function_name,
            function_signature=evaluation.function_signature,
            comparison_mode=evaluation.comparison_mode,
            tolerance=evaluation.tolerance,
            test_cases_snapshot=deepcopy(evaluation.test_cases_snapshot),
            planned_test_count=evaluation.planned_test_count,
            status=evaluation.status,
            total_tests=evaluation.total_tests,
            passed_tests=evaluation.passed_tests,
            failed_tests=evaluation.failed_tests,
            error_tests=evaluation.error_tests,
            success_rate=evaluation.success_rate,
            duration_ms=evaluation.duration_ms,
            failure_message=evaluation.failure_message,
            created_at=evaluation.created_at,
            completed_at=evaluation.completed_at,
            test_results=[
                CustomTestResultRead(
                    id=result.id,
                    case_index=result.case_index,
                    case_name=result.case_name,
                    args_snapshot=deepcopy(result.args_snapshot),
                    kwargs_snapshot=deepcopy(result.kwargs_snapshot),
                    expected_output=deepcopy(result.expected_output),
                    actual_output=deepcopy(result.actual_output),
                    status=result.status,
                    error_message=result.error_message,
                    duration_ms=result.duration_ms,
                )
                for result in sorted(
                    evaluation.test_results, key=lambda item: item.case_index
                )
            ],
        )

    @staticmethod
    def _raise_transition_or_not_found(session: Session, evaluation_id: int) -> None:
        exists = session.scalar(
            select(CustomEvaluation.id).where(CustomEvaluation.id == evaluation_id)
        )
        if exists is None:
            raise CustomEvaluationNotFoundError
        raise CustomEvaluationTransitionError(
            "The custom evaluation is no longer running for this owner."
        )

    @staticmethod
    def _prepare_session(session: Session) -> None:
        """Require a fresh session so a service call cannot commit caller work."""
        if session.new or session.dirty or session.deleted:
            raise CustomEvaluationSessionError(
                "Custom lifecycle operations require a session without pending writes."
            )
        if session.in_transaction():
            raise CustomEvaluationSessionError(
                "Custom lifecycle operations require a session without an active transaction."
            )


def _validate_outcomes(
    outcomes: Sequence[CustomExecutionOutcome], evaluation: CustomEvaluation
) -> list[CustomExecutionOutcome]:
    try:
        checked = [
            item
            if isinstance(item, CustomExecutionOutcome)
            else CustomExecutionOutcome.model_validate(item)
            for item in outcomes
        ]
    except Exception as error:
        raise CustomEvaluationOutcomeError(
            "Execution outcomes do not match the required result format."
        ) from error

    indexes = [item.case_index for item in checked]
    expected_indexes = list(range(1, evaluation.planned_test_count + 1))
    if len(indexes) != len(set(indexes)) or sorted(indexes) != expected_indexes:
        raise CustomEvaluationOutcomeError(
            "Execution outcomes must contain each saved test case exactly once."
        )
    return sorted(checked, key=lambda item: item.case_index)


def _build_results(
    evaluation: CustomEvaluation,
    outcomes: Sequence[CustomExecutionOutcome],
) -> tuple[list[CustomTestResult], int, int, int]:
    snapshot_by_index = {
        index: case
        for index, case in enumerate(evaluation.test_cases_snapshot, start=1)
    }
    records: list[CustomTestResult] = []
    passed = failed = errors = 0
    for outcome in outcomes:
        case = snapshot_by_index[outcome.case_index]
        if outcome.status == "returned":
            _validate_actual_value(outcome.actual)
            is_match = compare_results(
                outcome.actual,
                case["expected"],
                tolerance=(
                    evaluation.tolerance
                    if evaluation.comparison_mode == "tolerance"
                    else None
                ),
            )
            status = "passed" if is_match else "failed"
            error_message = None
            actual_output = outcome.actual
            if is_match:
                passed += 1
            else:
                failed += 1
        else:
            status = outcome.status
            error_message = _CASE_ERROR_MESSAGES[status]
            actual_output = None
            errors += 1
        records.append(
            CustomTestResult(
                custom_evaluation_id=evaluation.id,
                case_index=outcome.case_index,
                case_name=case["name"],
                args_snapshot=deepcopy(case["args"]),
                kwargs_snapshot=deepcopy(case["kwargs"]),
                expected_output=deepcopy(case["expected"]),
                actual_output=deepcopy(actual_output),
                status=status,
                error_message=error_message,
                duration_ms=outcome.duration_ms,
            )
        )
    return records, passed, failed, errors


def _validate_actual_value(value: object) -> None:
    _validate_json_tree(value)
    try:
        encoded = _json_bytes(value)
    except (TypeError, ValueError, RecursionError) as error:
        raise CustomEvaluationOutcomeError(
            "Returned values must be finite JSON-compatible data."
        ) from error
    if len(encoded) > MAX_CUSTOM_VALUE_BYTES:
        raise CustomEvaluationOutcomeError(
            "A returned value exceeds the configured 8 KiB limit."
        )


def _json_bytes(value: object) -> bytes:
    return json.dumps(value, allow_nan=False).encode("utf-8")


def _validate_prepared(
    prepared: PreparedCustomEvaluation,
) -> PreparedCustomEvaluation:
    """Revalidate the prepared DTO at the persistence boundary without execution."""
    if not isinstance(prepared, PreparedCustomEvaluation):
        raise CustomEvaluationOutcomeError(
            "A prepared custom evaluation is required."
        )
    try:
        request = CustomEvaluationCreate(
            name=prepared.name,
            original_filename=prepared.original_filename,
            source_code=prepared.source_code,
            function_name=prepared.function_name,
            comparison=ComparisonSettings(
                mode=prepared.comparison_mode,
                tolerance=prepared.tolerance,
            ),
            test_cases=[
                CustomTestCaseCreate.model_validate(case)
                for case in prepared.test_cases_snapshot
            ],
        )
        from .custom_validation_service import prepare_custom_evaluation

        canonical = prepare_custom_evaluation(request)
    except Exception as error:
        raise CustomEvaluationOutcomeError(
            "Prepared custom evaluation failed validation."
        ) from error
    if (
        canonical.function_signature != prepared.function_signature
        or canonical.planned_test_count != prepared.planned_test_count
        or canonical.test_cases_snapshot != prepared.test_cases_snapshot
    ):
        raise CustomEvaluationOutcomeError(
            "Prepared custom evaluation snapshot is inconsistent."
        )
    return canonical


def _validate_json_tree(value: object) -> None:
    """Require bounded JSON primitives, string object keys, and finite numbers."""
    stack: list[tuple[object, int]] = [(value, 1)]
    while stack:
        current, depth = stack.pop()
        if depth > MAX_JSON_DEPTH:
            raise CustomEvaluationOutcomeError(
                "A returned value exceeds the configured JSON nesting limit."
            )
        if current is None or isinstance(current, (str, bool)):
            continue
        if isinstance(current, int):
            try:
                digit_count = len(str(abs(current)))
            except ValueError as error:
                raise CustomEvaluationOutcomeError(
                    "A returned integer exceeds the supported digit limit."
                ) from error
            if digit_count > MAX_INTEGER_DIGITS:
                raise CustomEvaluationOutcomeError(
                    "A returned integer exceeds the supported digit limit."
                )
            continue
        if isinstance(current, float):
            if not math.isfinite(current):
                raise CustomEvaluationOutcomeError(
                    "Returned values must contain only finite numbers."
                )
            continue
        if isinstance(current, list):
            stack.extend((item, depth + 1) for item in current)
            continue
        if isinstance(current, dict):
            for key, item in current.items():
                if not isinstance(key, str):
                    raise CustomEvaluationOutcomeError(
                        "Returned object keys must be strings."
                    )
                stack.append((key, depth + 1))
                stack.append((item, depth + 1))
            continue
        raise CustomEvaluationOutcomeError(
            "Returned values must use JSON-compatible types."
        )


def _validate_duration(duration_ms: int) -> None:
    if isinstance(duration_ms, bool) or not isinstance(duration_ms, int) or duration_ms < 0:
        raise ValueError("duration_ms must be a non-negative integer")


def _require_current_owner(
    evaluation: CustomEvaluation, lease: CustomEvaluationLease
) -> None:
    if (
        evaluation.status != "running"
        or evaluation.execution_owner != lease.execution_owner
    ):
        raise CustomEvaluationTransitionError(
            "The custom evaluation is no longer running for this owner."
        )


def _is_active_slot_violation(error: IntegrityError) -> bool:
    original = error.orig
    return (
        isinstance(original, sqlite3.IntegrityError)
        and "UNIQUE constraint failed: custom_evaluations.status" in str(original)
    )


def _utc(value: datetime | None) -> datetime:
    current = value or datetime.now(timezone.utc)
    if current.tzinfo is None:
        raise ValueError("lifecycle timestamps must include a timezone")
    return current.astimezone(timezone.utc)
