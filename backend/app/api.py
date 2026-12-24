"""Read-only endpoints for exercises, suites, and official test cases."""

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from .database import get_db
from .models import Exercise, TestCase, TestSuite
from .schemas import (
    CustomEvaluationRead,
    CustomAPIErrorDetail,
    CustomAPIErrorResponse,
    CustomTestSuiteDocument,
    DashboardAnalyticsRead,
    EvaluationRead,
    EvaluationPageRead,
    ExerciseRead,
    SourceInspectionRead,
    SourceInspectionRequest,
    SubmissionCreate,
    TestCaseRead,
    TestSuiteRead,
)
from .services.analytics_service import DashboardAnalyticsService
from .services.custom_evaluation_service import (
    CustomEvaluationNotFoundError,
    CustomEvaluationService,
)
from .services.custom_validation_service import (
    CustomSourceTooLargeError,
    CustomValidationError,
    ImportedSuiteTooLargeError,
    inspect_source,
    validate_suite_document,
)
from .services.evaluation_service import (
    EvaluationService,
    ExerciseNotFoundError,
    ExecutionUnavailableError,
    SuiteNotFoundError,
)
from .schemas import RunStatus
from .services.unified_evaluation_service import get_unified_dashboard, get_unified_history
from .unified_schemas import HistorySort, KindFilter, UnifiedDashboardRead, UnifiedHistoryRead

router = APIRouter(prefix="/api")


