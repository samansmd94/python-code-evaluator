"""Opt-in runtime verification of the separate custom image with owned fixtures."""

import json
import os
from uuid import uuid4

import pytest

from backend.app.execution.docker_runner import DockerRunner
from backend.app.execution.protocol import WorkerResponse
from evaluator.comparator import compare_results

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_CUSTOM_DOCKER_INTEGRATION") != "1",
    reason="Requires the separately built custom execution test image",
)

SOURCE = """def target(a=2, b=3, *, scale=1):
    if a == "error":
        raise ValueError("fixture error")
    if a is None or isinstance(a, dict):
        return a
    return (a + b) * scale
"""


def test_custom_image_argument_and_result_contract():
    cases = [
        {"args": [4, 5], "kwargs": {}},
        {"args": [], "kwargs": {"a": 4, "b": 5}},
        {"args": [4], "kwargs": {"b": 5, "scale": 2}},
        {"args": [], "kwargs": {"scale": 2}},
        {"args": [], "kwargs": {}},
        {"args": [None], "kwargs": {}},
        {"args": [{"nested": [True, None, "café"]}], "kwargs": {}},
        {"args": [], "kwargs": {"unknown": 1}},
        {"args": ["error"], "kwargs": {}},
    ]
    runner = DockerRunner(image="python-code-evaluator-custom-execution:3.14.7-v3")
    runner._check_docker()
    name = "pce-run-" + uuid4().hex
    payload = json.dumps({
        "source_code": SOURCE,
        "function_name": "target",
        "test_cases": [dict(case_number=i, **case) for i, case in enumerate(cases, 1)],
    }, ensure_ascii=False, allow_nan=False).encode("utf-8")
    try:
        code, stdout, _ = runner._run_bounded(runner._container_command(name), payload, 30)
        assert code == 0
        results = WorkerResponse.model_validate_json(stdout).results
        assert [r.case_number for r in results] == list(range(1, 10))
        assert [r.status for r in results] == ["returned"] * 7 + ["runtime_error"] * 2
        assert [r.actual for r in results[:7]] == [
            9, 9, 18, 10, 5, None, {"nested": [True, None, "café"]}
        ]
        assert compare_results(results[0].actual, 9)
        assert not compare_results(results[0].actual, 10)
    finally:
        runner._remove_container(name)
