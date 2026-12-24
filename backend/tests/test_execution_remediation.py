"""Regression tests for response presence and unavailable custom storage."""

from unittest.mock import Mock

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.execution.docker_runner import (
    ContainerCleanupError,
    ContainerTimedOutError,
    DockerRunner,
)
from backend.app.execution import docker_runner as runner_module
from backend.app.execution.protocol import CaseExecution, CaseInput, WorkerResponse
from backend.app.main import create_app
from backend.app.schemas import CustomExecutionOutcome
from backend.tests.conftest import ALEMBIC_CONFIG


@pytest.mark.parametrize(
    "model,identity",
    [(CaseExecution, "case_number"), (CustomExecutionOutcome, "case_index")],
)
def test_returned_requires_explicit_actual_but_accepts_null(model, identity):
    payload = {identity: 1, "status": "returned", "duration_ms": 1}
    with pytest.raises(ValidationError):
        model.model_validate(payload)
    assert model.model_validate({**payload, "actual": None}).actual is None
    assert model.model_validate({**payload, "actual": 0}).actual == 0
    error = {**payload, "status": "runtime_error"}
    assert model.model_validate(error).actual is None
    with pytest.raises(ValidationError):
        model.model_validate({**error, "actual": 1})


def test_worker_response_missing_actual_is_rejected():
    with pytest.raises(ValidationError):
        WorkerResponse.model_validate_json(
            b'{"results":[{"case_number":1,"status":"returned","duration_ms":1}]}'
        )
    response = WorkerResponse.model_validate_json(
        b'{"results":[{"case_number":1,"status":"returned","actual":null,"duration_ms":1}]}'
    )
    assert response.results[0].actual is None


@pytest.mark.parametrize("legacy", [True, False])
def test_custom_report_handles_schema_availability(migrated_database, legacy):
    # This URL points only to the per-test temporary database.
    if legacy:
        config = Config(str(ALEMBIC_CONFIG))
        config.set_main_option("sqlalchemy.url", migrated_database.replace("%", "%%"))
        command.downgrade(config, "0005_durable_evaluation_lifecycle")
    app = create_app(migrated_database)
    with TestClient(app) as client:
        assert client.get("/api/exercises").status_code == 200
        response = client.get("/api/custom-evaluations/1")
    if legacy:
        assert response.status_code == 503
        assert response.json()["detail"]["code"] == "custom_schema_unavailable"
    else:
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "custom_evaluation_not_found"


def test_cleanup_failure_preserves_primary_error_and_logs_safe_diagnostic(monkeypatch):
    runner = DockerRunner()
    monkeypatch.setattr(runner, "_check_docker", lambda: None)

    def timeout(*_args):
        raise ContainerTimedOutError("primary timeout")

    def cleanup_failure(_name):
        raise ContainerCleanupError("private diagnostic")

    monkeypatch.setattr(runner, "_run_bounded", timeout)
    monkeypatch.setattr(runner, "_remove_container", cleanup_failure)
    warning = Mock()
    monkeypatch.setattr(runner_module.logger, "warning", warning)
    with pytest.raises(ContainerTimedOutError):
        runner.execute(
            "def add(a, b): return a + b", "add",
            [CaseInput(case_number=1, input_data=[1, 2])],
        )
    warning.assert_called_once_with("Container cleanup unconfirmed after execution failure")
