"""Read-only queries over official and custom evaluation summaries."""

from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import DateTime, String, case, cast, func, literal, null, select, union_all
from sqlalchemy.orm import Session

from ..models import CustomEvaluation, EvaluationRun, Exercise, Submission, TestSuite
from ..unified_schemas import (
    HistorySort, KindFilter, KindPerformanceRead, UnifiedActivityRead,
    UnifiedDashboardRead, UnifiedEvaluationRead, UnifiedHistoryRead, UnifiedMetricsRead,
)
from ..schemas import DashboardRangeRead, RunStatus

RECENT_LIMIT = 8
RECORDED_STATUSES = ("completed", "invalid_submission")
RUN_FAILURES = ("timed_out", "output_limit", "infrastructure_error", "internal_error", "interrupted")


def _recorded(column, status):
    return case((status.in_(RECORDED_STATUSES), column), else_=0)


def _summaries(include_custom: bool = True):
    """Project only public summary fields. IDs are scoped by kind."""
    official = (
        select(
            literal("official").label("kind"), EvaluationRun.id.label("id"),
            Exercise.title.label("name"), Exercise.function_name.label("function_name"),
            Exercise.slug.label("exercise_slug"), TestSuite.name.label("test_suite_name"),
            EvaluationRun.status.label("status"), EvaluationRun.created_at.label("created_at"),
            cast(null(), DateTime(timezone=True)).label("completed_at"),
            EvaluationRun.duration_ms.label("duration_ms"),
            *[_recorded(getattr(EvaluationRun, field), EvaluationRun.status).label(field)
              for field in ("passed_tests", "failed_tests", "error_tests")],
        )
        .join(Submission, EvaluationRun.submission_id == Submission.id)
        .join(Exercise, Submission.exercise_id == Exercise.id)
        .join(TestSuite, Submission.test_suite_id == TestSuite.id)
    )
    custom = select(
        literal("custom").label("kind"), CustomEvaluation.id.label("id"),
        CustomEvaluation.name.label("name"), CustomEvaluation.function_name.label("function_name"),
        cast(null(), String).label("exercise_slug"), cast(null(), String).label("test_suite_name"),
        CustomEvaluation.status.label("status"), CustomEvaluation.created_at.label("created_at"),
        CustomEvaluation.completed_at.label("completed_at"), CustomEvaluation.duration_ms.label("duration_ms"),
        *[_recorded(getattr(CustomEvaluation, field), CustomEvaluation.status).label(field)
          for field in ("passed_tests", "failed_tests", "error_tests")],
    )
    query = union_all(official, custom) if include_custom else official
    return query.subquery("evaluation_summaries")


def _date_filters(rows, start_date: date | None, end_date: date | None):
    conditions = []
    if start_date is not None:
        conditions.append(rows.c.created_at >= datetime.combine(start_date, time.min, timezone.utc)
                          .replace(tzinfo=None))
    if end_date is not None:
        if end_date == date.max:
            conditions.append(func.date(rows.c.created_at) <= end_date.isoformat())
        else:
            end = datetime.combine(end_date + timedelta(days=1), time.min)
            conditions.append(rows.c.created_at < end)
    return conditions


def _read(row) -> UnifiedEvaluationRead:
    values = dict(row)
    total = sum(values[field] for field in ("passed_tests", "failed_tests", "error_tests"))
    values["total_tests"] = total
    values["success_rate"] = values["passed_tests"] / total * 100 if total else None
    return UnifiedEvaluationRead(**values)


def get_unified_history(
    session: Session, *, kind: KindFilter = "all", search: str | None = None,
    statuses: list[RunStatus] | None = None, start_date: date | None = None,
    end_date: date | None = None, sort: HistorySort = "newest", limit: int = 20, offset: int = 0,
    include_custom: bool = True,
) -> UnifiedHistoryRead:
    rows = _summaries(include_custom)
    filters = _date_filters(rows, start_date, end_date)
    if kind != "all":
        filters.append(rows.c.kind == kind)
    if search and search.strip():
        filters.append(func.lower(rows.c.name).contains(search.strip().lower(), autoescape=True))
    if statuses:
        filters.append(rows.c.status.in_(statuses))
    total = session.scalar(select(func.count()).select_from(rows).where(*filters)) or 0
    order = rows.c.created_at.desc() if sort == "newest" else rows.c.created_at.asc()
    id_order = rows.c.id.desc() if sort == "newest" else rows.c.id.asc()
    results = session.execute(
        select(rows).where(*filters).order_by(order, rows.c.kind.asc(), id_order).limit(limit).offset(offset)
    ).mappings()
    return UnifiedHistoryRead(items=[_read(row) for row in results], total=total, limit=limit, offset=offset)


