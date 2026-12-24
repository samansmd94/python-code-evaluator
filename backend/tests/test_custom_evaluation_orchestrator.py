"""Custom orchestration tests with trusted fake outcome adapters only."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from backend.app.database import create_database_engine, create_session_factory
from backend.app.main import create_app
from backend.app.models import CustomEvaluation, CustomTestResult
from backend.app.schemas import CustomEvaluationCreate, CustomExecutionOutcome
from backend.app.services.custom_evaluation_orchestrator import (
    CustomEvaluationOrchestrationError,
    CustomEvaluationOrchestrator,
    CustomExecutionBatch,
    CustomRunFailure,
)
from backend.app.services.custom_evaluation_service import (
    ActiveCustomEvaluationError,
    CustomEvaluationService,
    CustomEvaluationTransitionError,
)
from backend.app.services.custom_validation_service import (
    CustomValidationError,
    prepare_custom_evaluation,
)


NOW = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
SOURCE = "def calculate(value=1, *, scale=2):\n    return value * scale\n"


def _request(*, comparison=None, cases=None, source=SOURCE, function="calculate"):
    return CustomEvaluationCreate(
        name="Orchestration fixture",
        original_filename="solution.py",
        source_code=source,
        function_name=function,
        comparison=comparison or {"mode": "exact"},
        test_cases=cases
        or [
            {"name": "first", "args": [2], "kwargs": {}, "expected": 4},
            {
                "name": "keyword null",
                "args": [],
                "kwargs": {"scale": None},
                "expected": None,
            },
        ],
    )


def _returned(case_index, actual, duration_ms=1):
    return CustomExecutionOutcome(
        case_index=case_index,
        status="returned",
        actual=actual,
        duration_ms=duration_ms,
    )


class FakeAdapter:
    def __init__(self, result=None, callback=None):
        self.result = result
        self.callback = callback
        self.request = None

    def execute(self, request):
        self.request = request
        if self.callback is not None:
            return self.callback(request)
        return self.result


@pytest.fixture
def store(migrated_database):
    engine = create_database_engine(migrated_database)
    factory = create_session_factory(engine)
    yield engine, factory
    engine.dispose()


def _orchestrator(factory, adapter, lifecycle=None):
    return CustomEvaluationOrchestrator(factory, adapter, lifecycle)


def _row(factory, evaluation_id):
    with factory() as session:
        row = session.get(CustomEvaluation, evaluation_id)
        return {
            "status": row.status,
            "total_tests": row.total_tests,
            "success_rate": row.success_rate,
            "failure_message": row.failure_message,
            "duration_ms": row.duration_ms,
            "test_result_count": session.query(CustomTestResult)
            .filter_by(custom_evaluation_id=evaluation_id)
            .count(),
        }


def test_successful_orchestration_commits_before_adapter_and_returns_report(store):
    engine, factory = store
    commit_events = []
    event.listen(engine, "commit", lambda _connection: commit_events.append("commit"))

    def inspect_request(adapter_request):
        assert commit_events
        with factory() as session:
            run = session.scalar(select(CustomEvaluation))
            assert run.status == "running"
            assert run.source_code == SOURCE
            assert run.test_results == []
        assert adapter_request.source_code == SOURCE
        assert adapter_request.function_name == "calculate"
        assert [case.case_index for case in adapter_request.test_cases] == [1, 2]
        assert adapter_request.test_cases[0].args == [2]
        assert adapter_request.test_cases[1].kwargs == {"scale": None}
        assert not hasattr(adapter_request.test_cases[0], "expected")
        assert not hasattr(adapter_request, "comparison_mode")
        return CustomExecutionBatch(
            outcomes=[_returned(1, 4), _returned(2, None)], duration_ms=9
        )

    adapter = FakeAdapter(callback=inspect_request)
    report = _orchestrator(factory, adapter).evaluate(_request(), now=NOW)

    assert report.kind == "custom"
    assert report.status == "completed"
    assert report.total_tests == 2
    assert report.passed_tests == 2
    assert report.success_rate == 100
    assert [result.case_index for result in report.test_results] == [1, 2]
    assert report.test_results[1].actual_output is None
    assert "execution_owner" not in report.model_dump()
    assert "lease_expires_at" not in report.model_dump()


def test_orchestration_uses_saved_expected_values_and_tolerance_comparison(store):
    _engine, factory = store
    adapter = FakeAdapter(
        CustomExecutionBatch(
            outcomes=[_returned(1, 1.01), _returned(2, None)], duration_ms=4
        )
    )
    request = _request(
        comparison={"mode": "tolerance", "tolerance": 0.02},
        cases=[
            {"name": "close", "args": [1], "kwargs": {}, "expected": 1.0},
            {"name": "null", "args": [], "kwargs": {"scale": None}, "expected": None},
        ],
    )

    report = _orchestrator(factory, adapter).evaluate(request, now=NOW)

    assert report.status == "completed"
    assert report.passed_tests == 2
    assert report.failed_tests == 0
    assert report.test_cases_snapshot[0]["expected"] == 1.0
    assert not hasattr(adapter.request.test_cases[0], "expected")


def test_exact_comparison_records_an_incorrect_return_as_failed(store):
    _engine, factory = store
    report = _orchestrator(
        factory,
        FakeAdapter(
            CustomExecutionBatch(
                outcomes=[_returned(1, 999), _returned(2, None)], duration_ms=2
            )
        ),
    ).evaluate(_request(), now=NOW)

    assert report.status == "completed"
    assert report.passed_tests == 1
    assert report.failed_tests == 1
    assert report.error_tests == 0
    assert report.test_results[0].status == "failed"


def test_invalid_request_is_rejected_before_any_record_is_created(store):
    _engine, factory = store
    adapter = FakeAdapter(CustomExecutionBatch(outcomes=[], duration_ms=0))
    orchestrator = _orchestrator(factory, adapter)

    with pytest.raises(CustomValidationError):
        orchestrator.evaluate(_request(function="not_defined"), now=NOW)
    with pytest.raises(CustomValidationError):
        orchestrator.evaluate(_request(source="def calculate(:"), now=NOW)

    with factory() as session:
        assert session.scalar(select(CustomEvaluation.id)) is None
    assert adapter.request is None


def test_active_run_conflict_is_propagated_without_touching_official_records(store):
    _engine, factory = store
    lifecycle = CustomEvaluationService()
    prepared = prepare_custom_evaluation(_request())
    with factory() as session:
        lifecycle.create(session, prepared, now=NOW)

    adapter = FakeAdapter(CustomExecutionBatch(outcomes=[], duration_ms=0))
    with pytest.raises(ActiveCustomEvaluationError):
        _orchestrator(factory, adapter, lifecycle).evaluate(_request(), now=NOW)

    with factory() as session:
        assert len(session.scalars(select(CustomEvaluation.id)).all()) == 1
    assert adapter.request is None


def test_expired_running_evaluation_is_recovered_before_new_slot_is_acquired(store):
    _engine, factory = store
    lifecycle = CustomEvaluationService()
    prepared = prepare_custom_evaluation(_request())
    with factory() as session:
        old_lease = lifecycle.create(session, prepared, now=NOW)
    adapter = FakeAdapter(
        CustomExecutionBatch(
            outcomes=[_returned(1, 4), _returned(2, None)], duration_ms=2
        )
    )

    report = _orchestrator(factory, adapter, lifecycle).evaluate(
        _request(), now=NOW + timedelta(seconds=121)
    )

    assert report.status == "completed"
    old = _row(factory, old_lease.evaluation_id)
    assert old["status"] == "interrupted"
    assert old["success_rate"] is None
    assert old["test_result_count"] == 0


@pytest.mark.parametrize(
    ("status", "message_fragment"),
    [
        ("timed_out", "time limit"),
        ("output_limit", "output limit"),
        ("infrastructure_error", "unavailable"),
        ("internal_error", "could not be completed"),
    ],
)
def test_run_level_failures_save_no_case_results(store, status, message_fragment):
    _engine, factory = store
    report = _orchestrator(
        factory, FakeAdapter(CustomRunFailure(status=status, duration_ms=11))
    ).evaluate(_request(), now=NOW)

    assert report.status == status
    assert report.total_tests == 0
    assert report.success_rate is None
    assert report.duration_ms == 11
    assert report.test_results == []
    assert message_fragment in report.failure_message


def test_case_errors_invalid_submission_and_null_outcome_are_persisted(store):
    _engine, factory = store
    request = _request(
        cases=[
            {"name": "null", "args": [1], "kwargs": {}, "expected": None},
            {"name": "missing", "args": [], "kwargs": {"scale": 2}, "expected": 4},
        ]
    )
    report = _orchestrator(
        factory,
        FakeAdapter(
            CustomExecutionBatch(
                outcomes=[
                    _returned(1, None),
                    CustomExecutionOutcome(
                        case_index=2,
                        status="missing_function",
                        actual=None,
                        duration_ms=1,
                    ),
                ],
                duration_ms=5,
            )
        ),
    ).evaluate(request, now=NOW)

    assert report.status == "invalid_submission"
    assert report.total_tests == 2
    assert report.passed_tests == 1
    assert report.error_tests == 1
    assert report.test_results[0].status == "passed"
    assert report.test_results[0].actual_output is None
    assert report.test_results[1].status == "missing_function"
    assert report.test_results[1].actual_output is None


def test_unexpected_adapter_exception_is_safely_reported_with_elapsed_duration(store):
    _engine, factory = store

    def explode(_request):
        raise RuntimeError("private path /secret/token=abc")

    with pytest.raises(CustomEvaluationOrchestrationError) as raised:
        CustomEvaluationOrchestrator(
            factory,
            FakeAdapter(callback=explode),
            monotonic_clock=iter([10.0, 13.75]).__next__,
        ).evaluate(
            _request(), now=NOW
        )

    assert str(raised.value) == "Custom evaluation could not be completed."
    assert "secret" not in str(raised.value)
    saved = _row(factory, raised.value.evaluation_id)
    assert saved["status"] == "internal_error"
    assert saved["failure_message"] == "Evaluation could not be completed."
    assert saved["duration_ms"] == 3750
    assert saved["test_result_count"] == 0


def test_invalid_outcome_collection_rolls_back_results_then_marks_internal_error(store):
    _engine, factory = store
    adapter = FakeAdapter(
        CustomExecutionBatch(
            outcomes=[_returned(1, 4)],  # missing case index 2
            duration_ms=5,
        )
    )
    with pytest.raises(CustomEvaluationOrchestrationError) as raised:
        CustomEvaluationOrchestrator(
            factory,
            adapter,
            monotonic_clock=iter([20.0, 21.234]).__next__,
        ).evaluate(_request(), now=NOW)

    saved = _row(factory, raised.value.evaluation_id)
    assert saved["status"] == "internal_error"
    assert saved["total_tests"] == 0
    assert saved["success_rate"] is None
    assert saved["duration_ms"] == 1234
    assert saved["test_result_count"] == 0


def test_request_projection_failure_after_creation_records_elapsed_duration(
    store, monkeypatch
):
    _engine, factory = store
    adapter = FakeAdapter(
        CustomExecutionBatch(outcomes=[_returned(1, 4), _returned(2, None)], duration_ms=1)
    )

    def fail_projection(_prepared):
        raise RuntimeError("projection failed")

    monkeypatch.setattr(
        "backend.app.services.custom_evaluation_orchestrator._execution_request",
        fail_projection,
    )
    with pytest.raises(CustomEvaluationOrchestrationError) as raised:
        CustomEvaluationOrchestrator(
            factory,
            adapter,
            monotonic_clock=iter([30.0, 30.125]).__next__,
        ).evaluate(_request(), now=NOW)

    saved = _row(factory, raised.value.evaluation_id)
    assert saved["status"] == "internal_error"
    assert saved["duration_ms"] == 125
    assert adapter.request is None


def test_recovered_run_rejects_late_adapter_outcome_without_overwrite(store):
    _engine, factory = store
    lifecycle = CustomEvaluationService()
    holder = {}

    def recover_then_return(_request):
        with factory() as session:
            running = session.scalar(
                select(CustomEvaluation).where(CustomEvaluation.status == "running")
            )
            holder["evaluation_id"] = running.id
        with factory() as session:
            lifecycle.recover(session, now=NOW + timedelta(seconds=121))
        return CustomExecutionBatch(
            outcomes=[_returned(1, 4), _returned(2, None)], duration_ms=1
        )

    with pytest.raises(CustomEvaluationTransitionError):
        _orchestrator(factory, FakeAdapter(callback=recover_then_return), lifecycle).evaluate(
            _request(), now=NOW
        )

    saved = _row(factory, holder["evaluation_id"])
    assert saved["status"] == "interrupted"
    assert saved["total_tests"] == 0
    assert saved["success_rate"] is None
    assert saved["test_result_count"] == 0


def test_final_report_is_available_through_existing_read_only_report_api(store):
    _engine, factory = store
    report = _orchestrator(
        factory,
        FakeAdapter(
            CustomExecutionBatch(
                outcomes=[_returned(1, 4), _returned(2, None)], duration_ms=3
            )
        ),
    ).evaluate(_request(), now=NOW)
    app = create_app(store[0].url.render_as_string(hide_password=False), seed_data=False)

    with TestClient(app) as client:
        response = client.get(f"/api/custom-evaluations/{report.id}")

    assert response.status_code == 200
    body = response.json()
    assert body["kind"] == "custom"
    assert body["id"] == report.id
    assert body["source_code"] == SOURCE
    assert body["status"] == "completed"
    assert [result["case_index"] for result in body["test_results"]] == [1, 2]
    assert "execution_owner" not in body
    assert "lease_expires_at" not in body
