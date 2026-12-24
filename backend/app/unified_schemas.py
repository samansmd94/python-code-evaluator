"""Public summaries for unified evaluation history and analytics."""

from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, field_validator

from .schemas import DashboardRangeRead, RunStatus

EvaluationKind = Literal["official", "custom"]
KindFilter = Literal["all", "official", "custom"]
HistorySort = Literal["newest", "oldest"]


class UnifiedEvaluationRead(BaseModel):
    id: int
    kind: EvaluationKind
    name: str
    function_name: str
    exercise_slug: str | None
    test_suite_name: str | None
    status: RunStatus
    total_tests: int
    passed_tests: int
    failed_tests: int
    error_tests: int
    success_rate: float | None
    duration_ms: int
    created_at: datetime
    completed_at: datetime | None

    @field_validator("created_at", "completed_at")
    @classmethod
    def timestamps_are_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class UnifiedHistoryRead(BaseModel):
    items: list[UnifiedEvaluationRead]
    total: int
    limit: int
    offset: int


class UnifiedMetricsRead(BaseModel):
    total_evaluations: int
    official_evaluations: int
    custom_evaluations: int
    completed_evaluations: int
    running_evaluations: int
    evaluations_with_failed_tests: int
    evaluations_with_errors: int
    interrupted_evaluations: int
    terminal_failure_evaluations: int
    cases_with_recorded_outcomes: int
    passed_tests: int
    failed_tests: int
    error_tests: int
    overall_test_pass_rate: float | None


class UnifiedActivityRead(BaseModel):
    date: date
    evaluations: int
    passed_tests: int
    failed_tests: int
    error_tests: int


class KindPerformanceRead(BaseModel):
    kind: EvaluationKind
    metrics: UnifiedMetricsRead


class UnifiedDashboardRead(BaseModel):
    range: DashboardRangeRead
    kind: KindFilter
    overview: UnifiedMetricsRead
    activity: list[UnifiedActivityRead]
    kind_breakdown: list[KindPerformanceRead]
    recent_evaluations: list[UnifiedEvaluationRead]
