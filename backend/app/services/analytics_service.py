"""Efficient database aggregations for the dashboard analytics API."""

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from ..models import EvaluationRun, Exercise, Submission, TestSuite
from ..schemas import (
    DashboardActivityDayRead,
    DashboardAnalyticsRead,
    DashboardExerciseRead,
    DashboardOverviewRead,
    DashboardRangeRead,
    DashboardRecentEvaluationRead,
)

RECENT_EVALUATION_LIMIT = 8
SYSTEM_ERROR_STATUSES = (
    "timed_out",
    "output_limit",
    "infrastructure_error",
    "internal_error",
    "interrupted",
)


class DashboardAnalyticsService:
    """Calculate dashboard totals without loading evaluation history rows."""

    def get_dashboard(self, session: Session, date_range: str) -> DashboardAnalyticsRead:
        """Return all-time overview, ranged trends and breakdown, and recent runs."""
        days = 7 if date_range == "7d" else 30
        today = datetime.now(timezone.utc).date()
        start_date = today - timedelta(days=days - 1)
        end_exclusive_date = today + timedelta(days=1)
        start_at = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
        end_at = datetime.combine(end_exclusive_date, time.min, tzinfo=timezone.utc)

        known_outcomes = _known_outcome_count()
        known_passed = _known_count(EvaluationRun.passed_tests)
        known_failed = _known_count(EvaluationRun.failed_tests)
        known_errors = _known_count(EvaluationRun.error_tests)
        overview_row = session.execute(
            select(
                func.count(EvaluationRun.id).label("total_evaluations"),
                func.coalesce(func.sum(
                    case((EvaluationRun.status == "completed", 1), else_=0)
                ), 0).label("completed_evaluations"),
                func.coalesce(func.sum(
                    case((EvaluationRun.failed_tests > 0, 1), else_=0)
                ), 0).label("evaluations_with_failed_tests"),
                func.coalesce(func.sum(
                    case(
                        (
                            or_(
                                EvaluationRun.error_tests > 0,
                                EvaluationRun.status.in_(SYSTEM_ERROR_STATUSES),
                            ),
                            1,
                        ),
                        else_=0,
                    )
                ), 0).label("evaluations_with_errors"),
                func.coalesce(func.sum(known_outcomes), 0).label(
                    "cases_with_recorded_outcomes"
                ),
                func.coalesce(func.sum(known_passed), 0).label("passed_tests"),
                func.coalesce(func.sum(known_failed), 0).label("failed_tests"),
                func.coalesce(func.sum(known_errors), 0).label("error_tests"),
            )
        ).mappings().one()
        overview = DashboardOverviewRead(
            **dict(overview_row),
            overall_test_pass_rate=_pass_rate(
                overview_row["passed_tests"],
                overview_row["cases_with_recorded_outcomes"],
            ),
        )

        activity_rows = session.execute(
            select(
                func.strftime("%Y-%m-%d", EvaluationRun.created_at).label("day"),
                func.count(EvaluationRun.id).label("evaluations"),
                func.coalesce(func.sum(known_passed), 0).label("passed_tests"),
                func.coalesce(func.sum(known_failed), 0).label("failed_tests"),
                func.coalesce(func.sum(known_errors), 0).label("error_tests"),
            )
            .where(EvaluationRun.created_at >= start_at)
            .where(EvaluationRun.created_at < end_at)
            .group_by("day")
            .order_by("day")
        ).mappings()
        activity_by_day = {date.fromisoformat(row["day"]): row for row in activity_rows}
        activity = [
            DashboardActivityDayRead(
                date=day,
                evaluations=activity_by_day[day]["evaluations"]
                if day in activity_by_day else 0,
                passed_tests=activity_by_day[day]["passed_tests"]
                if day in activity_by_day else 0,
                failed_tests=activity_by_day[day]["failed_tests"]
                if day in activity_by_day else 0,
                error_tests=activity_by_day[day]["error_tests"]
                if day in activity_by_day else 0,
            )
            for day in (start_date + timedelta(days=offset) for offset in range(days))
        ]

        exercise_rows = session.execute(
            select(
                Exercise.slug.label("exercise_slug"),
                Exercise.title.label("exercise_title"),
                func.count(EvaluationRun.id).label("evaluations"),
                func.coalesce(func.sum(known_outcomes), 0).label(
                    "cases_with_recorded_outcomes"
                ),
                func.coalesce(func.sum(known_passed), 0).label("passed_tests"),
                func.coalesce(func.sum(known_failed), 0).label("failed_tests"),
                func.coalesce(func.sum(known_errors), 0).label("error_tests"),
            )
            .join(EvaluationRun.submission)
            .join(Submission.exercise)
            .where(EvaluationRun.created_at >= start_at)
            .where(EvaluationRun.created_at < end_at)
            .group_by(Exercise.id, Exercise.slug, Exercise.title)
            .order_by(func.count(EvaluationRun.id).desc(), Exercise.title.asc())
        ).mappings()
        exercise_breakdown = [
            DashboardExerciseRead(
                **dict(row),
                pass_rate=_pass_rate(
                    row["passed_tests"], row["cases_with_recorded_outcomes"]
                ),
            )
            for row in exercise_rows
        ]

        recent_rows = session.execute(
            select(
                EvaluationRun.id,
                Exercise.slug.label("exercise_slug"),
                Exercise.title.label("exercise_title"),
                TestSuite.slug.label("test_suite_slug"),
                TestSuite.name.label("test_suite_name"),
                EvaluationRun.created_at,
                EvaluationRun.status,
                known_outcomes.label("cases_with_recorded_outcomes"),
                known_passed.label("passed_tests"),
                known_failed.label("failed_tests"),
                known_errors.label("error_tests"),
                EvaluationRun.duration_ms,
            )
            .join(EvaluationRun.submission)
            .join(Submission.exercise)
            .join(Submission.test_suite)
            .order_by(EvaluationRun.created_at.desc(), EvaluationRun.id.desc())
            .limit(RECENT_EVALUATION_LIMIT)
        ).mappings()
        recent_evaluations = []
        for row in recent_rows:
            item = dict(row)
            item["success_rate"] = _pass_rate(
                item["passed_tests"], item["cases_with_recorded_outcomes"]
            )
            recent_evaluations.append(DashboardRecentEvaluationRead(**item))

        return DashboardAnalyticsRead(
            range=DashboardRangeRead(
                days=days,
                start_date=start_date,
                end_date=today,
            ),
            overview=overview,
            activity=activity,
            exercise_breakdown=exercise_breakdown,
            recent_evaluations=recent_evaluations,
        )


def _known_outcome_count():
    """Count case outcomes only for runs that can contain recorded outcomes."""
    return case(
        (
            EvaluationRun.status.in_(
                ("timed_out", "running", "interrupted", "infrastructure_error", "internal_error", "output_limit")
            ),
            0,
        ),
        else_=(
            EvaluationRun.passed_tests
            + EvaluationRun.failed_tests
            + EvaluationRun.error_tests
        ),
    )


def _known_count(column):
    """Use a test count only when individual case outcomes are known."""
    return case(
        (
            EvaluationRun.status.in_(
                ("timed_out", "running", "interrupted", "infrastructure_error", "internal_error", "output_limit")
            ),
            0,
        ),
        else_=column,
    )


def _pass_rate(passed: int, denominator: int) -> float | None:
    """Return a percentage only when at least one known case outcome exists."""
    return (passed / denominator * 100.0) if denominator else None
