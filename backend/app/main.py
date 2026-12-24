"""FastAPI application factory and ASGI entry point."""

from contextlib import asynccontextmanager
import os
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import inspect, text
from sqlalchemy.orm import sessionmaker

from .api import router
from .database import (
    create_database_engine,
    create_session_factory,
    get_database_url,
)
from .execution.docker_runner import DockerRunner
from .request_limits import SubmissionBodyLimitMiddleware
from .seed import seed_initial_data
from .services.analytics_service import DashboardAnalyticsService
from .services.custom_evaluation_service import CustomEvaluationService
from .services.evaluation_service import ExecutionRunner, EvaluationService
from .services.evaluation_recovery_service import EvaluationRecoveryService

LEGACY_SCHEMA_REVISION = "0005_durable_evaluation_lifecycle"
CUSTOM_SCHEMA_TABLES = {"custom_evaluations", "custom_test_results"}


def _custom_schema_available(engine) -> bool:
    """Return False only for the known 0005 schema; surface other mismatches."""
    with engine.connect() as connection:
        inspector = inspect(connection)
        present_tables = {
            table
            for table in CUSTOM_SCHEMA_TABLES
            if inspector.has_table(table)
        }
        if present_tables == CUSTOM_SCHEMA_TABLES:
            return True
        if present_tables:
            raise RuntimeError("Custom evaluation schema is only partially present.")
        if not inspector.has_table("alembic_version"):
            raise RuntimeError("Cannot determine database revision for custom recovery.")
        revisions = connection.execute(
            text("SELECT version_num FROM alembic_version")
        ).scalars().all()
        if revisions == [LEGACY_SCHEMA_REVISION]:
            return False
        raise RuntimeError(
            "Custom evaluation tables are missing for the current database revision."
        )


def create_app(
    database_url: Optional[str] = None,
    *,
    seed_data: bool = True,
    execution_runner: Optional[ExecutionRunner] = None,
) -> FastAPI:
    """Create an app with its own engine, session factory, and catalog seed."""
    engine = create_database_engine(database_url or get_database_url())
    session_factory: sessionmaker = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if seed_data:
            with session_factory() as session:
                seed_initial_data(session)
        with session_factory() as session:
            app.state.evaluation_recovery_service.recover(session)
        app.state.custom_schema_available = _custom_schema_available(engine)
        if app.state.custom_schema_available:
            with session_factory() as session:
                app.state.custom_evaluation_service.recover(session)
        yield
        engine.dispose()

    app = FastAPI(
        title="Python Code Evaluator API",
        version="3.0.1",
        description=(
            "Exercise catalog and Docker-isolated Python evaluation API. "
            "Untrusted source is never run in this application process."
        ),
        lifespan=lifespan,
    )
    app.state.engine = engine
    app.state.custom_schema_available = True
    app.state.session_factory = session_factory
    app.state.evaluation_service = EvaluationService(execution_runner or DockerRunner())
    app.state.custom_evaluation_service = CustomEvaluationService()
    app.state.dashboard_analytics_service = DashboardAnalyticsService()
    app.state.evaluation_recovery_service = EvaluationRecoveryService()
    cors_origins = [
        origin.strip()
        for origin in os.environ.get("CORS_ORIGINS", "").split(",")
        if origin.strip()
    ]
    if cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=cors_origins,
            allow_methods=["GET", "POST"],
            allow_headers=["Accept", "Content-Type"],
            allow_credentials=False,
        )
    app.add_middleware(SubmissionBodyLimitMiddleware)
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def custom_request_validation_error(
        request: Request, error: RequestValidationError
    ):
        """Use a stable custom error envelope without changing official APIs."""
        if request.url.path.startswith("/api/custom-evaluations"):
            return JSONResponse(
                status_code=422,
                content={
                    "detail": {
                        "code": "invalid_request",
                        "message": "The custom evaluation request is invalid.",
                    }
                },
            )
        return await request_validation_exception_handler(request, error)

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        """Basic process health check; database readiness is checked by requests."""
        return {"status": "ok"}

    return app


app = create_app()
