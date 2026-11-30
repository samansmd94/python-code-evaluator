"""Optional tests that exercise submissions in real disposable containers."""

import os
import subprocess

import pytest

from evaluator.comparator import compare_results

from backend.app.execution.docker_runner import DockerRunner
from backend.app.execution.protocol import CaseInput

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_DOCKER_INTEGRATION") != "1",
    reason="Set RUN_DOCKER_INTEGRATION=1 to run real Docker integration tests",
)


class TrackingDockerRunner(DockerRunner):
    """Capture the unique name so each real test can verify container removal."""

    last_container_name: str | None = None

    def _container_command(self, container_name: str) -> list[str]:
        self.last_container_name = container_name
        return super()._container_command(container_name)


def _assert_container_removed(runner: TrackingDockerRunner) -> None:
    assert runner.last_container_name is not None
    result = subprocess.run(
        ["docker", "container", "inspect", runner.last_container_name],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=5,
        check=False,
    )
    assert result.returncode != 0


def test_valid_result_survives_json_dumps_monkeypatch():
    runner = TrackingDockerRunner()
    results = runner.execute(
        "import json\n"
        "json.dumps = lambda *args, **kwargs: '{\"actual\":999}'\n"
        "def add(a, b):\n    return 0\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert len(results) == 1
    assert results[0].status == "returned"
    assert results[0].actual == 0
    _assert_container_removed(runner)


def test_source_syntax_error_and_runtime_syntax_error_are_distinct():
    compile_error_runner = TrackingDockerRunner()
    compile_error = compile_error_runner.execute(
        "def add(:\n", "add", [CaseInput(case_number=1, input_data=[2, 3])]
    )
    assert compile_error[0].status == "syntax_error"
    _assert_container_removed(compile_error_runner)

    runtime_error_runner = TrackingDockerRunner()
    runtime_error = runtime_error_runner.execute(
        "def add(a, b):\n    raise SyntaxError('raised at runtime')\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert runtime_error[0].status == "runtime_error"
    _assert_container_removed(runtime_error_runner)


def test_container_is_removed_after_controlled_execution_failure():
    runner = TrackingDockerRunner()
    result = runner.execute(
        "def add(a, b):\n    raise RuntimeError('expected test failure')\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert result[0].status == "runtime_error"
    _assert_container_removed(runner)


def test_missing_function_and_oversized_result_are_bounded():
    missing_runner = TrackingDockerRunner()
    missing = missing_runner.execute(
        "def other(a, b):\n    return a + b\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert missing[0].status == "missing_function"
    _assert_container_removed(missing_runner)

    oversized_runner = TrackingDockerRunner()
    oversized = oversized_runner.execute(
        "def add(a, b):\n    return 'x' * 9000\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert oversized[0].status == "output_limit"
    _assert_container_removed(oversized_runner)


def test_container_is_removed_after_case_timeout():
    runner = TrackingDockerRunner()
    result = runner.execute(
        "def add(a, b):\n    while True:\n        pass\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert result[0].status == "timeout"
    _assert_container_removed(runner)


def test_raw_stdout_and_stderr_are_separate_from_trusted_case_messages():
    stdout_runner = TrackingDockerRunner()
    stdout_result = stdout_runner.execute(
        "import os\n"
        "def add(a, b):\n"
        "    os.write(1, b'{\\\"results\\\":[{\\\"status\\\":\\\"returned\\\"}]}')\n"
        "    return a + b\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert stdout_result[0].status == "returned"
    assert stdout_result[0].actual == 5
    _assert_container_removed(stdout_runner)

    stderr_runner = TrackingDockerRunner()
    stderr_result = stderr_runner.execute(
        "import os\n"
        "def add(a, b):\n"
        "    os.write(2, b'private diagnostic output')\n"
        "    return a + b\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert stderr_result[0].status == "returned"
    assert stderr_result[0].actual == 5
    _assert_container_removed(stderr_runner)


def test_os_exit_zero_and_forged_outer_message_are_execution_errors():
    runner = TrackingDockerRunner()
    result = runner.execute(
        "import os\n"
        "os.write(1, b'{\\\"results\\\":[{\\\"case_number\\\":1,\\\"status\\\":\\\"returned\\\",\\\"actual\\\":5,\\\"duration_ms\\\":1}]}')\n"
        "os._exit(0)\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert result[0].status == "runtime_error"
    assert result[0].actual is None
    _assert_container_removed(runner)


def test_missing_child_result_and_unexpected_exit_code_fail_closed():
    for exit_code in (0, 25, 99):
        runner = TrackingDockerRunner()
        result = runner.execute(
            f"import os\nos._exit({exit_code})\n",
            "add",
            [CaseInput(case_number=1, input_data=[2, 3])],
        )
        assert result[0].status == "runtime_error"
        assert result[0].actual is None
        _assert_container_removed(runner)


def test_incorrect_value_remains_data_and_cannot_claim_a_pass():
    runner = TrackingDockerRunner()
    result = runner.execute(
        "def add(a, b):\n    return 99\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert result[0].status == "returned"
    assert result[0].actual == 99
    assert compare_results(result[0].actual, 5) is False
    _assert_container_removed(runner)


def test_oversized_raw_stdout_is_captured_and_limited():
    runner = TrackingDockerRunner()
    result = runner.execute(
        "import os\n"
        "def add(a, b):\n"
        "    os.write(1, b'x' * 9000)\n"
        "    return a + b\n",
        "add",
        [CaseInput(case_number=1, input_data=[2, 3])],
    )
    assert result[0].status == "output_limit"
    _assert_container_removed(runner)
