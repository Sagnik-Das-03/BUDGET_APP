"""scripts/screenshots.py may only ever look at a throwaway copy with the
demo account: these are the guards that stop it otherwise."""
import importlib.util
import socket
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("screenshots", ROOT / "scripts" / "screenshots.py")
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)


def test_the_real_data_folder_is_refused():
    for home in (ROOT / "backend", ROOT / "backend" / "data", ROOT):
        with pytest.raises(shots.Refused):
            shots.check_home(home)


def test_a_folder_outside_temp_is_refused(tmp_path):
    with pytest.raises(shots.Refused):
        shots.check_home(Path.home() / "budget-screenshots-test")


def test_a_temp_folder_that_already_holds_files_is_refused():
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "users_registry.yaml").write_text("users: []\n")
        with pytest.raises(shots.Refused):
            shots.check_home(Path(d))


def test_a_new_empty_temp_folder_is_allowed():
    with tempfile.TemporaryDirectory() as d:
        shots.check_home(Path(d))


def test_the_real_apps_port_is_refused():
    with pytest.raises(shots.Refused):
        shots.check_port(8000)


def test_a_port_something_else_answers_on_is_refused():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        with pytest.raises(shots.Refused):
            shots.check_port(s.getsockname()[1])


def test_google_settings_and_the_real_home_never_reach_the_copy(monkeypatch, tmp_path):
    monkeypatch.setenv("GOOGLE_SHEET_ID", "x")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "x")
    monkeypatch.setenv("BUDGET_TRACKER_HOME", "real")
    env = shots.clean_env(tmp_path, 8765)
    assert not [k for k in env if k.upper().startswith("GOOGLE")]
    assert env["BUDGET_TRACKER_HOME"] == str(tmp_path) and env["APP_PORT"] == "8765"


def test_only_the_demo_account_logged_in_as_demo_is_shown():
    shots.check_only_demo(["demo"], "demo")
    for accounts, me in ((["demo", "someone"], "demo"), (["demo"], None), (["demo"], "admin"), ([], "demo")):
        with pytest.raises(shots.Refused):
            shots.check_only_demo(accounts, me)
