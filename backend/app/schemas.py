"""Pydantic response schemas for the read-only catalog API."""

from datetime import date, datetime
import math
from typing import Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    field_validator,
    model_validator,
)

from .custom_limits import (
    MAX_CUSTOM_CASE_NAME_LENGTH,
    MAX_CUSTOM_NAME_LENGTH,
    MAX_FUNCTION_PARAMETERS,
    MAX_NORMALIZED_SIGNATURE_BYTES,
    MAX_ORIGINAL_FILENAME_LENGTH,
)
from .execution.limits import MAX_SOURCE_BYTES

Difficulty = Literal["beginner", "intermediate", "advanced"]


class ExerciseExample(BaseModel):
    """A public example input and output shown with an exercise."""

    input: list[Any]
    output: Any


class ExerciseRead(BaseModel):
    """Exercise metadata returned by list and detail endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    slug: str
    title: str
    description: str
    function_name: str
    function_signature: str
    difficulty: Difficulty
    requirements: list[str]
    examples: list[ExerciseExample]
    created_at: datetime


class TestSuiteRead(BaseModel):
    """Test suite metadata with a computed count of its official cases."""

    id: int
    slug: str
    exercise_slug: str
    name: str
    description: str
    version: int
    case_count: int = Field(ge=0)
    created_at: datetime


class TestCaseRead(BaseModel):
    """A public official case, returned only by read-only endpoints."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    test_suite_id: int
    case_number: int
    input_data: list[Any]
    expected_output: Any
    created_at: datetime


class SubmissionCreate(BaseModel):
    """Validated request for one source submission against a known suite."""

    model_config = ConfigDict(extra="forbid")

    test_suite_slug: str = Field(min_length=1, max_length=100)
    source_code: str = Field(min_length=1, max_length=MAX_SOURCE_BYTES)

    @field_validator("source_code")
    @classmethod
    def source_must_fit_utf8_limit(cls, value: str) -> str:
        if len(value.encode("utf-8")) > MAX_SOURCE_BYTES:
            raise ValueError("source code exceeds the maximum allowed size")
        return value


TestOutcomeStatus = Literal[
    "passed",
    "failed",
    "syntax_error",
    "missing_function",
    "runtime_error",
    "timeout",
    "output_limit",
]
RunStatus = Literal[
    "completed",
    "invalid_submission",
    "timed_out",
    "output_limit",
    "infrastructure_error",
    "internal_error",
    "running",
    "interrupted",
]