@router.get("/evaluation-history", response_model=UnifiedHistoryRead)
def unified_history(
    request: Request,
    session: Session = Depends(get_db),
    kind: KindFilter = "all",
    search: str | None = Query(default=None, max_length=150),
    statuses: list[RunStatus] | None = Query(default=None, alias="status"),
    start_date: date | None = None,
    end_date: date | None = None,
    sort: HistorySort = "newest",
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> UnifiedHistoryRead:
    """List official and custom evaluations without exposing their snapshots."""
    if start_date and end_date and start_date > end_date:
        raise HTTPException(status_code=422, detail="start_date must be on or before end_date")
    return get_unified_history(session, kind=kind, search=search, statuses=statuses,
                               start_date=start_date, end_date=end_date, sort=sort, limit=limit, offset=offset,
                               include_custom=request.app.state.custom_schema_available)


@router.get("/analytics/unified-dashboard", response_model=UnifiedDashboardRead)
def unified_dashboard(
    request: Request,
    session: Session = Depends(get_db),
    date_range: str = Query(default="7d", alias="range", pattern="^(7d|30d)$"),
    kind: KindFilter = "all",
) -> UnifiedDashboardRead:
    """Return UTC calendar metrics for the selected evaluation kinds."""
    return get_unified_dashboard(session, date_range, kind, include_custom=request.app.state.custom_schema_available)


@router.post(
    "/custom-evaluations/inspect",
    response_model=SourceInspectionRead,
    responses={
        413: {"model": CustomAPIErrorResponse},
        422: {"model": CustomAPIErrorResponse},
    },
)
def inspect_custom_source(payload: SourceInspectionRequest) -> SourceInspectionRead:
    """Statically inspect source without importing or executing it."""
    try:
        return inspect_source(payload.source_code, payload.original_filename)
    except CustomSourceTooLargeError as error:
        raise HTTPException(
            status_code=413,
            detail=CustomAPIErrorDetail(
                code="source_too_large", message=str(error)
            ).model_dump(exclude_none=True),
        ) from error
    except CustomValidationError as error:
        raise HTTPException(
            status_code=422,
            detail=CustomAPIErrorDetail(
                code="invalid_source", message=str(error)
            ).model_dump(exclude_none=True),
        ) from error


@router.post(
    "/custom-evaluations/test-suites/validate",
    response_model=CustomTestSuiteDocument,
    responses={
        413: {"model": CustomAPIErrorResponse},
        422: {"model": CustomAPIErrorResponse},
    },
)
async def validate_custom_test_suite(
    request: Request,
    suite_name: str | None = Query(default=None, min_length=1, max_length=150),
    function_name: str | None = Query(default=None, min_length=1, max_length=100),
) -> CustomTestSuiteDocument:
    """Validate versioned or legacy JSON; never saves or executes the suite."""
    raw = await request.body()
    try:
        return validate_suite_document(
            raw,
            legacy_name=suite_name,
            legacy_function_name=function_name,
        )
    except ImportedSuiteTooLargeError as error:
        raise HTTPException(
            status_code=413,
            detail=CustomAPIErrorDetail(
                code="test_suite_too_large", message=str(error)
            ).model_dump(exclude_none=True),
        ) from error
    except CustomValidationError as error:
        message = str(error)
        raise HTTPException(
            status_code=422,
            detail=CustomAPIErrorDetail(
                code="invalid_test_suite", message=message
            ).model_dump(exclude_none=True),
        ) from error


@router.get(
    "/custom-evaluations/{custom_evaluation_id}",
    response_model=CustomEvaluationRead,
    responses={
        404: {"model": CustomAPIErrorResponse},
        422: {"model": CustomAPIErrorResponse},
        503: {"model": CustomAPIErrorResponse},
    },
)
def get_custom_evaluation_report(
    request: Request,
    custom_evaluation_id: int = Path(ge=1),
    session: Session = Depends(get_db),
) -> CustomEvaluationRead:
    """Retrieve one saved custom report without changing its lifecycle state."""
    if not request.app.state.custom_schema_available:
        raise HTTPException(
            status_code=503,
            detail=CustomAPIErrorDetail(
                code="custom_schema_unavailable",
                message="Custom evaluation storage is unavailable.",
            ).model_dump(exclude_none=True),
        )
    service: CustomEvaluationService = request.app.state.custom_evaluation_service
    try:
        return service.get_report(session, custom_evaluation_id)
    except CustomEvaluationNotFoundError:
        raise HTTPException(
            status_code=404,
            detail=CustomAPIErrorDetail(
                code="custom_evaluation_not_found",
                message="Custom evaluation not found.",
            ).model_dump(exclude_none=True),
        )


@router.get("/analytics/dashboard", response_model=DashboardAnalyticsRead)
def get_dashboard_analytics(
    request: Request,
    date_range: str = Query(default="7d", alias="range", pattern="^(7d|30d)$"),
    session: Session = Depends(get_db),
) -> DashboardAnalyticsRead:
    """Return bounded, database-aggregated dashboard analytics."""
    request.app.state.evaluation_recovery_service.recover(session)
    service: DashboardAnalyticsService = request.app.state.dashboard_analytics_service
    return service.get_dashboard(session, date_range)


@router.get("/exercises", response_model=list[ExerciseRead])
def list_exercises(session: Session = Depends(get_db)) -> list[Exercise]:
    """List exercises in a stable title order."""
    return list(session.scalars(select(Exercise).order_by(Exercise.title)))


@router.get("/exercises/{exercise_slug}", response_model=ExerciseRead)
def get_exercise(exercise_slug: str, session: Session = Depends(get_db)) -> Exercise:
    """Return one exercise by its stable slug."""
    exercise = session.scalar(
        select(Exercise).where(Exercise.slug == exercise_slug)
    )
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    return exercise


@router.get(
    "/exercises/{exercise_slug}/test-suites",
    response_model=list[TestSuiteRead],
)
def list_exercise_suites(
    exercise_slug: str, session: Session = Depends(get_db)
) -> list[dict[str, Any]]:
    """List versioned suites belonging to an exercise."""
    exercise = session.scalar(
        select(Exercise).where(Exercise.slug == exercise_slug)
    )
    if exercise is None:
        raise HTTPException(status_code=404, detail="Exercise not found")
    return _suite_rows(session, Exercise.slug == exercise_slug)


@router.get("/test-suites", response_model=list[TestSuiteRead])
def list_test_suites(
    exercise_slug: str | None = None,
    session: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """List suites, optionally filtered by exercise slug."""
    if exercise_slug is not None:
        exists = session.scalar(
            select(Exercise.id).where(Exercise.slug == exercise_slug)
        )
        if exists is None:
            raise HTTPException(status_code=404, detail="Exercise not found")
    condition = Exercise.slug == exercise_slug if exercise_slug else None
    return _suite_rows(session, condition)


@router.get("/test-suites/{suite_slug}", response_model=TestSuiteRead)
def get_test_suite(suite_slug: str, session: Session = Depends(get_db)) -> dict[str, Any]:
    """Return suite metadata and its current official case count."""
    row = _suite_row(session, suite_slug)
    if row is None:
        raise HTTPException(status_code=404, detail="Test suite not found")
    return row


@router.get(
    "/test-suites/{suite_slug}/test-cases",
    response_model=list[TestCaseRead],
)
def list_test_cases(
    suite_slug: str, session: Session = Depends(get_db)
) -> list[TestCase]:
    """Return official cases in order; this API exposes no write operation."""
    suite_id = session.scalar(
        select(TestSuite.id).where(TestSuite.slug == suite_slug)
    )
    if suite_id is None:
        raise HTTPException(status_code=404, detail="Test suite not found")
    return list(
        session.scalars(
            select(TestCase)
            .where(TestCase.test_suite_id == suite_id)
            .order_by(TestCase.case_number)
        )
    )


@router.post(
    "/submissions",
    response_model=EvaluationRead,
    status_code=status.HTTP_201_CREATED,
)
def create_submission(
    payload: SubmissionCreate,
    request: Request,
    session: Session = Depends(get_db),
) -> EvaluationRead:
    """Evaluate source in Docker; function name and cases come from the suite."""
    request.app.state.evaluation_recovery_service.recover(session)
    service: EvaluationService = request.app.state.evaluation_service
    try:
        return service.submit(session, payload)
    except SuiteNotFoundError:
        raise HTTPException(status_code=404, detail="Test suite not found")
    except ExecutionUnavailableError as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "Isolated execution is unavailable.",
                "evaluation_id": error.evaluation_id,
            },
        )


