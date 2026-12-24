"""Supervise the local development servers on macOS and Linux."""

import argparse
import glob
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
PRINT_LOCK = threading.Lock()


def log(message):
    with PRINT_LOCK:
        print(message, flush=True)


def version(command, env):
    try:
        result = subprocess.run(
            [command, "--version"], cwd=ROOT, env=env, capture_output=True,
            text=True, timeout=10, check=True,
        )
        return result.stdout.strip().removeprefix("v")
    except (OSError, subprocess.SubprocessError):
        return None


def executable_candidates(name, extra):
    found = shutil.which(name)
    paths = ([found] if found else []) + list(extra)
    return list(dict.fromkeys(str(path) for path in paths if path and os.access(path, os.X_OK)))


def select_runtime(name, required, candidates, env):
    for candidate in candidates:
        if version(candidate, env) == required:
            return candidate
    raise RuntimeError(
        f"{name} {required} is required. Install or select that version and ensure it is on PATH."
    )


def development_environment():
    required_python = (ROOT / ".python-version").read_text().strip()
    if ".".join(map(str, sys.version_info[:3])) != required_python:
        raise RuntimeError(f".venv must use Python {required_python}; see README.md for setup.")
    for module in ("uvicorn", "fastapi", "sqlalchemy", "alembic"):
        if importlib.util.find_spec(module) is None:
            raise RuntimeError(f"Missing Python dependency {module}. Install the documented requirements in .venv.")
    if not (FRONTEND / "node_modules" / "vite" / "bin" / "vite.js").is_file():
        raise RuntimeError("Frontend dependencies are missing. Run pnpm install --frozen-lockfile in frontend/.")

    package = json.loads((FRONTEND / "package.json").read_text())
    node_version = (ROOT / ".nvmrc").read_text().strip()
    manager = package["packageManager"].split("@")
    if len(manager) != 2 or manager[0] != "pnpm":
        raise RuntimeError("frontend/package.json must pin pnpm in packageManager.")
    if package.get("engines", {}).get("node", node_version) != node_version:
        raise RuntimeError(".nvmrc and frontend/package.json specify different Node.js versions.")

    env = os.environ.copy()
    # Do not let Corepack fetch a package manager during startup.
    env["COREPACK_ENABLE_NETWORK"] = "0"
    node = select_runtime("Node.js", node_version, executable_candidates(
        "node", ["/opt/homebrew/bin/node", "/usr/local/bin/node"]
    ), env)
    env["PATH"] = str(Path(node).parent) + os.pathsep + env.get("PATH", "")
    fallback = sorted(glob.glob(str(Path.home() / ".cache/codex-runtimes/*/dependencies/bin/fallback/pnpm")))
    pnpm = select_runtime("pnpm", manager[1], executable_candidates(
        "pnpm", ["/opt/homebrew/bin/pnpm", "/usr/local/bin/pnpm", *fallback]
    ), env)
    return pnpm, env


def check_ports(ports):
    for port in ports:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                sock.bind(("127.0.0.1", port))
            except OSError as error:
                raise RuntimeError(
                    f"127.0.0.1:{port} is unavailable. Stop the process using it yourself or free the port, then retry."
                ) from error


def forward_logs(name, stream, intentional_stop):
    with stream:
        for line in stream:
            if intentional_stop.is_set() and re.fullmatch(
                r"\[ELIFECYCLE\] Command failed(?: with exit code (?:130|143))?\.", line.strip()
            ):
                continue
            log(f"[{name}] {line.rstrip()}")


def stop_services(processes):
    # Each child starts a new session, so only launcher-owned groups are signalled.
    for process in processes:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        for process in processes:
            process.poll()
        if not any(group_exists(process.pid) for process in processes):
            break
        time.sleep(0.1)
    # A reloader's descendants may outlive its parent.
    for process in processes:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()


def group_exists(pid):
    try:
        os.killpg(pid, 0)
        return True
    except ProcessLookupError:
        return False


def ready(url, expected):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=1) as response:
            return response.status == 200 and expected in response.read(65536)
    except (OSError, urllib.error.URLError):
        return False


def run_services(services, env, open_browser=False, timeout=45):
    """Run (name, command, cwd, readiness URL, expected bytes) entries."""
    processes = []
    readers = []
    stopping = False
    intentional_stop = threading.Event()

    def request_stop(_signum, _frame):
        nonlocal stopping
        stopping = True
        intentional_stop.set()

    previous = {sig: signal.signal(sig, request_stop) for sig in (signal.SIGINT, signal.SIGTERM)}
    try:
        for name, command, cwd, _, _ in services:
            if stopping:
                return 130
            process = subprocess.Popen(
                command, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                errors="replace", bufsize=1, start_new_session=True,
            )
            processes.append(process)
            reader = threading.Thread(target=forward_logs, args=(name, process.stdout, intentional_stop), daemon=True)
            reader.start()
            readers.append(reader)

        deadline = time.monotonic() + timeout
        announced = False
        while not stopping:
            for service, process in zip(services, processes):
                if process.poll() is not None:
                    raise RuntimeError(f"{service[0]} exited with code {process.returncode}.")
            if not announced:
                if all(ready(url, expected) for _, _, _, url, expected in services):
                    announced = True
                    log("Ready: http://127.0.0.1:5173  |  API: http://127.0.0.1:8000/docs")
                    log("Press Ctrl+C to stop both services.")
                    if open_browser:
                        webbrowser.open("http://127.0.0.1:5173")
                elif time.monotonic() >= deadline:
                    raise RuntimeError("Services did not become ready in time. Check the logs above.")
            time.sleep(0.2)
        return 0
    finally:
        if processes:
            log("Stopping managed development services...")
            stop_services(processes)
        for reader in readers:
            reader.join(timeout=1)
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def build_services(pnpm, backend_port=8000, frontend_port=5173):
    return [
        ("backend", [sys.executable, "-m", "uvicorn", "backend.app.main:app",
                     "--reload", "--host", "127.0.0.1", "--port", str(backend_port)],
         ROOT, f"http://127.0.0.1:{backend_port}/health", b'"status":"ok"'),
        ("frontend", [pnpm, "--config.verify-deps-before-run=false",
                      "--config.manage-package-manager-versions=false",
                      "run", "dev", "--host", "127.0.0.1",
                      "--port", str(frontend_port), "--strictPort"],
         FRONTEND, f"http://127.0.0.1:{frontend_port}/", b'id="root"'),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--open", action="store_true", help="open the app after startup")
    args = parser.parse_args()
    try:
        pnpm, env = development_environment()
        check_ports((8000, 5173))
        return run_services(build_services(pnpm), env, args.open)
    except (OSError, RuntimeError, ValueError, KeyError) as error:
        print(f"Startup failed: {error}", file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
