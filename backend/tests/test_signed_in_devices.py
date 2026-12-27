"""Signed-in devices (app/api/devices.py): each login is listed, and signing
one out, or every one but this browser, ends it with the tabs and profiles
opened from it."""
import json

from app.security import account_session
from tests.test_share_on_wifi import HERE, PHONE, TABLET, Device, shared  # noqa: F401  (the fixture)

CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Mobile Safari/537.36"
EDGE_WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36 Edg/131.0"


def _device(address, agent=""):
    device = Device(address)
    if agent:
        device.headers["user-agent"] = agent
    return device


def test_each_login_is_listed_with_its_device_and_this_one_marked(shared):
    phone, here = _device(PHONE, CHROME_ANDROID), _device(HERE, EDGE_WINDOWS)
    assert phone.login("Ravi", "ravi-pw") == 200 and here.login("Ravi", "ravi-pw") == 200
    status, rows = phone.call("GET", "/api/devices")
    assert status == 200
    assert [(r["device"], r["where"], r["current"]) for r in rows] == [
        ("Chrome on Android", PHONE, True), ("Edge on Windows", "This computer", False)]
    assert _device(TABLET).login("Asha", "asha-pw") == 200
    assert len(here.call("GET", "/api/devices")[1]) == 2  # another account's logins aren't shown


def test_signing_one_out_ends_its_login_and_the_profile_it_opened(shared):
    phone, here = Device(PHONE), Device(HERE)
    assert phone.login("Ravi", "ravi-pw") == 200 and phone.open("Ravi") == 200
    assert here.login("Ravi", "ravi-pw") == 200
    phones = [r for r in here.call("GET", "/api/devices")[1] if not r["current"]]
    assert here.call("DELETE", f"/api/devices/{phones[0]['id']}") == (200, {"signed_out": 1})
    assert phone.call("GET", "/api/account/me")[0] == 401
    assert phone.call("GET", "/api/transactions")[0] == 401  # its profile cookie too
    assert here.call("GET", "/api/account/me")[0] == 200
    assert here.call("DELETE", f"/api/devices/{phones[0]['id']}")[0] == 404


def test_this_browser_is_signed_out_with_log_out_not_here(shared):
    here = Device(HERE)
    assert here.login("Ravi", "ravi-pw") == 200
    mine = here.call("GET", "/api/devices")[1][0]
    assert here.call("DELETE", f"/api/devices/{mine['id']}")[0] == 409
    assert here.call("GET", "/api/account/me")[0] == 200


def test_one_account_cant_sign_out_anothers_login(shared):
    asha, ravi = Device(PHONE), Device(TABLET)
    assert asha.login("Asha", "asha-pw") == 200 and ravi.login("Ravi", "ravi-pw") == 200
    ravis = ravi.call("GET", "/api/devices")[1][0]["id"]
    assert asha.call("DELETE", f"/api/devices/{ravis}")[0] == 404
    assert ravi.call("GET", "/api/account/me")[0] == 200


def test_everywhere_else_keeps_this_browser_and_its_tabs(shared):
    phone, tablet, here = Device(PHONE), Device(TABLET), Device(HERE)
    for device in (phone, tablet):
        assert device.login("Ravi", "ravi-pw") == 200 and device.open("Ravi") == 200
    assert here.login("Ravi", "ravi-pw") == 200
    tab = here.call("GET", "/api/account/tab")[1]["token"]  # another tab of this browser, from the same login
    assert here.call("POST", "/api/devices/sign_out_others") == (200, {"signed_out": 2})
    for device in (phone, tablet):
        assert device.call("GET", "/api/account/me")[0] == 401
        assert device.call("GET", "/api/transactions")[0] == 401
    assert here.call("GET", "/api/account/me")[0] == 200
    assert account_session.verify_token(tab) == "Ravi"
    assert [r["current"] for r in here.call("GET", "/api/devices")[1]] == [True]


def test_everywhere_else_ends_logins_from_before_the_list_too(shared):
    # A login from an older version has no row; "everywhere else" still ends it,
    # and keeps this browser's even if it's one of those.
    old_phone = account_session.create_token("Ravi")
    old_here = account_session.create_token("Ravi")
    data = json.loads(account_session._ENDED_PATH.read_text())
    data.pop("logins")
    account_session._ENDED_PATH.write_text(json.dumps(data))
    assert account_session.verify_token(old_phone) == "Ravi"
    here = Device(HERE)
    here.cookies["account_session"] = old_here
    assert here.call("POST", "/api/devices/sign_out_others")[0] == 200
    assert account_session.verify_token(old_phone) is None
    assert here.call("GET", "/api/account/me")[0] == 200
    assert Device(PHONE).login("Ravi", "ravi-pw") == 200  # logging in again works


def test_the_file_never_holds_a_working_token(shared):
    phone = Device(PHONE)
    assert phone.login("Ravi", "ravi-pw") == 200 and phone.open("Ravi") == 200
    saved = account_session._ENDED_PATH.read_text()
    for token in phone.cookies.values():
        assert token.rsplit(":", 1)[1] not in saved


def test_last_used_is_written_now_and_then_not_on_every_call(shared, monkeypatch):
    phone = Device(PHONE)
    assert phone.login("Ravi", "ravi-pw") == 200
    first = phone.call("GET", "/api/devices")[1][0]["seen"]
    before = account_session._ENDED_PATH.stat().st_mtime_ns
    phone.call("GET", "/api/account/me")
    assert account_session._ENDED_PATH.stat().st_mtime_ns == before
    monkeypatch.setattr(account_session, "SEEN_EVERY", -1)
    phone.call("GET", "/api/account/me")
    assert phone.call("GET", "/api/devices")[1][0]["seen"] > first


def test_needs_a_login(shared):
    assert Device(HERE).call("GET", "/api/devices")[0] == 401