@router.get("/evaluations", response_model=EvaluationPageRead)
def list_evaluations(
    request: Request,
    session: Session = Depends(get_db),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    exercise_slug: str | None = Query(default=None, min_length=1, max_length=80),
) -> EvaluationPageRead:
    """List bounded evaluation summaries, optionally filtered by exercise."""
    request.app.state.evaluation_recovery_service.recover(session)
    service: EvaluationService = request.app.state.evaluation_service
    try:
        return service.list_evaluations(
            session,
            limit=limit,
            offset=offset,
            exercise_slug=exercise_slug,
        )
    except ExerciseNotFoundError:
        raise HTTPException(status_code=404, detail="Exercise not found")


@router.get("/evaluations/{evaluation_id}", response_model=EvaluationRead)
def get_evaluation(
    evaluation_id: int,
    request: Request,
    session: Session = Depends(get_db),
) -> EvaluationRead:
    """Retrieve a persisted evaluation and its per-test history."""
    request.app.state.evaluation_recovery_service.recover(session)
    service: EvaluationService = request.app.state.evaluation_service
    evaluation = service.get_evaluation(session, evaluation_id)
    if evaluation is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    return evaluation


def _suite_rows(
    session: Session, exercise_condition: Any = None
) -> list[dict[str, Any]]:
    statement = (
        select(TestSuite, func.count(TestCase.id).label("case_count"))
        .join(TestSuite.exercise)
        .outerjoin(TestSuite.test_cases)
        .options(joinedload(TestSuite.exercise))
        .group_by(TestSuite.id)
        .order_by(Exercise.title, TestSuite.version)
    )
    if exercise_condition is not None:
        statement = statement.where(exercise_condition)
    return [
        _suite_payload(suite, case_count)
        for suite, case_count in session.execute(statement).all()
    ]


def _suite_row(session: Session, suite_slug: str) -> dict[str, Any] | None:
    row = (
        session.execute(
            select(TestSuite, func.count(TestCase.id).label("case_count"))
            .join(TestSuite.exercise)
            .outerjoin(TestSuite.test_cases)
            .options(joinedload(TestSuite.exercise))
            .where(TestSuite.slug == suite_slug)
            .group_by(TestSuite.id)
        )
        .first()
    )
    if row is None:
        return None
    suite, case_count = row
    return _suite_payload(suite, case_count)


def _suite_payload(suite: TestSuite, case_count: int) -> dict[str, Any]:
    return {
        "id": suite.id,
        "slug": suite.slug,
        "exercise_slug": suite.exercise.slug,
        "name": suite.name,
        "description": suite.description,
        "version": suite.version,
        "case_count": case_count,
        "created_at": suite.created_at,
    }
