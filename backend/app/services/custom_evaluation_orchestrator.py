"""Coordinate custom validation, durable lifecycle, and an injected adapter.

This module deliberately provides no production execution adapter and is not
registered with the HTTP application. Tests use a trusted fake adapter; any
future adapter must preserve the existing isolated execution boundary.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import time
from typing import Callable, Literal, Protocol, Sequence

from sqlalchemy.orm import sessionmaker

from ..schemas import (
    CustomEvaluationCreate,
    CustomEvaluationRead,
    CustomExecutionOutcome,
    PreparedCustomEvaluation,
)
from .custom_evaluation_service import (
    ActiveCustomEvaluationError,
    CustomEvaluationLease,
    CustomEvaluationService,
    CustomEvaluationTransitionError,
)
from .custom_validation_service import prepare_custom_evaluation


@dataclass(frozen=True)
class CustomExecutionCaseInput:
    """Minimum input needed to invoke one selected function test."""

    case_index: int
    args: list[object]
    kwargs: dict[str, object]


@dataclass(frozen=True)
class CustomExecutionRequest:
    """Untrusted execution payload with trusted expectations withheld."""

    source_code: str
    function_name: str
    test_cases: tuple[CustomExecutionCaseInput, ...]


@dataclass(frozen=True)
class CustomExecutionBatch:
    """Case outcomes from an injected adapter, not an execution implementation."""

    outcomes: Sequence[CustomExecutionOutcome]
    duration_ms: int


@dataclass(frozen=True)
class CustomRunFailure:
    """A whole-run failure reported by an adapter without fabricated cases."""

    status: Literal[
        "timed_out", "output_limit", "infrastructure_error", "internal_error"
    ]
    duration_ms: int


class CustomOutcomeAdapter(Protocol):
    """Future adapter boundary; Phase 2D.4B supplies only test doubles."""

    def execute(
        self, request: CustomExecutionRequest
    ) -> CustomExecutionBatch | CustomRunFailure:
        """Return trusted structured outcomes for the orchestration service."""


class CustomEvaluationOrchestrationError(RuntimeError):
    """Unexpected orchestration failure with a safe persisted-record reference."""

    def __init__(self, evaluation_id: int) -> None:
        super().__init__("Custom evaluation could not be completed.")
        self.evaluation_id = evaluation_id


class CustomEvaluationOrchestrator:
    """Validate, durably create, coordinate an adapter, and finalize a report."""

    def __init__(
        self,
        session_factory: sessionmaker,
        outcome_adapter: CustomOutcomeAdapter,
        lifecycle_service: CustomEvaluationService | None = None,
        monotonic_clock: Callable[[], float] | None = None,
    ) -> None:
        self._session_factory = session_factory
        self._outcome_adapter = outcome_adapter
        self._lifecycle = lifecycle_service or CustomEvaluationService()
        self._monotonic_clock = monotonic_clock or time.monotonic

    def evaluate(
        self,
        request: CustomEvaluationCreate,
        *,
        now: datetime | None = None,
    ) -> CustomEvaluationRead:
        """Run the application orchestration using only the injected adapter."""
        prepared = prepare_custom_evaluation(request)
        # create() commits before returning. The context closes this fresh
        # session before the adapter is invoked.
        with self._session_factory() as session:
            lease = self._lifecycle.create(session, prepared, now=now)

        # Match the official service's duration boundary: after the durable
        # running record commits and immediately before adapter preparation and
        # work. Wall-clock timestamps remain owned by the lifecycle service.
        started = self._monotonic_clock()
        try:
            adapter_request = _execution_request(prepared)
            adapter_result = self._outcome_adapter.execute(adapter_request)
        except Exception:
            self._persist_internal_failure(
                lease, duration_ms=self._elapsed_ms(started), now=now
            )
            raise CustomEvaluationOrchestrationError(lease.evaluation_id) from None

        if isinstance(adapter_result, CustomRunFailure):
            try:
                return self._persist_run_failure(lease, adapter_result, now=now)
            except CustomEvaluationTransitionError:
                raise
            except Exception:
                self._persist_internal_failure(
                    lease, duration_ms=self._elapsed_ms(started), now=now
                )
                raise CustomEvaluationOrchestrationError(lease.evaluation_id) from None
        if not isinstance(adapter_result, CustomExecutionBatch):
            self._persist_internal_failure(
                lease, duration_ms=self._elapsed_ms(started), now=now
            )
            raise CustomEvaluationOrchestrationError(lease.evaluation_id)

        try:
            with self._session_factory() as session:
                return self._lifecycle.finalize(
                    session,
                    lease,
                    adapter_result.outcomes,
                    duration_ms=adapter_result.duration_ms,
                    now=now,
                )
        except CustomEvaluationTransitionError:
            # A recovery or competing terminal transition already won. Never
            # retry with a different owner or overwrite that terminal state.
            raise
        except Exception:
            self._persist_internal_failure(
                lease, duration_ms=self._elapsed_ms(started), now=now
            )
            raise CustomEvaluationOrchestrationError(lease.evaluation_id) from None

    def _persist_run_failure(
        self,
        lease: CustomEvaluationLease,
        failure: CustomRunFailure,
        *,
        now: datetime | None,
    ) -> CustomEvaluationRead:
        with self._session_factory() as session:
            return self._lifecycle.fail(
                session,
                lease,
                status=failure.status,
                duration_ms=failure.duration_ms,
                now=now,
            )

    def _persist_internal_failure(
        self,
        lease: CustomEvaluationLease,
        *,
        duration_ms: int,
        now: datetime | None,
    ) -> None:
        try:
            with self._session_factory() as session:
                self._lifecycle.fail(
                    session,
                    lease,
                    status="internal_error",
                    duration_ms=duration_ms,
                    now=now,
                )
        except CustomEvaluationTransitionError:
            # Recovery or another terminal transition has already resolved it.
            return
        except Exception:
            # The lease remains recoverable if persistence itself is unavailable.
            raise CustomEvaluationOrchestrationError(lease.evaluation_id) from None

    def _elapsed_ms(self, started: float) -> int:
        """Measure work with a monotonic clock and keep duration non-negative."""
        return max(0, int((self._monotonic_clock() - started) * 1000))


def _execution_request(prepared: PreparedCustomEvaluation) -> CustomExecutionRequest:
    """Project trusted snapshot into the minimum adapter input shape."""
    cases = tuple(
        CustomExecutionCaseInput(
            case_index=index,
            args=case["args"],
            kwargs=case["kwargs"],
        )
        for index, case in enumerate(prepared.test_cases_snapshot, start=1)
    )
    return CustomExecutionRequest(
        source_code=prepared.source_code,
        function_name=prepared.function_name,
        test_cases=cases,
    )
