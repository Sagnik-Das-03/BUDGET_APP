"""The background keeper (scripts/autostart.bat): the real app in its own folder,
stopped from outside, comes back by itself; stopped on purpose, it stays off."""
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(os.name != "nt", reason="the keeper is started by Windows at login")


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def answers(port: int) -> bool:
    try:
        return urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=1).status == 200
    except OSError:
        return False


def wait_for(check, seconds: float) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.3)
    return False


def test_it_comes_back_by_itself_and_stops_on_purpose(tmp_path):
    port = free_port()
    env = {**os.environ, "BUDGET_TRACKER_HOME": str(tmp_path), "APP_PORT": str(port), "SHARE_ON_WIFI": "false",
           "LITE_LLM_MODELS_DIR": str(tmp_path), "GOOGLE_SERVICE_ACCOUNT_KEY_PATH": "", "VIEWER_MANIFEST_SPREADSHEET_ID": ""}
    from app.core.keeper import hidden
    # Started the way login starts it: no window, no console to close.
    keeper = subprocess.Popen(hidden([sys.executable, "-m", "app.core.keeper"]), cwd=BACKEND, env=env)
    logs = tmp_path / "data" / "logs"

    class log:  # today's keeper file, read across midnight too
        @staticmethod
        def read_text():
            return "".join(f.read_text() for f in sorted(logs.glob("keeper-*.log")))
    try:
        assert wait_for(lambda: answers(port), 90), "the app never started"
        # A second keeper leaves the first one alone.
        assert subprocess.run([sys.executable, "-m", "app.core.keeper"], cwd=BACKEND, env=env, timeout=30).returncode == 0

        first = re.findall(r"app started \(pid (\d+)\)", log.read_text())[-1]
        subprocess.run(["taskkill", "/T", "/F", "/PID", first], capture_output=True)  # ended from outside
        assert wait_for(lambda: not answers(port), 20)
        assert wait_for(lambda: answers(port), 90), "it didn't come back"
        text = log.read_text()
        assert "stopped by itself" in text and re.findall(r"app started \(pid (\d+)\)", text)[-1] != first
        app_log = "".join(f.read_text(encoding="utf-8") for f in sorted(logs.glob("app-*.log")))
        assert app_log.count("starting =====") == 2 and "Application startup complete" in app_log

        status = subprocess.run([sys.executable, "-m", "app.core.keeper", "status"], cwd=BACKEND, env=env,
                                capture_output=True, text=True, timeout=30).stdout
        assert "Background keeper: running" in status and "answering" in status

        stopped = subprocess.run([sys.executable, "-m", "app.core.keeper", "stop"], cwd=BACKEND, env=env,
                                 capture_output=True, text=True, timeout=60)
        assert "Stopped." in stopped.stdout
        keeper.wait(30)
        assert not answers(port) and "app stopped on purpose" in log.read_text()
        assert not (tmp_path / "data" / ".keeper_pid").exists()
    finally:
        if keeper.poll() is None:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(keeper.pid)], capture_output=True)


def test_started_the_old_way_it_starts_again_without_a_window(tmp_path, monkeypatch):
    """A shortcut made before this runs the venv's pythonw.exe, which on Python
    3.13.0 opens a terminal window that kills the app when closed."""
    from app.core import keeper
    scripts = tmp_path / "Scripts"
    scripts.mkdir()
    (scripts / "python.exe").write_bytes(b"")
    monkeypatch.setattr(sys, "executable", str(scripts / "pythonw.exe"))
    monkeypatch.setattr(keeper, "PID", tmp_path / ".keeper_pid")
    started = []
    monkeypatch.setattr(keeper.subprocess, "Popen", lambda command, **kw: started.append((command, kw)))

    assert keeper.keep() == 0
    (command, kw), = started
    assert command[0].lower().endswith(r"system32\conhost.exe") and command[1] == "--headless"
    assert command[2:] == [str(scripts / "python.exe"), "-m", "app.core.keeper"]
    assert kw["creationflags"] == subprocess.CREATE_NO_WINDOW
    assert not keeper.PID.exists()


def test_start_with_windows_never_uses_pythonw():
    text = (BACKEND.parent / "scripts" / "autostart.bat").read_text().lower()
    assert "pythonw" not in text and "conhost" in text and "--headless" in text


def test_logs_are_one_file_a_day_kept_for_30_days(tmp_path, monkeypatch):
    from datetime import date, timedelta
    from app.core import keeper
    monkeypatch.setattr(keeper, "LOGS", tmp_path)
    today = date.today()
    keeper.note("hello")
    assert "hello" in (tmp_path / f"keeper-{today:%Y-%m-%d}.log").read_text()

    for days in (0, 30, 31, 400):
        (tmp_path / f"app-{today - timedelta(days=days):%Y-%m-%d}.log").write_text("x")
    (tmp_path / "app.log").write_text("from before")  # not a day file: left alone
    keeper.prune(today)
    left = sorted(f.name for f in tmp_path.iterdir())
    assert left == sorted(["app.log", f"keeper-{today:%Y-%m-%d}.log",
                           f"app-{today:%Y-%m-%d}.log", f"app-{today - timedelta(days=30):%Y-%m-%d}.log"])
