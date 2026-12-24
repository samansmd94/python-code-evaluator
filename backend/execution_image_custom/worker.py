"""Container supervisor with a separate per-case process for submitted code."""

import contextlib
import ctypes
import io
import json
import os
import resource
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

MAX_INPUT_BYTES = 1024 * 1024
MAX_SOURCE_BYTES = 32 * 1024
MAX_CASES = 50
MAX_CASE_INPUT_BYTES = 64 * 1024
MAX_CASE_STDIO_BYTES = 8 * 1024
MAX_CASE_RESULT_BYTES = 8 * 1024
CASE_TIMEOUT_SECONDS = 2.0
CASE_EXIT_SYNTAX_ERROR = 20
CASE_EXIT_RUNTIME_ERROR = 21
CASE_EXIT_OUTPUT_LIMIT = 22
CASE_EXIT_MISSING_FUNCTION = 23
CASE_EXIT_RESULT_INVALID = 24
CASE_EXIT_RESULT_READY = 25
SAFE_ENVIRONMENT = {
    "HOME": "/tmp",
    "PATH": "/usr/local/bin:/usr/bin:/bin",
    "PYTHONDONTWRITEBYTECODE": "1",
    "PYTHONUNBUFFERED": "1",
}
_trusted_json_dumps = json.dumps
CHILD_ADAPTER_TIMEOUT_SECONDS = CASE_TIMEOUT_SECONDS + 1.0
MAX_CASE_PROTOCOL_BYTES = MAX_CASE_RESULT_BYTES + 512
MAX_WORKER_RESPONSE_BYTES = MAX_CASES * (MAX_CASE_PROTOCOL_BYTES + 64) + 128
CASE_ERROR_STATUSES = {
    CASE_EXIT_SYNTAX_ERROR: "syntax_error",
    CASE_EXIT_RUNTIME_ERROR: "runtime_error",
    CASE_EXIT_OUTPUT_LIMIT: "output_limit",
    CASE_EXIT_MISSING_FUNCTION: "missing_function",
    CASE_EXIT_RESULT_INVALID: "runtime_error",
}


class OutputLimitReached(Exception):
    """Raised when submitted code writes beyond its stream limit."""


class BoundedTextWriter(io.TextIOBase):
    """Discard captured text after a fixed UTF-8 byte budget."""

    def __init__(self, limit):
        self.limit = limit
        self.byte_count = 0

    def write(self, value):
        size = len(value.encode("utf-8", errors="replace"))
        if self.byte_count + size > self.limit:
            raise OutputLimitReached
        self.byte_count += size
        return len(value)

    def flush(self):
        return None


def _set_child_limits():
    resource.setrlimit(resource.RLIMIT_CPU, (2, 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_CASE_STDIO_BYTES, MAX_CASE_STDIO_BYTES))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))


def _kill_process_group(process):
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except OSError:
        process.kill()


def _reject_json_constant(value):
    raise ValueError("Non-standard JSON constant")


def _disable_process_inspection():
    """Prevent same-UID descendants from opening trusted parent file descriptors."""
    # The container image is Linux-only. A non-dumpable process cannot have its
    # /proc/<pid>/fd entries opened by an untrusted same-UID child.
    libc = ctypes.CDLL(None, use_errno=True)
    if libc.prctl(4, 0, 0, 0, 0) != 0:  # PR_SET_DUMPABLE = 4
        error_number = ctypes.get_errno()
        raise OSError(error_number, "Could not protect the trusted worker process")


def _valid_case_input(value):
    return (
        isinstance(value, dict)
        and set(value) == {"args", "kwargs"}
        and isinstance(value["args"], list)
        and isinstance(value["kwargs"], dict)
        and all(isinstance(key, str) for key in value["kwargs"])
    )


