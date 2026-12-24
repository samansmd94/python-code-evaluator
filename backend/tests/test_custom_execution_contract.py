"""Compatibility contracts for a future custom execution integration.

These tests exercise existing validation, runner, protocol, and comparison
primitives. They do not add or claim a production custom execution path.
"""

import json

import pytest
from pydantic import ValidationError

from evaluator.comparator import compare_results

from backend.app.execution.docker_runner import (
    ContainerFailureError,
    ContainerTimedOutError,
    DockerRunner,
    ExecutionInfrastructureError,
)
from backend.app.execution.protocol import CaseExecution, CaseInput, WorkerResponse
from backend.app.schemas import CustomEvaluationCreate
from backend.app.services.custom_validation_service import prepare_custom_evaluation


SOURCE = """def target(value=1, *, label=None, **options):
    return value
"""


def _request_cases() -> list[dict]:
    return [
        {"name": "zero arguments", "args": [], "kwargs": {}, "expected": None},
        {
            "name": "positional and nested value",
            "args": [{"items": [1, True, "café"]}],
            "kwargs": {},
            "expected": {"items": [1, True, "café"]},
        },
        {
            "name": "keyword only and explicit null",
            "args": [],
            "kwargs": {"label": None},
            "expected": None,
        },
        {
            "name": "mixed and default parameter",
            "args": [3],
            "kwargs": {"label": "東京", "mode": {"enabled": False}},
            "expected": [3, "東京", {"enabled": False}],
        },
    ]


def _prepared():
    request = CustomEvaluationCreate(
        name="Argument contract",
        source_code=SOURCE,
        function_name="target",
        test_cases=_request_cases(),
    )
    return prepare_custom_evaluation(request)


def test_prepared_custom_cases_preserve_positional_keyword_and_json_values():
    prepared = _prepared()

    assert prepared.test_cases_snapshot == _request_cases()
    assert prepared.test_cases_snapshot[0]["args"] == []
    assert prepared.test_cases_snapshot[0]["kwargs"] == {}
    assert prepared.test_cases_snapshot[0]["expected"] is None
    assert prepared.test_cases_snapshot[2]["kwargs"] == {"label": None}
    assert prepared.test_cases_snapshot[3]["args"] == [3]
    assert prepared.test_cases_snapshot[3]["kwargs"]["mode"] == {"enabled": False}


@pytest.mark.parametrize(
    "case",
    [
        {"name": "tuple args", "args": (1,), "expected": 1},
        {"name": "list kwargs", "kwargs": [["label", "x"]], "expected": 1},
        {"name": "unexpected", "args": [], "expected": 1, "shell": True},
    ],
)
def test_custom_case_schema_rejects_invalid_argument_representations(case):
    with pytest.raises(ValidationError):
        CustomEvaluationCreate(
            name="Invalid arguments",
            source_code=SOURCE,
            function_name="target",
            test_cases=[case],
        )


def test_existing_runner_protocol_supports_official_positionals_only():
    official = CaseInput(case_number=1, input_data=[2, {"enabled": True}])
    assert official.model_dump() == {
        "case_number": 1,
        "input_data": [2, {"enabled": True}],
    }

    # Do not silently drop custom keyword arguments: the current strict official
    # protocol deliberately rejects them until a separately reviewed extension.
    with pytest.raises(ValidationError):
        CaseInput.model_validate(
            {"case_number": 1, "input_data": [], "kwargs": {"label": "x"}}
        )


def test_mocked_official_runner_payload_excludes_expected_values(monkeypatch):
    runner = DockerRunner()
    captured = {}
    monkeypatch.setattr(runner, "_check_docker", lambda: None)

    def fake_run(_command, payload, _timeout):
        captured.update(json.loads(payload))
        return (
            0,
            b'{"results":[{"case_number":1,"status":"returned",'
            b'"actual":null,"duration_ms":1}]}',
            b"",
        )

    monkeypatch.setattr(runner, "_run_bounded", fake_run)
    monkeypatch.setattr(runner, "_remove_container", lambda _name: None)

    result = runner.execute(
        SOURCE,
        "target",
        [CaseInput(case_number=1, input_data=[])],
    )

    assert result[0].status == "returned"
    assert result[0].actual is None
    assert captured["test_cases"] == [{"case_number": 1, "input_data": []}]
    assert "expected" not in captured
    assert "expected_output" not in captured
    assert "comparison" not in captured


def test_result_protocol_distinguishes_returned_null_from_unavailable_actual():
    returned_null = CaseExecution(
        case_number=1, status="returned", actual=None, duration_ms=2
    )
    unavailable = CaseExecution(
        case_number=1, status="runtime_error", actual=None, duration_ms=2
    )
    assert returned_null.actual is None and returned_null.status == "returned"
    assert unavailable.actual is None and unavailable.status == "runtime_error"
    assert compare_results(returned_null.actual, None)
    assert not compare_results(4, None)


def test_result_comparison_preserves_exact_and_numeric_tolerance_semantics():
    assert compare_results({"values": [1.0, 2.0]}, {"values": [1, 2]})
    assert not compare_results(1.0, 1.01)
    assert compare_results(1.0, 1.01, tolerance=0.02)
    assert not compare_results(True, 1, tolerance=1.0)


def test_per_case_errors_and_whole_run_failures_remain_distinct():
    per_case = CaseExecution(
        case_number=1, status="timeout", actual=None, duration_ms=2000
    )
    assert per_case.status == "timeout"
    assert isinstance(ContainerTimedOutError(), ExecutionInfrastructureError)
    assert not isinstance(ContainerTimedOutError(), type(per_case))


def test_worker_response_shape_and_runner_completeness_are_separate_checks():
    valid = WorkerResponse.model_validate_json(
        b'{"results":[{"case_number":1,"status":"returned",'
        b'"actual":null,"duration_ms":0}]}'
    )
    assert valid.results[0].actual is None

    incomplete = WorkerResponse.model_validate_json(b'{"results":[]}')
    with pytest.raises(ContainerFailureError):
        DockerRunner._validate_results(
            incomplete.results, [CaseInput(case_number=1, input_data=[])]
        )
    with pytest.raises(ValidationError):
        WorkerResponse.model_validate_json(
            b'{"results":[],"expected_values":[1]}'
        )
