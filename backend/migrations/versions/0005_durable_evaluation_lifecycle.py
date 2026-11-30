"""Persist running evaluations and lease metadata for safe recovery."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_durable_evaluation_lifecycle"
down_revision: Union[str, None] = "0004_evaluation_reporting_accuracy"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    connection = op.get_bind()
    # SQLite batch mode rebuilds evaluation_runs. Preserve child case rows
    # around that table swap so historical evaluation details remain intact.
    connection.execute(
        sa.text(
            "CREATE TEMPORARY TABLE _pce_lifecycle_results_backup AS "
            "SELECT * FROM test_results"
        )
    )

    with op.batch_alter_table("evaluation_runs") as batch_op:
        batch_op.drop_constraint("ck_evaluation_runs_status", type_="check")
        batch_op.create_check_constraint(
            "ck_evaluation_runs_status",
            "status IN ('completed', 'invalid_submission', 'timed_out', "
            "'output_limit', 'infrastructure_error', 'internal_error', "
            "'running', 'interrupted')",
        )
        batch_op.add_column(sa.Column("execution_owner", sa.String(length=36), nullable=True))
        batch_op.add_column(
            sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_check_constraint(
            "ck_evaluation_runs_lease_state",
            "(status = 'running' AND execution_owner IS NOT NULL "
            "AND lease_expires_at IS NOT NULL) OR "
            "(status != 'running' AND execution_owner IS NULL "
            "AND lease_expires_at IS NULL)",
        )
        batch_op.create_check_constraint(
            "ck_evaluation_runs_no_outcomes_for_lifecycle_states",
            "status NOT IN ('running', 'interrupted') OR "
            "(total_tests = 0 AND passed_tests = 0 AND failed_tests = 0 "
            "AND error_tests = 0 AND success_rate IS NULL)",
        )

    connection.execute(sa.text("DELETE FROM test_results"))
    connection.execute(
        sa.text(
            "INSERT INTO test_results SELECT * FROM _pce_lifecycle_results_backup"
        )
    )
    connection.execute(sa.text("DROP TABLE _pce_lifecycle_results_backup"))

    op.create_index(
        "ix_evaluation_runs_status_lease_expires_at",
        "evaluation_runs",
        ["status", "lease_expires_at"],
    )
    op.create_index("ix_submissions_created_at", "submissions", ["created_at"])


def downgrade() -> None:
    connection = op.get_bind()
    # The earlier schema cannot distinguish active/interrupted states. Collapse
    # them to a safe terminal status while retaining source and all case rows.
    connection.execute(
        sa.text(
            "UPDATE evaluation_runs SET status = 'internal_error', "
            "execution_owner = NULL, lease_expires_at = NULL "
            "WHERE status IN ('running', 'interrupted')"
        )
    )
    connection.execute(
        sa.text(
            "CREATE TEMPORARY TABLE _pce_lifecycle_results_backup AS "
            "SELECT * FROM test_results"
        )
    )

    op.drop_index(
        "ix_evaluation_runs_status_lease_expires_at",
        table_name="evaluation_runs",
    )
    op.drop_index("ix_submissions_created_at", table_name="submissions")
    with op.batch_alter_table("evaluation_runs") as batch_op:
        batch_op.drop_constraint(
            "ck_evaluation_runs_no_outcomes_for_lifecycle_states", type_="check"
        )
        batch_op.drop_constraint("ck_evaluation_runs_lease_state", type_="check")
        batch_op.drop_constraint("ck_evaluation_runs_status", type_="check")
        batch_op.create_check_constraint(
            "ck_evaluation_runs_status",
            "status IN ('completed', 'invalid_submission', 'timed_out', "
            "'output_limit', 'infrastructure_error', 'internal_error')",
        )
        batch_op.drop_column("lease_expires_at")
        batch_op.drop_column("execution_owner")

    connection.execute(sa.text("DELETE FROM test_results"))
    connection.execute(
        sa.text(
            "INSERT INTO test_results SELECT * FROM _pce_lifecycle_results_backup"
        )
    )
    connection.execute(sa.text("DROP TABLE _pce_lifecycle_results_backup"))
