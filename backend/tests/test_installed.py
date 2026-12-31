"""The installed app (installer/): where its data goes, how it is opened and
closed, and that the setup holds nothing private."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from app.core import launcher
from app.core.config import base_dir, home_id

ROOT = Path(__file__).resolve().parents[2]


def test_installed_data_is_kept_apart_from_the_program(tmp_path):
    backend = tmp_path / "Budget Tracker" / "backend"
    backend.mkdir(parents=True)
    env = {"LOCALAPPDATA": str(tmp_path / "local")}
    assert base_dir(backend, env) == backend  # a folder from GitHub: as always
    (backend.parent / "installed.txt").write_text("x")
    assert base_dir(backend, env) == tmp_path / "local" / "BudgetTracker"
    assert base_dir(backend, {**env, "BUDGET_TRACKER_HOME": "elsewhere"}) == Path("elsewhere")
    assert not (ROOT / "installed.txt").exists(), "this folder would lose sight of its data"


@pytest.fixture
def other_program(monkeypatch):
    class Page(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"something else")

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(launcher.settings, "app_port", server.server_port)
    monkeypatch.setattr(launcher, "URL", f"http://127.0.0.1:{server.server_port}")
    yield server
    server.shutdown()
    server.server_close()


def test_another_program_on_the_port_is_named_not_opened(other_program, monkeypatch):
    told, opened = [], []
    monkeypatch.setattr(launcher, "tell", told.append)
    monkeypatch.setattr(launcher.webbrowser, "open", opened.append)
    monkeypatch.setattr(launcher, "launch", lambda: pytest.fail("must not start"))
    assert launcher.main() == 1
    assert "already uses port" in told[0] and not opened
    assert launcher.main("start") == 1 and len(told) == 1  # with Windows: no box
    monkeypatch.setattr(launcher, "ANSWER_WITHIN", 0.5)
    assert launcher.main("stop") == 0  # nothing of ours to stop


@pytest.fixture
def code_copy(monkeypatch):
    """Budget Tracker run from the code, with data of its own, on the port."""
    asked = []

    class App(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps({"status": "ok", "home": home_id(Path("C:/somewhere/else"))}).encode())

        def do_POST(self):
            asked.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"closing": true}')

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), App)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setattr(launcher.settings, "app_port", server.server_port)
    monkeypatch.setattr(launcher, "URL", f"http://127.0.0.1:{server.server_port}")
    yield asked
    server.shutdown()
    server.server_close()


def test_a_copy_run_from_the_code_is_never_opened_closed_or_taken_for_this_one(code_copy, monkeypatch):
    told, opened = [], []
    monkeypatch.setattr(launcher, "tell", told.append)
    monkeypatch.setattr(launcher.webbrowser, "open", opened.append)
    monkeypatch.setattr(launcher, "launch", lambda: pytest.fail("must not start"))
    monkeypatch.setattr(launcher, "running", lambda: None)  # nothing of this copy runs
    assert launcher.who() == "other" and not launcher.healthy()
    assert launcher.main() == 1
    assert "Another copy of Budget Tracker" in told[0] and not opened  # your other copy's data isn't shown
    # Before an update or removal: the other copy isn't asked to close.
    assert launcher.main("stop") == 0 and code_copy == []


def test_health_says_which_copy_without_saying_where():
    from app.core.config import BASE_DIR, HOME_ID
    assert HOME_ID == home_id(BASE_DIR) and len(HOME_ID) == 16
    assert str(BASE_DIR) not in HOME_ID and os.environ.get("USERNAME", "x") not in HOME_ID
    assert home_id(Path("C:/a")) != home_id(Path("C:/b"))


def test_it_starts_opens_and_closes_for_good(tmp_path):
    from tests.test_keeper import answers, free_port, wait_for
    port = free_port()
    env = {**os.environ, "BUDGET_TRACKER_HOME": str(tmp_path), "APP_PORT": str(port), "SHARE_ON_WIFI": "false",
           "LITE_LLM_MODELS_DIR": str(tmp_path)}

    def run(command):
        return subprocess.run([sys.executable, "-m", "app.core.launcher", command], cwd=ROOT / "backend", env=env,
                              timeout=150).returncode
    try:
        assert run("start") == 0 and answers(port)
        assert (tmp_path / ".env").exists() and (tmp_path / "data").is_dir()
        (tmp_path / ".env").write_text("SYNC_INTERVAL_SECONDS=50\n")
        assert run("start") == 0  # already running: nothing more
    finally:
        assert run("stop") == 0
    assert not answers(port)
    assert not wait_for(lambda: answers(port), 7)  # and nothing brings it back
    assert (tmp_path / ".env").read_text() == "SYNC_INTERVAL_SECONDS=50\n"


@pytest.mark.skipif(os.name != "nt", reason="the installed app is Windows only")
def test_closing_waits_for_a_slow_app_and_for_its_process_to_end(tmp_path, monkeypatch):
    """A busy computer once answered too late: the setup took that for "not
    running" and then found its files in use."""
    app = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    pid_file = tmp_path / ".app_pid"
    pid_file.write_text(str(app.pid))
    answers = iter([False, False, True])
    monkeypatch.setattr(launcher, "PIDS", (pid_file,))
    monkeypatch.setattr(launcher.keeper, "console_python", lambda: sys.executable)
    monkeypatch.setattr(launcher.keeper, "note", lambda text: None)
    monkeypatch.setattr(launcher, "healthy", lambda: next(answers))
    asked = []

    class Answer:
        def close(self):
            threading.Timer(1, app.terminate).start()  # it needs a moment after saying yes
    monkeypatch.setattr(launcher.urllib.request, "urlopen", lambda request, timeout: asked.append(request) or Answer())
    try:
        assert launcher.stop() == 0
        assert asked and asked[0].full_url.endswith("/api/sync/close") and app.poll() is not None
        # Closes even if a Sheet said no, and sends only the open profile's changes:
        # all of them took longer than the setup waits.
        assert json.loads(asked[0].data) == {"force": True, "others": False}
    finally:
        app.kill()


