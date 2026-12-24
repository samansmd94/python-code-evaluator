"""Read-only custom report API tests using temporary database fixtures."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from backend.app.models import (
    CustomEvaluation,
    CustomTestResult,
    EvaluationRun,
    Exercise,
    Submission,
    TestSuite,
)
from backend.app.schemas import CustomEvaluationCreate, CustomExecutionOutcome
from backend.app.services.custom_evaluation_service import CustomEvaluationService
from backend.app.services.custom_validation_service import prepare_custom_evaluation

NOW = datetime(2026, 12, 14, 10, 0, tzinfo=timezone.utc)
SOURCE = "def calculate(value=1, *, label=None):\n    return value\n"


def _prepared():
    return prepare_custom_evaluation(
        CustomEvaluationCreate(
            name="Report API fixture",
            original_filename="report_fixture.py",
            source_code=SOURCE,
            function_name="calculate",
            comparison={"mode": "tolerance", "tolerance": 0.05},
            test_cases=[
                {"name": "returns null", "args": [], "kwargs": {}, "expected": None},
                {"name": "runtime error", "args": [2], "kwargs": {}, "expected": 2},
                {
                    "name": "failed result",
                    "args": [],
                    "kwargs": {"label": "case"},
                    "expected": 5,
                },
            ],
        )
    )


def _create_evaluation(client, *, terminal_status: str | None = None):
    service = client.app.state.custom_evaluation_service
    prepared = _prepared()
    with client.app.state.session_factory() as session:
        lease = service.create(session, prepared, now=NOW)
    if terminal_status == "completed":
        outcomes = [
            CustomExecutionOutcome(
                case_index=3, status="returned", actual=6, duration_ms=3
            ),
            CustomExecutionOutcome(
                case_index=1, status="returned", actual=None, duration_ms=1
            ),
            CustomExecutionOutcome(
                case_index=2,
                status="runtime_error",
                actual=None,
                duration_ms=2,
            ),
        ]
        with client.app.state.session_factory() as session:
            service.finalize(
                session, lease, outcomes, duration_ms=12, now=NOW + timedelta(seconds=1)
            )
    elif terminal_status == "interrupted":
        with client.app.state.session_factory() as session:
            service.recover(session, now=NOW + timedelta(seconds=121))
    elif terminal_status is not None:
        with client.app.state.session_factory() as session:
            service.fail(
                session,
                lease,
                status=terminal_status,
                duration_ms=15,
                now=NOW + timedelta(seconds=1),
            )
    return lease.evaluation_id, lease


def test_completed_custom_report_contains_snapshots_counts_and_ordered_results(client):
    evaluation_id, _lease = _create_evaluation(client, terminal_status="completed")

    response = client.get(f"/api/custom-evaluations/{evaluation_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["id"] == evaluation_id
    assert body["kind"] == "custom"
    assert body["name"] == "Report API fixture"
    assert body["original_filename"] == "report_fixture.py"
    assert body["source_code"] == SOURCE
    assert body["function_name"] == "calculate"
    assert body["function_signature"] == "calculate(value=1, *, label=None)"
    assert body["comparison_mode"] == "tolerance"
    assert body["tolerance"] == 0.05
    assert body["planned_test_count"] == 3
    assert body["test_cases_snapshot"] == [
        {"name": "returns null", "args": [], "kwargs": {}, "expected": None},
        {"name": "runtime error", "args": [2], "kwargs": {}, "expected": 2},
        {
            "name": "failed result",
            "args": [],
            "kwargs": {"label": "case"},
            "expected": 5,
        },
    ]
    assert (body["total_tests"], body["passed_tests"], body["failed_tests"]) == (3, 1, 1)
    assert body["error_tests"] == 1
    assert body["success_rate"] == pytest.approx(100 / 3)
    assert [item["case_index"] for item in body["test_results"]] == [1, 2, 3]
    assert [item["status"] for item in body["test_results"]] == [
        "passed",
        "runtime_error",
        "failed",
    ]
    assert body["test_results"][0]["expected_output"] is None
    assert body["test_results"][0]["actual_output"] is None
    assert body["test_results"][0]["status"] == "passed"
    assert body["test_results"][1]["actual_output"] is None
    assert body["test_results"][1]["status"] == "runtime_error"
    assert body["test_results"][1]["error_message"]
    assert body["test_results"][2]["expected_output"] == 5
    assert body["test_results"][2]["actual_output"] == 6
    assert body["created_at"]
    assert body["completed_at"]
    assert body["duration_ms"] == 12


def test_invalid_submission_status_is_retrievable_without_changing_result_semantics(client):
    evaluation_id, lease = _create_evaluation(client)
    service = client.app.state.custom_evaluation_service
    with client.app.state.session_factory() as session:
        service.finalize(
            session,
            lease,
            [
                CustomExecutionOutcome(
                    case_index=1,
                    status="syntax_error",
                    actual=None,
                    duration_ms=0,
                ),
                CustomExecutionOutcome(
                    case_index=2,
                    status="missing_function",
                    actual=None,
                    duration_ms=0,
                ),
                CustomExecutionOutcome(
                    case_index=3,
                    status="returned",
                    actual=5,
                    duration_ms=1,
                ),
            ],
            duration_ms=1,
            now=NOW + timedelta(seconds=1),
        )

    response = client.get(f"/api/custom-evaluations/{evaluation_id}")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "invalid_submission"
    assert body["total_tests"] == 3
    assert body["passed_tests"] == 1
    assert body["error_tests"] == 2
    assert body["success_rate"] == pytest.approx(100 / 3)


def test_running_report_keeps_null_rate_and_retrieval_does_not_mutate_lifecycle(client):
    evaluation_id, lease = _create_evaluation(client)
    with client.app.state.session_factory() as session:
        before = session.get(CustomEvaluation, evaluation_id)
        before_state = (
            before.status,
            before.execution_owner,
            before.lease_expires_at,
            before.completed_at,
            before.total_tests,
            before.success_rate,
            session.query(CustomTestResult)
            .filter_by(custom_evaluation_id=evaluation_id)
            .count(),
        )

    response = client.get(f"/api/custom-evaluations/{evaluation_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "custom"
    assert body["status"] == "running"
    assert body["total_tests"] == 0
    assert body["success_rate"] is None
    assert body["test_results"] == []
    assert "execution_owner" not in body
    assert "lease_expires_at" not in body
    with client.app.state.session_factory() as session:
        after = session.get(CustomEvaluation, evaluation_id)
        after_state = (
            after.status,
            after.execution_owner,
            after.lease_expires_at,
            after.completed_at,
            after.total_tests,
            after.success_rate,
            session.query(CustomTestResult)
            .filter_by(custom_evaluation_id=evaluation_id)
            .count(),
        )
    assert after_state == before_state
    assert after.execution_owner == lease.execution_owner


@pytest.mark.parametrize(
    ("status", "expected_message"),
    [
        ("timed_out", "time limit"),
        ("output_limit", "output limit"),
        ("infrastructure_error", "unavailable"),
        ("internal_error", "could not be completed"),
        ("interrupted", "ended before an evaluation report was saved"),
    ],
)
def test_run_level_failure_reports_have_safe_messages_and_no_case_results(
    client, status, expected_message
):
    evaluation_id, _lease = _create_evaluation(client, terminal_status=status)

    response = client.get(f"/api/custom-evaluations/{evaluation_id}")

    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "custom"
    assert body["status"] == status
    assert body["total_tests"] == 0
    assert body["success_rate"] is None
    assert body["test_results"] == []
    assert expected_message in body["failure_message"]
    assert "traceback" not in body["failure_message"].lower()
    assert "docker" not in body["failure_message"].lower()


def test_unknown_and_malformed_custom_identifiers_follow_http_validation_conventions(client):
    unknown = client.get("/api/custom-evaluations/999999")
    malformed = client.get("/api/custom-evaluations/not-an-integer")
    nonpositive = client.get("/api/custom-evaluations/0")

    assert unknown.status_code == 404
    assert unknown.json()["detail"] == {
        "code": "custom_evaluation_not_found",
        "message": "Custom evaluation not found.",
    }
    assert malformed.status_code == 422
    assert nonpositive.status_code == 422
    assert malformed.json()["detail"]["code"] == "invalid_request"
    assert nonpositive.json()["detail"]["code"] == "invalid_request"


def test_official_and_custom_identifiers_are_namespaced_when_integer_ids_overlap(client):
    custom_id, _lease = _create_evaluation(client)
    with client.app.state.session_factory() as session:
        suite = session.scalar(select(TestSuite).order_by(TestSuite.id))
        exercise = session.get(Exercise, suite.exercise_id)
        submission = Submission(
            exercise_id=exercise.id,
            test_suite_id=suite.id,
            source_code=f"def {exercise.function_name}(*args): return None\n",
        )
        official = EvaluationRun(
            submission=submission,
            status="completed",
            total_tests=1,
            passed_tests=1,
            failed_tests=0,
            error_tests=0,
            success_rate=100.0,
            duration_ms=2,
        )
        session.add(official)
        session.commit()
        official_id = official.id

    assert custom_id == official_id
    custom_response = client.get(f"/api/custom-evaluations/{custom_id}")
    official_response = client.get(f"/api/evaluations/{official_id}")

    assert custom_response.status_code == 200
    assert custom_response.json()["kind"] == "custom"
    assert official_response.status_code == 200
    assert official_response.json()["id"] == official_id
    assert "kind" not in official_response.json()
    assert "source_code" not in official_response.json() or isinstance(
        official_response.json()["source_code"], str
    )


def test_custom_validation_and_official_report_routes_remain_available(client):
    inspected = client.post(
        "/api/custom-evaluations/inspect",
        json={"source_code": "def f(): return None"},
    )
    imported = client.post(
        "/api/custom-evaluations/test-suites/validate",
        content=(
            b'{"format":"python-code-evaluator.test-suite","version":1,'
            b'"name":"Suite","function_name":"f","test_cases":['
            b'{"name":"null","args":[],"kwargs":{},"expected":null}]}'
        ),
        headers={"content-type": "application/json"},
    )
    official_missing = client.get("/api/evaluations/999999")

    assert inspected.status_code == 200
    assert imported.status_code == 200
    assert imported.json()["test_cases"][0]["expected"] is None
    assert official_missing.status_code == 404


def test_service_report_schema_excludes_private_lifecycle_fields(client):
    evaluation_id, _lease = _create_evaluation(client, terminal_status="completed")
    response = client.get(f"/api/custom-evaluations/{evaluation_id}")
    body = response.json()

    forbidden = {
        "execution_owner",
        "lease_expires_at",
        "database_url",
        "docker_binary",
        "container_name",
    }
    assert forbidden.isdisjoint(body)
    assert forbidden.isdisjoint(body["test_results"][0])
