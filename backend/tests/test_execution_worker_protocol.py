"""Unit tests for the fixed image's trusted per-case protocol parser."""

import importlib.util
from pathlib import Path


WORKER_PATH = Path(__file__).resolve().parents[1] / "execution_image" / "worker.py"
SPEC = importlib.util.spec_from_file_location("execution_image_worker", WORKER_PATH)
assert SPEC is not None and SPEC.loader is not None
worker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(worker)


def test_valid_adapter_message_preserves_only_case_result_data():
    outcome = worker._parse_case_message(
        b'{"status":"returned","actual":5,"duration_ms":3}', 1.0
    )
    assert outcome == {"status": "returned", "actual": 5, "duration_ms": 3}


def test_malformed_missing_extra_and_duplicate_adapter_messages_fail_closed():
    messages = [
        b"",
        b"not-json",
        b'{"status":"returned","duration_ms":1}',
        b'{"status":"returned","actual":5,"duration_ms":1,"case_number":1}',
        b'{"status":"returned","actual":5,"actual":6,"duration_ms":1}',
        b'{"status":[],"actual":5,"duration_ms":1}',
        b'{"status":"returned","actual":5,"duration_ms":true}',
    ]
    for message in messages:
        outcome = worker._parse_case_message(message, 1.0)
        assert outcome["status"] == "runtime_error"
        assert outcome["actual"] is None


def test_expected_child_exit_code_is_required_even_with_json_output():
    normal = worker._classify_execution_child(worker.CASE_EXIT_RESULT_READY, b"5", 4)
    early_exit = worker._classify_execution_child(0, b"5", 4)
    unexpected_exit = worker._classify_execution_child(99, b"5", 4)

    assert normal == {"status": "returned", "actual": 5, "duration_ms": 4}
    assert early_exit["status"] == "runtime_error"
    assert unexpected_exit["status"] == "runtime_error"


def test_missing_malformed_and_oversized_execution_values_fail_closed():
    assert worker._classify_execution_child(
        worker.CASE_EXIT_RESULT_READY, b"", 2
    )["status"] == "runtime_error"
    assert worker._classify_execution_child(
        worker.CASE_EXIT_RESULT_READY, b"{bad", 2
    )["status"] == "runtime_error"
    assert worker._classify_execution_child(
        worker.CASE_EXIT_RESULT_READY,
        b'"x"' + b" " * worker.MAX_CASE_RESULT_BYTES,
        2,
    )["status"] == "output_limit"


def test_execution_error_exit_codes_keep_the_existing_case_statuses():
    assert worker._classify_execution_child(
        worker.CASE_EXIT_SYNTAX_ERROR, b"", 1
    )["status"] == "syntax_error"
    assert worker._classify_execution_child(
        worker.CASE_EXIT_MISSING_FUNCTION, b"", 1
    )["status"] == "missing_function"