def _call_submission(source, function_name, input_data):
    """Ask a trusted adapter to run one isolated test and validate its message."""
    payload = json.dumps(input_data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    with tempfile.TemporaryDirectory(dir="/tmp") as case_dir:
        source_path = Path(case_dir) / "submission.py"
        source_path.write_text(source, encoding="utf-8")
        source_path.chmod(0o444)
        adapter_stderr_path = Path(case_dir) / "adapter.stderr"
        started = time.monotonic()
        # TemporaryFile is unlinked immediately on Linux, so a same-UID
        # submission cannot find the trusted adapter's result stream by path.
        with tempfile.TemporaryFile(mode="w+b") as protocol_file, adapter_stderr_path.open("w+b") as stderr_file:
            process = subprocess.Popen(
                [sys.executable, "-I", __file__, "call", source_path, function_name],
                stdin=subprocess.PIPE,
                stdout=protocol_file,
                stderr=stderr_file,
                cwd=case_dir,
                env=SAFE_ENVIRONMENT,
                start_new_session=True,
            )
            try:
                process.communicate(payload, timeout=CHILD_ADAPTER_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                _kill_process_group(process)
                process.wait()
                return _case_outcome("timeout", None, started)
            finally:
                _kill_process_group(process)

            if process.returncode != 0:
                return _case_outcome("runtime_error", None, started)
            protocol_file.flush()
            protocol_file.seek(0)
            protocol = protocol_file.read(MAX_WORKER_RESPONSE_BYTES + 1)
            if len(protocol) > MAX_WORKER_RESPONSE_BYTES:
                return _case_outcome("runtime_error", None, started)
            return _parse_case_message(protocol, started)


def _case_outcome(status, actual, started):
    """Build one bounded result after a trusted adapter or worker timeout."""
    return {
        "status": status,
        "actual": actual,
        "duration_ms": max(0, int((time.monotonic() - started) * 1000)),
    }


def _parse_case_message(message, started):
    """Accept only a complete adapter-owned result with the expected shape."""
    try:
        response = json.loads(
            message,
            parse_constant=_reject_json_constant,
            object_pairs_hook=_unique_object_pairs,
        )
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError, TypeError):
        return _case_outcome("runtime_error", None, started)
    if (
        not isinstance(response, dict)
        or set(response) != {"status", "actual", "duration_ms"}
        or not isinstance(response["status"], str)
        or response["status"] not in {*CASE_ERROR_STATUSES.values(), "returned", "timeout"}
        or not isinstance(response["duration_ms"], int)
        or isinstance(response["duration_ms"], bool)
        or response["duration_ms"] < 0
    ):
        return _case_outcome("runtime_error", None, started)
    if response["status"] != "returned" and response["actual"] is not None:
        return _case_outcome("runtime_error", None, started)
    return {
        "status": response["status"],
        "actual": response["actual"],
        "duration_ms": response["duration_ms"],
    }


def _unique_object_pairs(pairs):
    """Reject duplicate keys so JSON parser last-write-wins cannot hide fields."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate result key")
        result[key] = value
    return result


def _trusted_call_mode(source_path, function_name):
    """Supervise source execution and emit an adapter-owned case envelope."""
    _disable_process_inspection()
    try:
        case_input = json.loads(
            sys.stdin.buffer.read(MAX_CASE_INPUT_BYTES + 1),
            parse_constant=_reject_json_constant,
        )
        if not _valid_case_input(case_input):
            raise ValueError
        if len(json.dumps(case_input, allow_nan=False).encode("utf-8")) > MAX_CASE_INPUT_BYTES:
            raise ValueError
    except Exception:
        outcome = {"status": "runtime_error", "actual": None, "duration_ms": 0}
    else:
        outcome = _execute_untrusted_case(source_path, function_name, case_input)

    serialized = _trusted_json_dumps(outcome, ensure_ascii=False, allow_nan=False)
    sys.stdout.write(serialized)


def _execute_untrusted_case(source_path, function_name, case_input):
    """Run one untrusted interpreter while keeping its streams off the adapter."""
    with tempfile.TemporaryDirectory(dir="/tmp") as case_dir:
        stdout_path = Path(case_dir) / "user.stdout"
        stderr_path = Path(case_dir) / "user.stderr"
        result_path = Path(case_dir) / "actual.json"
        payload = json.dumps(case_input, ensure_ascii=False, allow_nan=False).encode("utf-8")
        started = time.monotonic()
        with (
            stdout_path.open("w+b") as stdout_file,
            stderr_path.open("w+b") as stderr_file,
            result_path.open("w+b") as result_file,
        ):
            process = subprocess.Popen(
                [
                    sys.executable,
                    "-I",
                    __file__,
                    "execute",
                    source_path,
                    function_name,
                    stdout_path,
                    stderr_path,
                ],
                stdin=subprocess.PIPE,
                # The child writes only the raw return value here. Its ordinary
                # stdout/stderr descriptors are redirected to separate files
                # before submitted code starts.
                stdout=result_file,
                stderr=stderr_file,
                cwd=case_dir,
                env=SAFE_ENVIRONMENT,
                start_new_session=True,
                preexec_fn=_set_child_limits,
                close_fds=True,
            )
            try:
                process.communicate(payload, timeout=CASE_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                _kill_process_group(process)
                process.wait()
                return _case_outcome("timeout", None, started)
            finally:
                _kill_process_group(process)

            stdout_file.flush()
            stderr_file.flush()
            result_file.flush()
            duration_ms = max(0, int((time.monotonic() - started) * 1000))
            if (
                stdout_path.stat().st_size >= MAX_CASE_STDIO_BYTES
                or stderr_path.stat().st_size >= MAX_CASE_STDIO_BYTES
            ):
                return {"status": "output_limit", "actual": None, "duration_ms": duration_ms}

            result_file.seek(0)
            output = result_file.read(MAX_CASE_RESULT_BYTES + 1)
            return _classify_execution_child(process.returncode, output, duration_ms)


def _classify_execution_child(return_code, output, duration_ms):
    """Convert an execution child exit and data message to a case outcome."""
    if return_code in CASE_ERROR_STATUSES:
        return {"status": CASE_ERROR_STATUSES[return_code], "actual": None, "duration_ms": duration_ms}
    if return_code != CASE_EXIT_RESULT_READY:
        return {"status": "runtime_error", "actual": None, "duration_ms": duration_ms}
    if len(output) > MAX_CASE_RESULT_BYTES:
        return {"status": "output_limit", "actual": None, "duration_ms": duration_ms}
    try:
        actual = json.loads(
            output,
            parse_constant=_reject_json_constant,
            object_pairs_hook=_unique_object_pairs,
        )
    except (json.JSONDecodeError, UnicodeDecodeError, ValueError):
        return {"status": "runtime_error", "actual": None, "duration_ms": duration_ms}
    return {"status": "returned", "actual": actual, "duration_ms": duration_ms}


def _execute_mode(source_path, function_name):
    """Execute the source in an untrusted process and emit only a value payload."""
    try:
        case_input = json.loads(sys.stdin.buffer.read(MAX_CASE_INPUT_BYTES + 1))
        if not _valid_case_input(case_input):
            raise ValueError
        source = Path(source_path).read_text(encoding="utf-8")
        if len(source.encode("utf-8")) > MAX_SOURCE_BYTES:
            raise ValueError
    except Exception:
        raise SystemExit(CASE_EXIT_RUNTIME_ERROR)

    try:
        code = compile(source, "<submission>", "exec")
    except SyntaxError:
        raise SystemExit(CASE_EXIT_SYNTAX_ERROR)

    # Keep trusted references local before submitted code runs. Result status and
    # the outer worker response are built by the separate supervisor process.
    serialize_result = json.dumps
    result_fd = os.dup(sys.stdout.fileno())
    stdout_path, stderr_path = sys.argv[4:6]
    user_stdout_fd = os.open(stdout_path, os.O_WRONLY | os.O_TRUNC)
    user_stderr_fd = os.open(stderr_path, os.O_WRONLY | os.O_TRUNC)
    os.dup2(user_stdout_fd, 1)
    os.dup2(user_stderr_fd, 2)
    os.close(user_stdout_fd)
    os.close(user_stderr_fd)
    captured_stdout = BoundedTextWriter(MAX_CASE_STDIO_BYTES)
    captured_stderr = BoundedTextWriter(MAX_CASE_STDIO_BYTES)
    case_exit_status = None
    try:
        with contextlib.redirect_stdout(captured_stdout), contextlib.redirect_stderr(captured_stderr):
            namespace = {"__name__": "_submitted_solution"}
            try:
                exec(code, namespace)
            except OutputLimitReached:
                case_exit_status = CASE_EXIT_OUTPUT_LIMIT
            except BaseException:
                case_exit_status = CASE_EXIT_RUNTIME_ERROR

            if case_exit_status is None:
                function = namespace.get(function_name)
                if not callable(function):
                    case_exit_status = CASE_EXIT_MISSING_FUNCTION
                    actual = None
                else:
                    try:
                        actual = function(*case_input["args"], **case_input["kwargs"])
                    except OutputLimitReached:
                        case_exit_status = CASE_EXIT_OUTPUT_LIMIT
                    except BaseException:
                        case_exit_status = CASE_EXIT_RUNTIME_ERROR

    except BaseException:
        raise SystemExit(CASE_EXIT_RUNTIME_ERROR)

    if case_exit_status is not None:
        raise SystemExit(case_exit_status)

    try:
        serialized = serialize_result(actual, ensure_ascii=False, allow_nan=False)
        output = serialized.encode("utf-8")
    except Exception:
        raise SystemExit(CASE_EXIT_RESULT_INVALID)
    if len(output) > MAX_CASE_RESULT_BYTES:
        raise SystemExit(CASE_EXIT_OUTPUT_LIMIT)
    os.write(result_fd, output)
    os.close(result_fd)
    raise SystemExit(CASE_EXIT_RESULT_READY)


def main():
    _disable_process_inspection()
    if len(sys.argv) == 4 and sys.argv[1] == "call":
        _trusted_call_mode(sys.argv[2], sys.argv[3])
        return
    if len(sys.argv) == 6 and sys.argv[1] == "execute":
        _execute_mode(sys.argv[2], sys.argv[3])
        return

    raw_payload = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
    if len(raw_payload) > MAX_INPUT_BYTES:
        raise SystemExit(2)
    payload = json.loads(raw_payload)
    source = payload.get("source_code")
    function_name = payload.get("function_name")
    cases = payload.get("test_cases")
    if (
        not isinstance(source, str)
        or len(source.encode("utf-8")) > MAX_SOURCE_BYTES
        or not isinstance(function_name, str)
        or not function_name.isidentifier()
        or not isinstance(cases, list)
        or not cases
        or len(cases) > MAX_CASES
    ):
        raise SystemExit(2)

    results = []
    for case in cases:
        case_number = case.get("case_number")
        case_input = {"args": case.get("args"), "kwargs": case.get("kwargs")}
        if type(case_number) is not int or case_number < 1 or not _valid_case_input(case_input):
            raise SystemExit(2)
        outcome = _call_submission(source, function_name, case_input)
        outcome["case_number"] = case_number
        results.append(outcome)

    sys.stdout.write(_trusted_json_dumps({"results": results}, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