def _metrics(groups) -> UnifiedMetricsRead:
    data = dict.fromkeys((
        "total_evaluations", "official_evaluations", "custom_evaluations", "completed_evaluations",
        "running_evaluations", "evaluations_with_failed_tests", "evaluations_with_errors",
        "interrupted_evaluations", "terminal_failure_evaluations", "passed_tests", "failed_tests", "error_tests",
    ), 0)
    for row in groups:
        count = row["runs"]
        status = row["status"]
        data["total_evaluations"] += count
        data[f'{row["kind"]}_evaluations'] += count
        if status == "completed":
            data["completed_evaluations"] += count
        if status == "running":
            data["running_evaluations"] += count
        if status == "interrupted":
            data["interrupted_evaluations"] += count
        if status in RUN_FAILURES or status == "invalid_submission":
            data["terminal_failure_evaluations"] += count
        data["evaluations_with_failed_tests"] += row["failed_runs"]
        data["evaluations_with_errors"] += count if status in RUN_FAILURES else row["error_runs"]
        for field in ("passed_tests", "failed_tests", "error_tests"):
            data[field] += row[field]
    total = sum(data[field] for field in ("passed_tests", "failed_tests", "error_tests"))
    return UnifiedMetricsRead(**data, cases_with_recorded_outcomes=total,
                              overall_test_pass_rate=data["passed_tests"] / total * 100 if total else None)


def get_unified_dashboard(session: Session, date_range: str, kind: KindFilter,
                          *, today: date | None = None, include_custom: bool = True) -> UnifiedDashboardRead:
    """All metrics use the selected UTC calendar window. Breakdown includes both kinds."""
    days = 7 if date_range == "7d" else 30
    today = today or datetime.now(timezone.utc).date()
    start = today - timedelta(days=days - 1)
    rows = _summaries(include_custom)
    window = _date_filters(rows, start, today)
    selected = [*window, *([rows.c.kind == kind] if kind != "all" else [])]
    c = rows.c
    groups = list(session.execute(select(
        c.kind, c.status, func.count().label("runs"),
        func.sum(case((c.failed_tests > 0, 1), else_=0)).label("failed_runs"),
        func.sum(case((c.error_tests > 0, 1), else_=0)).label("error_runs"),
        *[func.sum(getattr(c, field)).label(field) for field in ("passed_tests", "failed_tests", "error_tests")],
    ).where(*window).group_by(c.kind, c.status)).mappings())
    overview = _metrics(row for row in groups if kind == "all" or row["kind"] == kind)
    breakdown = [KindPerformanceRead(kind=k, metrics=_metrics(row for row in groups if row["kind"] == k))
                 for k in ("official", "custom")]
    day = func.date(c.created_at).label("day")
    daily = session.execute(select(day, func.count().label("evaluations"),
        *[func.sum(getattr(c, field)).label(field) for field in ("passed_tests", "failed_tests", "error_tests")]
    ).where(*selected).group_by(day)).mappings()
    by_day = {row["day"]: row for row in daily}
    activity = []
    for index in range(days):
        current = start + timedelta(days=index)
        values = by_day.get(current.isoformat(), {})
        activity.append(UnifiedActivityRead(date=current, **{field: values.get(field, 0) for field in
            ("evaluations", "passed_tests", "failed_tests", "error_tests")}))
    recent = session.execute(select(rows).where(*selected)
        .order_by(c.created_at.desc(), c.kind.asc(), c.id.desc()).limit(RECENT_LIMIT)).mappings()
    return UnifiedDashboardRead(range=DashboardRangeRead(days=days, start_date=start, end_date=today),
        kind=kind, overview=overview, activity=activity, kind_breakdown=breakdown,
        recent_evaluations=[_read(row) for row in recent])
