"""The installed app (installer/): where its data goes, how it is opened and
closed, and that the setup holds nothing private."""
import importlib.util
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from app.core import launcher
from app.core.config import base_dir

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
    assert launcher.main("stop") == 0  # nothing of ours to stop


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
    assert "fastapi" in names and "pytest" not in names and "litert-lm-api" not in names


def test_the_setup_keeps_every_google_service_the_app_uses():
    adapter = (ROOT / "backend/app/sheets/adapter.py").read_text(encoding="utf-8")
    used = {f"{name}.{version}.json" for name, version in re.findall(r'build\("(\w+)", "(\w+)"', adapter)}
    assert used and used == set(installer_build().GOOGLE_APIS)
