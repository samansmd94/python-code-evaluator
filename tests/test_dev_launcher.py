"""Checks for the development launcher without starting application services."""

from unittest.mock import Mock
from io import StringIO
from threading import Event

import pytest

from scripts import dev_launcher as launcher


def test_select_runtime_requires_pinned_version(monkeypatch):
    monkeypatch.setattr(launcher, "version", lambda path, _env: {"old": "1", "good": "2"}[path])
    assert launcher.select_runtime("Node.js", "2", ["old", "good"], {}) == "good"
    with pytest.raises(RuntimeError, match="Node.js 2"):
        launcher.select_runtime("Node.js", "2", ["old"], {})


def test_missing_frontend_dependencies_are_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(launcher, "FRONTEND", tmp_path)
    with pytest.raises(RuntimeError, match="Frontend dependencies are missing"):
        launcher.development_environment()


def test_occupied_port_is_reported(monkeypatch):
    sock = Mock()
    sock.__enter__ = Mock(return_value=sock)
    sock.__exit__ = Mock(return_value=False)
    sock.bind.side_effect = OSError("address in use")
    monkeypatch.setattr(launcher.socket, "socket", lambda *_args: sock)
    with pytest.raises(RuntimeError, match="127.0.0.1:8000"):
        launcher.check_ports([8000])


def test_spawn_failure_cleans_up_only_started_processes(monkeypatch):
    process = Mock(stdout=None)
    popen = Mock(side_effect=[process, OSError("cannot start")])
    stop = Mock()
    monkeypatch.setattr(launcher.subprocess, "Popen", popen)
    monkeypatch.setattr(launcher, "stop_services", stop)
    monkeypatch.setattr(launcher.threading, "Thread", Mock())
    services = [("one", ["one"], ".", "", b""), ("two", ["two"], ".", "", b"")]
    with pytest.raises(OSError, match="cannot start"):
        launcher.run_services(services, {})
    stop.assert_called_once_with([process])


def test_shutdown_filters_only_expected_pnpm_message(capsys):
    stop = Event()
    stream = "[ELIFECYCLE] Command failed with exit code 143.\nreal error\n"
    launcher.forward_logs("frontend", StringIO(stream), stop)
    assert "[ELIFECYCLE]" in capsys.readouterr().out
    stop.set()
    launcher.forward_logs("frontend", StringIO(stream), stop)
    output = capsys.readouterr().out
    assert "[ELIFECYCLE]" not in output
    assert "real error" in output