@pytest.mark.skipif(os.name != "nt", reason="the installed app is Windows only")
def test_a_stuck_app_is_ended_but_never_another_program(tmp_path, monkeypatch):
    app = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    monkeypatch.setattr(launcher, "PIDS", (tmp_path / ".app_pid",))
    launcher.PIDS[0].write_text(str(app.pid))
    monkeypatch.setattr(launcher, "ANSWER_WITHIN", 0.5)
    monkeypatch.setattr(launcher.keeper, "note", lambda text: None)
    monkeypatch.setattr(launcher.keeper, "answering", lambda port: False)
    monkeypatch.setattr(launcher, "healthy", lambda: False)
    try:
        monkeypatch.setattr(launcher.keeper, "console_python", lambda: r"C:\other\python.exe")
        assert launcher.stop() == 0 and app.poll() is None  # the number belongs to something else now
        monkeypatch.setattr(launcher.keeper, "console_python", lambda: sys.executable)
        assert launcher.stop() == 0 and app.wait(5) is not None
    finally:
        app.kill()


def installer_build():
    spec = importlib.util.spec_from_file_location("installer_build", ROOT / "installer" / "build.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    return build


def test_the_setup_takes_only_files_git_knows():
    build = installer_build()
    files = build.app_files()
    assert "backend/app/main.py" in files and "backend/app/core/features.yaml" in files
    assert not [f for f in files if "/data/" in f or f.endswith((".env", ".db", ".json", ".key", ".pyc"))]
    names = [r.split("==")[0] for r in build.requirements()]
    assert "fastapi" in names and "pytest" not in names and "litert-lm-api" in names  # the AI runtime; models come from the Admin page


def test_the_setup_keeps_every_google_service_the_app_uses():
    adapter = (ROOT / "backend/app/sheets/adapter.py").read_text(encoding="utf-8")
    used = {f"{name}.{version}.json" for name, version in re.findall(r'build\("(\w+)", "(\w+)"', adapter)}
    assert used and used == set(installer_build().GOOGLE_APIS)


def test_an_installed_copy_has_its_own_port_written_in_its_settings(tmp_path, monkeypatch):
    from app.core import config
    assert config.INSTALLED_PORT != 8000  # the port of a copy run from the code
    monkeypatch.setattr(launcher, "BASE_DIR", tmp_path)
    launcher.prepare()
    settings_file = (tmp_path / ".env").read_text(encoding="utf-8")
    assert f"APP_PORT={config.INSTALLED_PORT}" in settings_file and "APP_PORT=8000" not in settings_file
    (tmp_path / ".env").write_text("APP_PORT=9000\n", encoding="utf-8")
    launcher.prepare()  # never overwrites a settings file that is there
    assert (tmp_path / ".env").read_text(encoding="utf-8") == "APP_PORT=9000\n"


@pytest.mark.skipif(os.name != "nt", reason="junctions are Windows'")
def test_a_python_reached_through_a_junction_is_still_ours(tmp_path):
    """A worktree's backend/.venv is often a junction to the shared one: the
    running app's path (Windows gives the real one) must still match it."""
    real = tmp_path / "real"
    (real / "Scripts").mkdir(parents=True)
    (real / "Scripts" / "python.exe").write_bytes(b"")
    subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "link"), str(real)], check=True, capture_output=True)
    assert launcher.same_file(str(tmp_path / "link" / "Scripts" / "python.exe"), str(real / "Scripts" / "PYTHON.EXE"))
    assert not launcher.same_file(str(tmp_path / "link" / "Scripts" / "python.exe"), str(real / "python.exe"))
