"""Additive persistence for custom evaluation snapshots and results."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_custom_evaluations"
down_revision: Union[str, None] = "0005_durable_evaluation_lifecycle"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "custom_evaluations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("name", sa.String(length=150), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=True),
        sa.Column("source_code", sa.Text(), nullable=False),
        sa.Column("function_name", sa.String(length=100), nullable=False),
        sa.Column("function_signature", sa.Text(), nullable=False),
        sa.Column("comparison_mode", sa.String(length=16), nullable=False),
        sa.Column("tolerance", sa.Float(), nullable=True),
        sa.Column("test_cases_snapshot", sa.JSON(), nullable=False),
        sa.Column("planned_test_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("total_tests", sa.Integer(), nullable=False),
        sa.Column("passed_tests", sa.Integer(), nullable=False),
        sa.Column("failed_tests", sa.Integer(), nullable=False),
        sa.Column("error_tests", sa.Integer(), nullable=False),
        sa.Column("success_rate", sa.Float(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("failure_message", sa.String(length=200), nullable=True),
        sa.Column("execution_owner", sa.String(length=36), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
        ),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "length(name) BETWEEN 1 AND 150",
            name="ck_custom_evaluations_name_length",
        ),
        sa.CheckConstraint(
            "original_filename IS NULL OR length(original_filename) <= 255",
            name="ck_custom_evaluations_filename_length",
        ),
        sa.CheckConstraint(
            "length(CAST(source_code AS BLOB)) <= 32768",
            name="ck_custom_evaluations_source_bytes",
        ),
        sa.CheckConstraint(
            "length(function_name) BETWEEN 1 AND 100",
            name="ck_custom_evaluations_function_name",
        ),
        sa.CheckConstraint(
            "failure_message IS NULL OR length(failure_message) <= 200",
            name="ck_custom_evaluations_failure_message",
        ),
        sa.CheckConstraint(
            "comparison_mode IN ('exact', 'tolerance')",
            name="ck_custom_evaluations_comparison_mode",
        ),
        sa.CheckConstraint(
            "(comparison_mode = 'exact' AND tolerance IS NULL) OR "
            "(comparison_mode = 'tolerance' AND tolerance IS NOT NULL "
            "AND tolerance >= 0 AND tolerance <= 1.7976931348623157e308)",
            name="ck_custom_evaluations_comparison_tolerance",
        ),
        sa.CheckConstraint(
            "json_valid(test_cases_snapshot) "
            "AND json_type(test_cases_snapshot) = 'array' "
            "AND json_array_length(test_cases_snapshot) = planned_test_count "
            "AND length(CAST(test_cases_snapshot AS BLOB)) <= 262144",
            name="ck_custom_evaluations_test_snapshot",
        ),
        sa.CheckConstraint(
            "status IN ('completed', 'invalid_submission', 'timed_out', "
            "'output_limit', 'infrastructure_error', 'internal_error', "
            "'running', 'interrupted')",
            name="ck_custom_evaluations_status",
        ),
        sa.CheckConstraint(
            "planned_test_count BETWEEN 1 AND 50",
            name="ck_custom_evaluations_planned_count",
        ),
        sa.CheckConstraint(
            "total_tests >= 0", name="ck_custom_evaluations_total_tests"
        ),
        sa.CheckConstraint(
            "passed_tests >= 0", name="ck_custom_evaluations_passed_tests"
        ),
        sa.CheckConstraint(
            "failed_tests >= 0", name="ck_custom_evaluations_failed_tests"
        ),
        sa.CheckConstraint(
            "error_tests >= 0", name="ck_custom_evaluations_error_tests"
        ),
        sa.CheckConstraint(
            "passed_tests + failed_tests + error_tests = total_tests "
            "AND total_tests <= planned_test_count",
            name="ck_custom_evaluations_recorded_counts",
        ),
        sa.CheckConstraint(
            "(total_tests = 0 AND success_rate IS NULL) OR "
            "(total_tests > 0 AND success_rate IS NOT NULL "
            "AND success_rate >= 0 AND success_rate <= 100)",
            name="ck_custom_evaluations_success_rate",
        ),
        sa.CheckConstraint("duration_ms >= 0", name="ck_custom_evaluations_duration"),
        sa.CheckConstraint(
            "(status = 'running' AND execution_owner IS NOT NULL "
            "AND lease_expires_at IS NOT NULL AND completed_at IS NULL "
            "AND total_tests = 0 AND success_rate IS NULL) OR "
            "(status != 'running' AND execution_owner IS NULL "
            "AND lease_expires_at IS NULL AND completed_at IS NOT NULL)",
            name="ck_custom_evaluations_lease_state",
        ),
        sa.CheckConstraint(
            "status NOT IN ('completed', 'invalid_submission') "
            "OR total_tests = planned_test_count",
            name="ck_custom_evaluations_complete_outcomes",
        ),
        sa.CheckConstraint(
            "status NOT IN ('timed_out', 'output_limit', 'infrastructure_error', "
            "'internal_error', 'interrupted') OR total_tests = 0",
            name="ck_custom_evaluations_run_level_failure_outcomes",
        ),
    )
    op.create_index(
        "ix_custom_evaluations_created_at_id",
        "custom_evaluations",
        ["created_at", "id"],
    )
    op.create_index(
        "ix_custom_evaluations_status_lease_expires_at",
        "custom_evaluations",
        ["status", "lease_expires_at"],
    )
    # SQLite's partial unique index makes the single active custom-run slot
    # atomic across independent sessions and application processes.
    op.create_index(
        "uq_custom_evaluations_single_running",
        "custom_evaluations",
        ["status"],
        unique=True,
        sqlite_where=sa.text("status = 'running'"),
    )

    op.create_table(
        "custom_test_results",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("custom_evaluation_id", sa.Integer(), nullable=False),
        sa.Column("case_index", sa.Integer(), nullable=False),
        sa.Column("case_name", sa.String(length=100), nullable=False),
        sa.Column("args_snapshot", sa.JSON(), nullable=False),
        sa.Column("kwargs_snapshot", sa.JSON(), nullable=False),
        sa.Column("expected_output", sa.JSON(), nullable=False),
        sa.Column("actual_output", sa.JSON(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error_message", sa.String(length=200), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(
            ["custom_evaluation_id"],
            ["custom_evaluations.id"],
            ondelete="CASCADE",
        ),
        sa.UniqueConstraint(
            "custom_evaluation_id",
            "case_index",
            name="uq_custom_test_result_case_index",
        ),
        sa.CheckConstraint("case_index > 0", name="ck_custom_test_results_case_index"),
        sa.CheckConstraint(
            "length(case_name) BETWEEN 1 AND 100",
            name="ck_custom_test_results_case_name_length",
        ),
        sa.CheckConstraint(
            "status IN ('passed', 'failed', 'syntax_error', 'missing_function', "
            "'runtime_error', 'timeout', 'output_limit')",
            name="ck_custom_test_results_status",
        ),
        sa.CheckConstraint("duration_ms >= 0", name="ck_custom_test_results_duration"),
        sa.CheckConstraint(
            "error_message IS NULL OR length(error_message) <= 200",
            name="ck_custom_test_results_error_message",
        ),
        sa.CheckConstraint(
            "json_valid(args_snapshot) AND json_type(args_snapshot) = 'array' "
            "AND json_valid(kwargs_snapshot) AND json_type(kwargs_snapshot) = 'object' "
            "AND length(CAST(args_snapshot AS BLOB)) "
            "+ length(CAST(kwargs_snapshot AS BLOB)) <= 16384",
            name="ck_custom_test_results_argument_json",
        ),
        sa.CheckConstraint(
            "json_valid(expected_output) "
            "AND length(CAST(expected_output AS BLOB)) <= 8192",
            name="ck_custom_test_results_expected_json",
        ),
        sa.CheckConstraint(
            "actual_output IS NULL OR (json_valid(actual_output) "
            "AND length(CAST(actual_output AS BLOB)) <= 8192)",
            name="ck_custom_test_results_actual_json",
        ),
    )


def downgrade() -> None:
    # Downgrade intentionally removes custom history; official tables and data
    # are not touched by this revision.
    op.drop_table("custom_test_results")
    op.drop_index(
        "uq_custom_evaluations_single_running",
        table_name="custom_evaluations",
    )
    op.drop_index(
        "ix_custom_evaluations_status_lease_expires_at",
        table_name="custom_evaluations",
    )
    op.drop_index(
        "ix_custom_evaluations_created_at_id",
        table_name="custom_evaluations",
    )
    op.drop_table("custom_evaluations")
