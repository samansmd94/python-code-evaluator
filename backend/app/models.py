"""SQLAlchemy models for exercises, suites, and official test cases."""

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    """Return a timezone-aware UTC timestamp."""
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base class shared by the backend's database models."""


class Exercise(Base):
    """A programming exercise available to users."""

    __test__ = False
    __tablename__ = "exercises"
    __table_args__ = (
        CheckConstraint(
            "difficulty IN ('beginner', 'intermediate', 'advanced')",
            name="ck_exercises_difficulty",
        ),
        Index("ix_exercises_difficulty", "difficulty"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    function_name: Mapped[str] = mapped_column(String(100), nullable=False)
    function_signature: Mapped[str] = mapped_column(String(240), nullable=False)
    difficulty: Mapped[str] = mapped_column(String(20), nullable=False)
    requirements: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    examples: Mapped[list[dict]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    test_suites: Mapped[list["TestSuite"]] = relationship(
        back_populates="exercise", cascade="all, delete-orphan"
    )
    submissions: Mapped[list["Submission"]] = relationship(back_populates="exercise")


class TestSuite(Base):
    """A versioned collection of official test cases for an exercise."""

    __test__ = False
    __tablename__ = "test_suites"
    __table_args__ = (
        UniqueConstraint("exercise_id", "version", name="uq_test_suites_version"),
        Index("ix_test_suites_exercise_id", "exercise_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    exercise_id: Mapped[int] = mapped_column(
        ForeignKey("exercises.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    exercise: Mapped[Exercise] = relationship(back_populates="test_suites")
    test_cases: Mapped[list["TestCase"]] = relationship(
        back_populates="test_suite", cascade="all, delete-orphan"
    )
    submissions: Mapped[list["Submission"]] = relationship(back_populates="test_suite")


class TestCase(Base):
    """One immutable-by-API input and expected output in a suite."""

    __test__ = False
    __tablename__ = "test_cases"
    __table_args__ = (
        UniqueConstraint("test_suite_id", "case_number", name="uq_test_case_number"),
        Index("ix_test_cases_test_suite_id", "test_suite_id"),
        CheckConstraint("case_number > 0", name="ck_test_cases_case_number"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    test_suite_id: Mapped[int] = mapped_column(
        ForeignKey("test_suites.id", ondelete="CASCADE"), nullable=False
    )
    case_number: Mapped[int] = mapped_column(Integer, nullable=False)
    input_data: Mapped[list] = mapped_column(JSON, nullable=False)
    expected_output: Mapped[object] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    test_suite: Mapped[TestSuite] = relationship(back_populates="test_cases")


class Submission(Base):
    """One submitted source file associated with a trusted exercise and suite."""

    __test__ = False
    __tablename__ = "submissions"
    __table_args__ = (
        CheckConstraint("length(source_code) <= 32768", name="ck_submissions_source_size"),
        Index("ix_submissions_exercise_id", "exercise_id"),
        Index("ix_submissions_test_suite_id", "test_suite_id"),
        Index("ix_submissions_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    exercise_id: Mapped[int] = mapped_column(
        ForeignKey("exercises.id", ondelete="RESTRICT"), nullable=False
    )
    test_suite_id: Mapped[int] = mapped_column(
        ForeignKey("test_suites.id", ondelete="RESTRICT"), nullable=False
    )
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    exercise: Mapped[Exercise] = relationship(back_populates="submissions")
    test_suite: Mapped[TestSuite] = relationship(back_populates="submissions")
    evaluation_run: Mapped["EvaluationRun"] = relationship(
        back_populates="submission", cascade="all, delete-orphan", uselist=False
    )


class EvaluationRun(Base):
    """Summary for one isolated evaluation attempt."""

    __test__ = False
    __tablename__ = "evaluation_runs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed', 'invalid_submission', 'timed_out', "
            "'output_limit', 'infrastructure_error', 'internal_error', "
            "'running', 'interrupted')",
            name="ck_evaluation_runs_status",
        ),
        CheckConstraint(
            "(status = 'running' AND execution_owner IS NOT NULL "
            "AND lease_expires_at IS NOT NULL) OR "
            "(status != 'running' AND execution_owner IS NULL "
            "AND lease_expires_at IS NULL)",
            name="ck_evaluation_runs_lease_state",
        ),
        CheckConstraint(
            "status NOT IN ('running', 'interrupted') OR "
            "(total_tests = 0 AND passed_tests = 0 AND failed_tests = 0 "
            "AND error_tests = 0 AND success_rate IS NULL)",
            name="ck_evaluation_runs_no_outcomes_for_lifecycle_states",
        ),
        CheckConstraint("total_tests >= 0", name="ck_evaluation_runs_total_tests"),
        CheckConstraint("passed_tests >= 0", name="ck_evaluation_runs_passed_tests"),
        CheckConstraint("failed_tests >= 0", name="ck_evaluation_runs_failed_tests"),
        CheckConstraint("error_tests >= 0", name="ck_evaluation_runs_error_tests"),
        CheckConstraint("duration_ms >= 0", name="ck_evaluation_runs_duration"),
        CheckConstraint(
            "success_rate >= 0 AND success_rate <= 100",
            name="ck_evaluation_runs_success_rate",
        ),
        Index("ix_evaluation_runs_created_at", "created_at"),
        Index(
            "ix_evaluation_runs_status_lease_expires_at",
            "status",
            "lease_expires_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    submission_id: Mapped[int] = mapped_column(
        ForeignKey("submissions.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    total_tests: Mapped[int] = mapped_column(Integer, nullable=False)
    passed_tests: Mapped[int] = mapped_column(Integer, nullable=False)
    failed_tests: Mapped[int] = mapped_column(Integer, nullable=False)
    error_tests: Mapped[int] = mapped_column(Integer, nullable=False)
    success_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    failure_message: Mapped[str | None] = mapped_column(String(200), nullable=True)
    execution_owner: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    submission: Mapped[Submission] = relationship(back_populates="evaluation_run")
    test_results: Mapped[list["TestResult"]] = relationship(
        back_populates="evaluation_run", cascade="all, delete-orphan"
    )


class CustomEvaluation(Base):
    """Immutable input snapshot and lifecycle summary for a custom evaluation.

    Source, selected function, comparison settings, and the complete ordered
    case definitions are captured before execution. Only lifecycle fields and
    aggregate result fields are expected to change after creation.
    """

    __test__ = False
    __tablename__ = "custom_evaluations"
    __table_args__ = (
        CheckConstraint(
            "length(name) BETWEEN 1 AND 150",
            name="ck_custom_evaluations_name_length",
        ),
        CheckConstraint(
            "original_filename IS NULL OR length(original_filename) <= 255",
            name="ck_custom_evaluations_filename_length",
        ),
        CheckConstraint(
            "length(CAST(source_code AS BLOB)) <= 32768",
            name="ck_custom_evaluations_source_bytes",
        ),
        CheckConstraint(
            "length(function_name) BETWEEN 1 AND 100",
            name="ck_custom_evaluations_function_name",
        ),
        CheckConstraint(
            "failure_message IS NULL OR length(failure_message) <= 200",
            name="ck_custom_evaluations_failure_message",
        ),
        CheckConstraint(
            "comparison_mode IN ('exact', 'tolerance')",
            name="ck_custom_evaluations_comparison_mode",
        ),
        CheckConstraint(
            "(comparison_mode = 'exact' AND tolerance IS NULL) OR "
            "(comparison_mode = 'tolerance' AND tolerance IS NOT NULL "
            "AND tolerance >= 0 AND tolerance <= 1.7976931348623157e308)",
            name="ck_custom_evaluations_comparison_tolerance",
        ),
        CheckConstraint(
            "json_valid(test_cases_snapshot) "
            "AND json_type(test_cases_snapshot) = 'array' "
            "AND json_array_length(test_cases_snapshot) = planned_test_count "
            "AND length(CAST(test_cases_snapshot AS BLOB)) <= 262144",
            name="ck_custom_evaluations_test_snapshot",
        ),
        CheckConstraint(
            "status IN ('completed', 'invalid_submission', 'timed_out', "
            "'output_limit', 'infrastructure_error', 'internal_error', "
            "'running', 'interrupted')",
            name="ck_custom_evaluations_status",
        ),
        CheckConstraint(
            "planned_test_count BETWEEN 1 AND 50",
            name="ck_custom_evaluations_planned_count",
        ),
        CheckConstraint(
            "total_tests >= 0", name="ck_custom_evaluations_total_tests"
        ),
        CheckConstraint(
            "passed_tests >= 0", name="ck_custom_evaluations_passed_tests"
        ),
        CheckConstraint(
            "failed_tests >= 0", name="ck_custom_evaluations_failed_tests"
        ),
        CheckConstraint(
            "error_tests >= 0", name="ck_custom_evaluations_error_tests"
        ),
        CheckConstraint(
            "passed_tests + failed_tests + error_tests = total_tests "
            "AND total_tests <= planned_test_count",
            name="ck_custom_evaluations_recorded_counts",
        ),
        CheckConstraint(
            "(total_tests = 0 AND success_rate IS NULL) OR "
            "(total_tests > 0 AND success_rate IS NOT NULL "
            "AND success_rate >= 0 AND success_rate <= 100)",
            name="ck_custom_evaluations_success_rate",
        ),
        CheckConstraint("duration_ms >= 0", name="ck_custom_evaluations_duration"),
        CheckConstraint(
            "(status = 'running' AND execution_owner IS NOT NULL "
            "AND lease_expires_at IS NOT NULL AND completed_at IS NULL "
            "AND total_tests = 0 AND success_rate IS NULL) OR "
            "(status != 'running' AND execution_owner IS NULL "
            "AND lease_expires_at IS NULL AND completed_at IS NOT NULL)",
            name="ck_custom_evaluations_lease_state",
        ),
        CheckConstraint(
            "status NOT IN ('completed', 'invalid_submission') "
            "OR total_tests = planned_test_count",
            name="ck_custom_evaluations_complete_outcomes",
        ),
        CheckConstraint(
            "status NOT IN ('timed_out', 'output_limit', 'infrastructure_error', "
            "'internal_error', 'interrupted') OR total_tests = 0",
            name="ck_custom_evaluations_run_level_failure_outcomes",
        ),
        Index(
            "ix_custom_evaluations_created_at_id",
            "created_at",
            "id",
        ),
        Index(
            "ix_custom_evaluations_status_lease_expires_at",
            "status",
            "lease_expires_at",
        ),
        Index(
            "uq_custom_evaluations_single_running",
            "status",
            unique=True,
            sqlite_where=text("status = 'running'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    function_name: Mapped[str] = mapped_column(String(100), nullable=False)
    function_signature: Mapped[str] = mapped_column(Text, nullable=False)
    comparison_mode: Mapped[str] = mapped_column(String(16), nullable=False)
    tolerance: Mapped[float | None] = mapped_column(Float, nullable=True)
    test_cases_snapshot: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False
    )
    planned_test_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    total_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_tests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    success_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failure_message: Mapped[str | None] = mapped_column(String(200), nullable=True)
    execution_owner: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    test_results: Mapped[list["CustomTestResult"]] = relationship(
        back_populates="custom_evaluation",
        cascade="all, delete-orphan",
        order_by="CustomTestResult.case_index",
    )


class CustomTestResult(Base):
    """One custom case outcome with immutable input and expected snapshots."""

    __test__ = False
    __tablename__ = "custom_test_results"
    __table_args__ = (
        UniqueConstraint(
            "custom_evaluation_id",
            "case_index",
            name="uq_custom_test_result_case_index",
        ),
        CheckConstraint("case_index > 0", name="ck_custom_test_results_case_index"),
        CheckConstraint(
            "length(case_name) BETWEEN 1 AND 100",
            name="ck_custom_test_results_case_name_length",
        ),
        CheckConstraint(
            "status IN ('passed', 'failed', 'syntax_error', 'missing_function', "
            "'runtime_error', 'timeout', 'output_limit')",
            name="ck_custom_test_results_status",
        ),
        CheckConstraint("duration_ms >= 0", name="ck_custom_test_results_duration"),
        CheckConstraint(
            "error_message IS NULL OR length(error_message) <= 200",
            name="ck_custom_test_results_error_message",
        ),
        CheckConstraint(
            "json_valid(args_snapshot) AND json_type(args_snapshot) = 'array' "
            "AND json_valid(kwargs_snapshot) AND json_type(kwargs_snapshot) = 'object' "
            "AND length(CAST(args_snapshot AS BLOB)) "
            "+ length(CAST(kwargs_snapshot AS BLOB)) <= 16384",
            name="ck_custom_test_results_argument_json",
        ),
        CheckConstraint(
            "json_valid(expected_output) "
            "AND length(CAST(expected_output AS BLOB)) <= 8192",
            name="ck_custom_test_results_expected_json",
        ),
        CheckConstraint(
            "actual_output IS NULL OR (json_valid(actual_output) "
            "AND length(CAST(actual_output AS BLOB)) <= 8192)",
            name="ck_custom_test_results_actual_json",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    custom_evaluation_id: Mapped[int] = mapped_column(
        ForeignKey("custom_evaluations.id", ondelete="CASCADE"), nullable=False
    )
    case_index: Mapped[int] = mapped_column(Integer, nullable=False)
    case_name: Mapped[str] = mapped_column(String(100), nullable=False)
    args_snapshot: Mapped[list[Any]] = mapped_column(JSON, nullable=False)
    kwargs_snapshot: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    expected_output: Mapped[Any] = mapped_column(JSON, nullable=False)
    actual_output: Mapped[Any] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(200), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)

    custom_evaluation: Mapped[CustomEvaluation] = relationship(
        back_populates="test_results"
    )


class TestResult(Base):
    """One test outcome, including snapshots for later history inspection."""

    __test__ = False
    __tablename__ = "test_results"
    __table_args__ = (
        UniqueConstraint(
            "evaluation_run_id", "case_number", name="uq_test_result_case"
        ),
        CheckConstraint(
            "status IN ('passed', 'failed', 'syntax_error', 'missing_function', "
            "'runtime_error', 'timeout', 'output_limit')",
            name="ck_test_results_status",
        ),
        CheckConstraint("case_number > 0", name="ck_test_results_case_number"),
        CheckConstraint("duration_ms >= 0", name="ck_test_results_duration"),
        Index("ix_test_results_evaluation_run_id", "evaluation_run_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    evaluation_run_id: Mapped[int] = mapped_column(
        ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False
    )
    test_case_id: Mapped[int | None] = mapped_column(
        ForeignKey("test_cases.id", ondelete="SET NULL"), nullable=True
    )
    case_number: Mapped[int] = mapped_column(Integer, nullable=False)
    input_data: Mapped[list[Any]] = mapped_column(JSON, nullable=False)
    expected_output: Mapped[Any] = mapped_column(JSON, nullable=True)
    actual_output: Mapped[Any] = mapped_column(JSON, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    error_message: Mapped[str | None] = mapped_column(String(200), nullable=True)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)

    evaluation_run: Mapped[EvaluationRun] = relationship(back_populates="test_results")
