"""Recover overdue evaluations and legacy submissions without run records."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import DateTime, Float, Integer, String, literal, select, update
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from ..models import EvaluationRun, Submission

EXECUTION_LEASE_SECONDS = 120
LEGACY_ORPHAN_RECOVERY_AGE_SECONDS = 180
INTERRUPTION_MESSAGE = "Execution ended before an evaluation report was saved."


class EvaluationRecoveryService:
    """Perform short, idempotent recovery updates using SQLite transactions."""

    def recover(self, session: Session, *, now: datetime | None = None) -> int:
        """Mark expired runs and aged legacy orphans interrupted; never rerun code."""
        current_time = now or datetime.now(timezone.utc)
        legacy_cutoff = current_time - timedelta(
            seconds=LEGACY_ORPHAN_RECOVERY_AGE_SECONDS
        )

        expired = session.execute(
            update(EvaluationRun)
            .where(
                EvaluationRun.status == "running",
                EvaluationRun.lease_expires_at <= current_time,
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
            )
            .execution_options(synchronize_session=False)
        )
        recovered_count = max(0, expired.rowcount or 0)

        # Aged legacy submissions predate the durable running row. created_at
        # is copied so these recoveries do not appear as new dashboard activity.
        legacy_rows = (
            select(
                Submission.id,
                literal("interrupted", type_=String(32)),
                literal(0, type_=Integer()),
                literal(0, type_=Integer()),
                literal(0, type_=Integer()),
                literal(0, type_=Integer()),
                literal(None, type_=Float()),
                literal(0, type_=Integer()),
                literal(INTERRUPTION_MESSAGE, type_=String(200)),
                Submission.created_at,
                literal(None, type_=String(36)),
                literal(None, type_=DateTime(timezone=True)),
            )
            .outerjoin(
                EvaluationRun,
                EvaluationRun.submission_id == Submission.id,
            )
            .where(
                EvaluationRun.id.is_(None),
                Submission.created_at < legacy_cutoff,
            )
        )
        inserted = session.execute(
            sqlite_insert(EvaluationRun)
            .from_select(
                [
                    "submission_id",
                    "status",
                    "total_tests",
                    "passed_tests",
                    "failed_tests",
                    "error_tests",
                    "success_rate",
                    "duration_ms",
                    "failure_message",
                    "created_at",
                    "execution_owner",
                    "lease_expires_at",
                ],
                legacy_rows,
            )
            .on_conflict_do_nothing(index_elements=["submission_id"])
        )
        recovered_count += max(0, inserted.rowcount or 0)
        session.commit()
        return recovered_count
