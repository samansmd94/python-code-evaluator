"""Represent absent case outcomes without inventing a success rate."""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_evaluation_reporting_accuracy"
down_revision: Union[str, None] = "0003_internal_evaluation_error"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    connection = op.get_bind()

    # Before this revision, a whole-run timeout was represented by one
    # synthesized timeout row per official case. Those rows do not prove any
    # individual case ran, so remove only rows tied to the explicit run status.
    connection.execute(
        sa.text(
            "DELETE FROM test_results WHERE evaluation_run_id IN "
            "(SELECT id FROM evaluation_runs WHERE status = 'timed_out')"
        )
    )
    # SQLite batch mode rebuilds the parent evaluation_runs table. Preserve
    # the remaining child rows explicitly because FK cascade behavior varies
    # with the active SQLite connection settings during the table swap.
    connection.execute(
        sa.text(
            "CREATE TEMPORARY TABLE _pce_test_results_backup AS "
            "SELECT * FROM test_results"
        )
    )
    with op.batch_alter_table("evaluation_runs") as batch_op:
        batch_op.drop_constraint("ck_evaluation_runs_status", type_="check")
        batch_op.create_check_constraint(
            "ck_evaluation_runs_status",
            "status IN ('completed', 'invalid_submission', 'timed_out', "
            "'output_limit', 'infrastructure_error', 'internal_error')",
        )
        batch_op.alter_column(
            "success_rate",
            existing_type=sa.Float(),
            nullable=True,
        )

    connection.execute(sa.text("DELETE FROM test_results"))
    connection.execute(
        sa.text(
            "INSERT INTO test_results SELECT * FROM _pce_test_results_backup"
        )
    )
    connection.execute(sa.text("DROP TABLE _pce_test_results_backup"))

    connection.execute(
        sa.text(
            "UPDATE evaluation_runs SET total_tests = 0, passed_tests = 0, "
            "failed_tests = 0, error_tests = 0, success_rate = NULL "
            "WHERE status = 'timed_out'"
        )
    )
    # Infrastructure/internal failures already have zero totals and no rows.
    # Keep legitimate 0% evaluations with recorded cases unchanged.
    connection.execute(
        sa.text(
            "UPDATE evaluation_runs SET success_rate = NULL "
            "WHERE total_tests = 0 AND passed_tests = 0 "
            "AND failed_tests = 0 AND error_tests = 0"
        )
    )


def downgrade() -> None:
    connection = op.get_bind()
    # The prior schema required a numeric rate. Zero is the least misleading
    # compatible value during downgrade; corrected timeout rows stay removed.
    connection.execute(
        sa.text("UPDATE evaluation_runs SET success_rate = 0 WHERE success_rate IS NULL")
    )
    connection.execute(
        sa.text(
            "UPDATE evaluation_runs SET status = 'internal_error' "
            "WHERE status = 'output_limit'"
        )
    )

    with op.batch_alter_table("evaluation_runs") as batch_op:
        batch_op.drop_constraint("ck_evaluation_runs_status", type_="check")
        batch_op.create_check_constraint(
            "ck_evaluation_runs_status",
            "status IN ('completed', 'invalid_submission', 'timed_out', "
            "'infrastructure_error', 'internal_error')",
        )
        batch_op.alter_column(
            "success_rate",
            existing_type=sa.Float(),
            nullable=False,
        )
