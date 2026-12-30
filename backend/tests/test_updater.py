"""Updates of the installed app: what counts as newer, that only the exact file
GitHub lists is run, and who may start it."""
import hashlib
import io
import json
import time

import pytest

from app.api import update as update_api
from app.core import updater

SETUP = b"the new setup file" * 1000
SHA = hashlib.sha256(SETUP).hexdigest()


def release(tag="v2.0", name=updater.SETUP, digest=f"sha256:{SHA}", size=len(SETUP)):
    return {"tag_name": tag, "assets": [
        {"name": "budget-tracker-v2.0-500.apk", "size": 1, "digest": f"sha256:{'0' * 64}", "browser_download_url": "https://x/apk"},
        {"name": name, "size": size, "digest": digest, "browser_download_url": "https://x/setup"}]}


@pytest.fixture
def github(tmp_path, monkeypatch):
    """An installed v1.59 and what GitHub answers."""
    (tmp_path / "installed.txt").write_text("v1.59\nYour data is elsewhere\n")
    answers = {"release": release(), "file": SETUP, "asked": 0, "ran": [], "exit": 0}
    monkeypatch.setattr(updater, "INSTALLED", tmp_path / "installed.txt")
    monkeypatch.setattr(updater, "FOLDER", tmp_path / "update")
    monkeypatch.setattr(updater, "_found", None)
    monkeypatch.setattr(updater, "_look_again", 0.0)
    monkeypatch.setattr(updater, "_last_look", -updater.CHECK_EVERY)
    monkeypatch.setattr(updater, "_state", {"step": "idle", "progress": 0.0, "error": None})

    def opened(url, timeout):
        if url == "https://x/setup":
            return io.BytesIO(answers["file"])
        answers["asked"] += 1
        if answers["release"] is None:
            raise OSError("no network")
        return io.BytesIO(json.dumps(answers["release"]).encode())

    def ran(path):
        answers["ran"].append(path.read_bytes())
        return answers["exit"]
    monkeypatch.setattr(updater, "_open", opened)
    monkeypatch.setattr(updater, "run_setup", ran)
    return answers


def finish():
    end = time.time() + 5
    while updater._state["step"] in ("downloading", "installing") and time.time() < end:
        time.sleep(0.01)
    return updater._state


def test_versions_are_compared_as_numbers():
    order = ["v1.9", "v1.59", "v1.59+2", "v1.59+10", "v1.60", "v1.60.1", "v2.0"]
    assert sorted(reversed(order), key=updater.number) == order
    assert updater.number("nightly") is None and updater.number("") is None


@pytest.mark.parametrize("offer", [
    release(tag="v1.59"), release(tag="v1.58"), release(tag="nightly"), release(name="other.exe"),
    release(digest=""), release(digest="sha256:abc"), release(size=0), {"tag_name": "v2.0"}, {}])
def test_only_a_newer_setup_file_that_can_be_checked_is_offered(offer):
    assert updater.newer(offer, "v1.59") is None
    assert updater.newer(release(), "v1.59").version == "v2.0"


def test_it_downloads_checks_and_runs_it(github):
    assert updater.status()["latest"] == "v2.0"
    assert updater.install() and finish()["step"] == "idle"
    assert github["ran"] == [SETUP]
    updater.tidy()
    assert not list(updater.FOLDER.iterdir())


@pytest.mark.parametrize("file", [SETUP[:-1], SETUP + b"x", b"y" * len(SETUP)])
def test_a_file_that_is_not_the_listed_one_never_runs(github, file):
    github["file"] = file
    assert updater.install() and finish()["step"] == "failed"
    assert not github["ran"] and not list(updater.FOLDER.iterdir())


def test_a_setup_that_gives_up_is_said_and_can_be_tried_again(github):
    github["exit"] = 1
    assert updater.install()
    assert finish()["step"] == "failed" and "didn't go through" in updater.status()["error"]
    github["exit"] = 0
    assert updater.install() and finish()["step"] == "idle"


def test_github_is_asked_rarely_and_not_at_all_when_off(github, monkeypatch):
    for _ in range(3):
        updater.status()
    assert github["asked"] == 1
    monkeypatch.setattr(updater, "_look_again", 0.0)
    monkeypatch.setattr(updater.settings, "check_for_updates", False)
    assert updater.status()["latest"] is None and not updater.install() and github["asked"] == 1


def test_without_a_network_the_app_just_goes_on(github):
    github["release"] = None
    assert updater.status() == {"current": "v1.59", "latest": None, "can_check": True, "step": "idle", "progress": 0.0, "error": None}
    updater.status()
    assert github["asked"] == 1


def test_a_copy_run_from_the_code_never_asks(github):
    updater.INSTALLED.unlink()
    assert updater.status()["current"] == "" and not updater.install() and not github["asked"]


def test_updates_come_over_https_only():
    with pytest.raises(ValueError):
        updater._open("http://example.com/x", 1)


def test_another_device_neither_sees_nor_starts_it(github, monkeypatch):
    class Request:
        client = type("Client", (), {"host": "192.168.1.20"})
    assert update_api.update_status(Request)["latest"] is None
    with pytest.raises(update_api.HTTPException) as refused:
        update_api.install_update(Request)
    assert refused.value.status_code == 403 and not github["asked"] and not github["ran"]


def test_the_login_screen_sees_a_newer_version():
    """Before anyone logs in, only the update's own two routes open up: what
    they show and start is for this computer alone (the test above)."""
    from app.security import one_login
    assert one_login.allowed("GET", "/api/update", {}) and one_login.allowed("POST", "/api/update", {})
    assert not one_login.allowed("POST", "/api/update/check", {})
    assert not one_login.allowed("GET", "/api/transactions", {})


def test_a_downloaded_setup_file_never_goes_into_the_backups():
    from app import backup
    assert not updater.FOLDER.resolve().is_relative_to(backup.DATA.resolve())


def test_check_for_updates_asks_now_but_not_more_than_once_a_minute(github, monkeypatch):
    github["release"] = release(tag="v1.59")  # up to date
    assert updater.status()["latest"] is None and github["asked"] == 1
    github["release"] = release(tag="v2.0")  # published since
    assert updater.status()["latest"] is None  # the next look is hours away
    assert updater.status(now=True)["latest"] is None and github["asked"] == 1  # asked a moment ago
    monkeypatch.setattr(updater, "_last_look", updater._last_look - updater.CHECK_NOW_GAP)  # a minute on
    assert updater.status(now=True)["latest"] == "v2.0" and github["asked"] == 2


def test_check_for_updates_only_on_this_computer_and_only_when_installed_and_on(github, monkeypatch):
    class Asking:
        def __init__(self, host):
            self.client = type("Client", (), {"host": host})()
    with pytest.raises(update_api.HTTPException) as refused:
        update_api.check_now(Asking("192.168.1.20"))
    assert refused.value.status_code == 403 and github["asked"] == 0
    assert update_api.check_now(Asking("127.0.0.1"))["can_check"] is True
    monkeypatch.setattr(updater.settings, "check_for_updates", False)
    assert update_api.check_now(Asking("127.0.0.1"))["can_check"] is False


def test_the_setup_writes_its_log_with_the_apps_logs(tmp_path, monkeypatch):
    from app.core import keeper
    monkeypatch.setattr(keeper, "LOGS", tmp_path / "logs")
    command = updater.setup_command(tmp_path / "BudgetTracker-Setup.exe")
    assert command[1:5] == ["/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/REOPEN"]
    assert command[5].startswith(f"/LOG={tmp_path / 'logs' / 'setup-'}") and (tmp_path / "logs").is_dir()