class TestResultRead(BaseModel):
    """One persisted result with input and expected-value snapshots."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    test_case_id: int | None
    case_number: int
    input_data: list[Any]
    expected_output: Any
    actual_output: Any
    status: TestOutcomeStatus
    error_message: str | None
    duration_ms: int


class EvaluationRead(BaseModel):
    """Evaluation response and history detail representation."""

    id: int
    submission_id: int
    exercise_slug: str
    test_suite_slug: str
    source_code: str
    status: RunStatus
    total_tests: int
    passed_tests: int
    failed_tests: int
    error_tests: int
    success_rate: float | None
    duration_ms: int
    failure_message: str | None
    created_at: datetime
    test_results: list[TestResultRead]


class EvaluationSummaryRead(BaseModel):
    """Compact, non-sensitive information for evaluation history listings."""

    id: int
    exercise_slug: str
    exercise_title: str
    test_suite_slug: str
    test_suite_name: str
    created_at: datetime
    status: RunStatus
    passed_tests: int
    failed_tests: int
    total_tests: int
    success_rate: float | None
    duration_ms: int


class EvaluationPageRead(BaseModel):
    """One bounded page of history summaries and the matching total count."""

    items: list[EvaluationSummaryRead]
    total: int
    limit: int
    offset: int


class DashboardRangeRead(BaseModel):
    """UTC calendar window used for ranged dashboard sections."""

    days: Literal[7, 30]
    start_date: date
    end_date: date
    timezone: Literal["UTC"] = "UTC"


class DashboardOverviewRead(BaseModel):
    """All-time run totals and counts for known per-case outcomes."""

    total_evaluations: int
    completed_evaluations: int
    evaluations_with_failed_tests: int
    evaluations_with_errors: int
    cases_with_recorded_outcomes: int
    passed_tests: int
    failed_tests: int
    error_tests: int
    overall_test_pass_rate: float | None


class DashboardActivityDayRead(BaseModel):
    """Run and test-outcome counts recorded on one UTC calendar date."""

    date: date
    evaluations: int
    passed_tests: int
    failed_tests: int
    error_tests: int


class DashboardExerciseRead(BaseModel):
    """Evaluation and known test-outcome counts for one exercise."""

    exercise_slug: str
    exercise_title: str
    evaluations: int
    cases_with_recorded_outcomes: int
    passed_tests: int
    failed_tests: int
    error_tests: int
    pass_rate: float | None


class DashboardRecentEvaluationRead(BaseModel):
    """Safe recent evaluation summary without source or test details."""

    id: int
    exercise_slug: str
    exercise_title: str
    test_suite_slug: str
    test_suite_name: str
    created_at: datetime
    status: RunStatus
    cases_with_recorded_outcomes: int
    passed_tests: int
    failed_tests: int
    error_tests: int
    success_rate: float | None
    duration_ms: int


class DashboardAnalyticsRead(BaseModel):
    """Real database-backed data for the analytics dashboard."""

    range: DashboardRangeRead
    overview: DashboardOverviewRead
    activity: list[DashboardActivityDayRead]
    exercise_breakdown: list[DashboardExerciseRead]
    recent_evaluations: list[DashboardRecentEvaluationRead]


class ExecutionFailureDetail(BaseModel):
    """Safe public detail for isolated-runner infrastructure failures."""

    message: str
    evaluation_id: int


class CustomAPIErrorDetail(BaseModel):
    """Stable public error envelope for custom evaluator API operations."""

    code: Literal[
        "request_too_large",
        "source_too_large",
        "test_suite_too_large",
        "invalid_request",
        "invalid_source",
        "invalid_test_suite",
        "unsupported_function",
        "custom_evaluation_not_found",
        "custom_schema_unavailable",
        "active_evaluation_conflict",
        "evaluation_interrupted",
        "execution_unavailable",
        "internal_error",
    ]
    message: str
    evaluation_id: int | None = None


class CustomAPIErrorResponse(BaseModel):
    """FastAPI error response envelope used by custom evaluator routes."""

    detail: CustomAPIErrorDetail


class ComparisonSettings(BaseModel):
    """Strict comparator options shared by custom suites and evaluations."""

    model_config = ConfigDict(extra="forbid", strict=True)

    mode: Literal["exact", "tolerance"] = "exact"
    tolerance: float | None = None

    @field_validator("tolerance", mode="before")
    @classmethod
    def normalize_tolerance(cls, value: Any) -> float | None:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("tolerance must be a finite number")
        normalized = float(value)
        if not math.isfinite(normalized) or normalized < 0:
            raise ValueError("tolerance must be finite and non-negative")
        return normalized

    @model_validator(mode="after")
    def validate_mode_and_tolerance(self) -> "ComparisonSettings":
        if self.mode == "exact" and self.tolerance is not None:
            raise ValueError("exact comparison cannot include a tolerance")
        if self.mode == "tolerance" and self.tolerance is None:
            raise ValueError("tolerance comparison requires a tolerance")
        return self


class CustomTestCaseCreate(BaseModel):
    """Strict, JSON-compatible definition for one custom test case."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: StrictStr = Field(min_length=1, max_length=MAX_CUSTOM_CASE_NAME_LENGTH)
    args: list[Any] = Field(default_factory=list)
    kwargs: dict[str, Any] = Field(default_factory=dict)
    expected: Any = Field(...)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_name(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("name")
    @classmethod
    def name_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("test case name must not be blank")
        return value


class CustomTestSuiteDocument(BaseModel):
    """Versioned canonical representation of a custom test suite."""

    model_config = ConfigDict(extra="forbid", strict=True)

    format: Literal["python-code-evaluator.test-suite"]
    version: Literal[1]
    name: StrictStr = Field(min_length=1, max_length=MAX_CUSTOM_NAME_LENGTH)
    function_name: StrictStr = Field(min_length=1, max_length=100)
    comparison: ComparisonSettings = Field(default_factory=ComparisonSettings)
    test_cases: list[CustomTestCaseCreate] = Field(min_length=1, max_length=50)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_suite_name(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("function_name")
    @classmethod
    def function_name_is_identifier(cls, value: str) -> str:
        if not value.isidentifier():
            raise ValueError("function_name must be a valid Python identifier")
        return value

    @model_validator(mode="after")
    def case_names_are_unique(self) -> "CustomTestSuiteDocument":
        names = [case.name.casefold() for case in self.test_cases]
        if len(names) != len(set(names)):
            raise ValueError("test case names must be unique, ignoring case")
        return self

    @field_validator("name")
    @classmethod
    def suite_name_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("suite name must not be blank")
        return value


class SourceInspectionRequest(BaseModel):
    """Request for bounded static inspection; source is never executed."""

    model_config = ConfigDict(extra="forbid", strict=True)

    source_code: StrictStr
    original_filename: StrictStr | None = Field(
        default=None, max_length=MAX_ORIGINAL_FILENAME_LENGTH
    )

    @field_validator("source_code")
    @classmethod
    def source_must_be_nonempty(cls, value: str) -> str:
        if not value.removeprefix("\ufeff").strip():
            raise ValueError("source_code must not be empty")
        return value

    @field_validator("original_filename")
    @classmethod
    def filename_must_be_a_simple_python_filename(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if (
            not value
            or value in {".", ".."}
            or "/" in value
            or "\\" in value
            or ":" in value
            or "\x00" in value
            or any(ord(char) < 32 or ord(char) == 127 for char in value)
            or not value.lower().endswith(".py")
        ):
            raise ValueError("original_filename must be a .py filename without a path")
        return value


class ParameterMetadata(BaseModel):
    """Non-evaluated presentation metadata for a function parameter."""

    name: str
    kind: Literal[
        "positional_only",
        "positional_or_keyword",
        "var_positional",
        "keyword_only",
        "var_keyword",
    ]
    annotation: str | None = None
    default_expression: str | None = None


class DetectedFunction(BaseModel):
    """One supported top-level function candidate."""

    name: str = Field(max_length=100)
    signature: str = Field(max_length=MAX_NORMALIZED_SIGNATURE_BYTES)
    parameters: list[ParameterMetadata] = Field(max_length=MAX_FUNCTION_PARAMETERS)
    ambiguous: bool = False


class UnsupportedTarget(BaseModel):
    """Static definition omitted from the selectable target list."""

    name: str = Field(max_length=200)
    reason: str = Field(max_length=80)


class SourceDiagnostic(BaseModel):
    """Bounded parser or inspection diagnostic with optional source location."""

    code: Literal["syntax_error", "inspection_limit", "parser_error"]
    message: str = Field(max_length=400)
    line: int | None = Field(default=None, ge=1)
    column: int | None = Field(default=None, ge=1)
    end_line: int | None = Field(default=None, ge=1)
    end_column: int | None = Field(default=None, ge=1)


class SourceInspectionRead(BaseModel):
    """Static inspection response; it makes no claim about runtime behavior."""

    syntax_valid: bool | None
    bom_removed: bool
    functions: list[DetectedFunction]
    unsupported_targets: list[UnsupportedTarget]
    diagnostic: SourceDiagnostic | None = None


class CustomEvaluationCreate(BaseModel):
    """Validated input shape reserved for the later custom evaluation flow."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: StrictStr = Field(min_length=1, max_length=MAX_CUSTOM_NAME_LENGTH)
    original_filename: StrictStr | None = Field(
        default=None, max_length=MAX_ORIGINAL_FILENAME_LENGTH
    )
    source_code: StrictStr
    function_name: StrictStr = Field(min_length=1, max_length=100)
    comparison: ComparisonSettings = Field(default_factory=ComparisonSettings)
    test_cases: list[CustomTestCaseCreate] = Field(min_length=1, max_length=50)

    @field_validator("name", mode="before")
    @classmethod
    def normalize_evaluation_name(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("name")
    @classmethod
    def evaluation_name_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("evaluation name must not be blank")
        return value

    @field_validator("source_code")
    @classmethod
    def source_must_fit_utf8_limit(cls, value: str) -> str:
        try:
            source_bytes = value.encode("utf-8")
        except UnicodeEncodeError as error:
            raise ValueError("source code must be valid UTF-8 text") from error
        if len(source_bytes) > MAX_SOURCE_BYTES:
            raise ValueError("source code exceeds the 32 KiB limit")
        normalized = value.removeprefix("\ufeff")
        if not normalized.strip():
            raise ValueError("source_code must not be empty")
        return normalized

    @field_validator("original_filename")
    @classmethod
    def filename_must_be_a_simple_python_filename(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if (
            not value
            or value in {".", ".."}
            or "/" in value
            or "\\" in value
            or ":" in value
            or "\x00" in value
            or any(ord(char) < 32 or ord(char) == 127 for char in value)
            or not value.lower().endswith(".py")
        ):
            raise ValueError("original_filename must be a .py filename without a path")
        return value

    @field_validator("function_name")
    @classmethod
    def target_must_be_identifier(cls, value: str) -> str:
        if not value.isidentifier():
            raise ValueError("function_name must be a valid Python identifier")
        return value

    @model_validator(mode="after")
    def custom_case_names_are_unique(self) -> "CustomEvaluationCreate":
        names = [case.name.casefold() for case in self.test_cases]
        if len(names) != len(set(names)):
            raise ValueError("test case names must be unique, ignoring case")
        return self


class PreparedCustomEvaluation(BaseModel):
    """Canonical, database-compatible custom evaluation snapshot for Phase 2D."""

    name: str
    original_filename: str | None
    source_code: str
    function_name: str
    function_signature: str
    comparison_mode: Literal["exact", "tolerance"]
    tolerance: float | None
    test_cases_snapshot: list[dict[str, Any]]
    planned_test_count: int = Field(ge=1, le=50)


class CustomExecutionOutcome(BaseModel):
    """One validated execution value from a future isolated custom runner."""

    model_config = ConfigDict(extra="forbid", strict=True)

    case_index: int = Field(ge=1)
    status: Literal[
        "returned",
        "syntax_error",
        "missing_function",
        "runtime_error",
        "timeout",
        "output_limit",
    ]
    actual: Any = None
    duration_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def errors_cannot_have_a_return_value(self) -> "CustomExecutionOutcome":
        if self.status == "returned" and "actual" not in self.model_fields_set:
            raise ValueError("returned outcomes must include actual, even when null")
        if self.status != "returned" and self.actual is not None:
            raise ValueError("non-returned outcomes cannot include an actual value")
        return self


CustomTestResultStatus = Literal[
    "passed",
    "failed",
    "syntax_error",
    "missing_function",
    "runtime_error",
    "timeout",
    "output_limit",
]


class CustomTestResultRead(BaseModel):
    """Service-layer custom case report without execution ownership metadata."""

    id: int
    case_index: int
    case_name: str
    args_snapshot: list[Any]
    kwargs_snapshot: dict[str, Any]
    expected_output: Any
    actual_output: Any
    status: CustomTestResultStatus
    error_message: str | None
    duration_ms: int


class CustomEvaluationRead(BaseModel):
    """Custom report response without internal execution ownership metadata."""

    id: int
    kind: Literal["custom"] = "custom"
    name: str
    original_filename: str | None
    source_code: str
    function_name: str
    function_signature: str
    comparison_mode: Literal["exact", "tolerance"]
    tolerance: float | None
    test_cases_snapshot: list[dict[str, Any]]
    planned_test_count: int
    status: RunStatus
    total_tests: int
    passed_tests: int
    failed_tests: int
    error_tests: int
    success_rate: float | None
    duration_ms: int
    failure_message: str | None
    created_at: datetime
    completed_at: datetime | None
    test_results: list[CustomTestResultRead]
