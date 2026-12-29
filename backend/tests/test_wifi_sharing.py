"""Admin page → Wi-Fi sharing: only admin, only on this computer; saved in the
data folder and used at the next start; the installed app restarts itself
through its launcher (app/core/wifi_sharing.py, app/api/wifi_sharing.py)."""
import pytest

from app import __main__ as start
from app.api import wifi_sharing as route
from app.core import launcher, wifi_sharing
from app.phone_link.store import JsonFile
from app.security.user_registry import registry
from tests.test_share_on_wifi import HERE, PHONE, Device, shared  # noqa: F401  (the fixture)


@pytest.fixture
def admin(shared, tmp_path, monkeypatch):
    monkeypatch.setattr(wifi_sharing, "_file", JsonFile(tmp_path / "wifi_sharing.json", {}))
    monkeypatch.setattr(route, "is_admin_profile_active", lambda: True)
    monkeypatch.setattr(wifi_sharing, "wifi_address", lambda: "192.168.0.50")
    restarts = []
    monkeypatch.setattr(wifi_sharing, "restart", lambda: restarts.append(True))
    return restarts


def test_admin_on_this_computer_saves_it_for_the_next_start(admin, monkeypatch):
    monkeypatch.setattr(wifi_sharing.settings, "share_on_wifi", False)
    here = Device(HERE)
    status, body = here.call("GET", "/api/wifi_sharing")
    assert status == 200 and body["on"] is False and body["saved"] is False and body["address"] is None
    status, body = here.call("PUT", "/api/wifi_sharing", {"on": True})
    assert status == 200 and body["saved"] is True
    assert body["on"] is False  # how it runs now: unchanged until the next start
    assert wifi_sharing.settings.share_on_wifi is False
    wifi_sharing.apply()  # the next start
    assert wifi_sharing.settings.share_on_wifi is True and start.host() == "0.0.0.0"
    assert here.call("GET", "/api/wifi_sharing")[1]["address"] == "http://192.168.0.50:" + str(wifi_sharing.settings.app_port)


def test_only_admin_and_never_another_device_not_even_to_switch_it_off(admin, monkeypatch):
    phone = Device(PHONE)
    assert phone.login("Asha", "asha-pw") == 200
    before = wifi_sharing.saved()
    for method, path, body in (("GET", "/api/wifi_sharing", None), ("PUT", "/api/wifi_sharing", {"on": False}),
                               ("POST", "/api/wifi_sharing/restart", None)):
        assert phone.call(method, path, body)[0] == 403, path
    assert wifi_sharing.saved() is before and not wifi_sharing._file.path.exists()  # untouched
    assert not admin
    monkeypatch.setattr(route, "is_admin_profile_active", lambda: False)
    assert Device(HERE).call("PUT", "/api/wifi_sharing", {"on": False})[0] == 403
    monkeypatch.setattr(route.settings, "read_only_mode", True)  # the phone app
    monkeypatch.setattr(route, "is_admin_profile_active", lambda: True)
    assert Device(HERE).call("GET", "/api/wifi_sharing")[0] in (401, 403)  # its login asks first


def test_the_env_setting_counts_until_it_is_switched_on_the_admin_page(admin, monkeypatch):
    monkeypatch.setattr(wifi_sharing, "_FROM_ENV", True)
    assert wifi_sharing.saved() is True
    wifi_sharing.save(False)
    assert wifi_sharing.saved() is False
    monkeypatch.setattr(wifi_sharing.settings, "read_only_mode", True)
    monkeypatch.setattr(wifi_sharing.settings, "share_on_wifi", True)
    wifi_sharing.apply()
    assert wifi_sharing.settings.share_on_wifi is True  # the phone keeps its own


def test_restart_only_where_the_launcher_can_start_it_again(admin, monkeypatch):
    here = Device(HERE)
    monkeypatch.setattr(wifi_sharing, "INSTALLED", False)
    assert here.call("POST", "/api/wifi_sharing/restart")[0] == 409 and not admin
    monkeypatch.setattr(wifi_sharing, "INSTALLED", True)
    assert here.call("POST", "/api/wifi_sharing/restart") == (200, {"restarting": True}) and admin == [True]


def test_says_who_can_log_in_from_another_device(admin):
    registry.add_account("NoPass")
    who = {w["name"]: w["can"] for w in Device(HERE).call("GET", "/api/wifi_sharing")[1]["who"]}
    assert who["Asha"] is True and who["Ravi"] is True and who["NoPass"] is False
    assert "admin" not in who


def test_the_launcher_restart_closes_the_usual_way_then_starts(monkeypatch):
    done, told = [], []
    monkeypatch.setattr(launcher, "stop", lambda: done.append("stop") or 0)
    monkeypatch.setattr(launcher, "start", lambda: done.append("start") or "")
    monkeypatch.setattr(launcher, "tell", told.append)
    assert launcher.main("restart") == 0 and done == ["stop", "start"] and not told
    done.clear()
    monkeypatch.setattr(launcher, "stop", lambda: done.append("stop") or 1)
    assert launcher.main("restart") == 1 and done == ["stop"] and told  # never a second copy
