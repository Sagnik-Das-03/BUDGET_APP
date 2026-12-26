"""Requests from other websites or sent to other names are refused, old
logins end with a logout or a new password, and new passwords are long
enough."""
import pytest

from app.security import account_session, request_origin
from app.security.user_registry import registry
from tests.test_share_on_wifi import HERE, PHONE, Device, shared  # noqa: F401  (the fixture)


def _here(**headers):
    d = Device(HERE)
    d.headers = headers
    return d


@pytest.mark.parametrize("host", ["evil.example.com", "evil.example.com:8000", "127.0.0.1.evil.example:8000"])
def test_a_host_name_that_isnt_this_computer_is_refused(shared, host):
    status, body = _here(host=host).call("GET", "/api/account")
    assert status == 400 and body["detail"] == request_origin.WRONG_HOST


@pytest.mark.parametrize("host", ["127.0.0.1:8000", "localhost:8000", "192.168.0.5:8000", "[::1]:8000"])
def test_this_computers_names_and_ip_addresses_are_answered(shared, host):
    assert _here(host=host).call("GET", "/api/account")[0] == 200


def test_a_change_sent_from_another_website_is_refused(shared):
    for headers in ({"origin": "https://evil.example.com"}, {"referer": "https://evil.example.com/page"},
                    {"origin": "null"}, {"sec-fetch-site": "cross-site"}):
        status, body = _here(host="127.0.0.1:8000", **headers).call("POST", "/api/account/logout")
        assert status == 403 and body["detail"] == request_origin.WRONG_ORIGIN, headers


def test_the_apps_own_page_and_tools_without_a_page_may_change_things(shared):
    for headers in ({"origin": "http://127.0.0.1:8000"}, {"origin": "http://localhost:5173"},
                    {"sec-fetch-site": "same-origin", "origin": "http://127.0.0.1:8000"}, {}):
        assert _here(host="127.0.0.1:8000", **headers).call("POST", "/api/account/logout")[0] == 200, headers
    lan = Device(PHONE)
    lan.headers = {"host": "192.168.0.2:8000", "origin": "http://192.168.0.2:8000"}
    assert lan.call("POST", "/api/account/login", {"username": "Ravi", "password": "ravi-pw"})[0] == 200


def test_a_logged_out_login_no_longer_counts_even_if_copied(shared):
    phone = Device(PHONE)
    assert phone.login("Ravi", "ravi-pw") == 200
    kept = dict(phone.cookies)
    assert phone.call("POST", "/api/account/logout")[0] == 200
    copy = Device(PHONE)
    copy.cookies = kept
    assert copy.call("GET", "/api/account/me")[0] == 401
    assert copy.call("GET", "/api/transactions")[0] == 401


def test_a_new_password_ends_every_older_login_but_keeps_the_one_that_changed_it(shared):
    phone, tablet = Device(PHONE), Device("192.168.0.10")
    assert phone.login("Ravi", "ravi-pw") == 200 and tablet.login("Ravi", "ravi-pw") == 200
    assert tablet.open("Ravi") == 200
    status, _ = phone.call("POST", "/api/account/Ravi/set_password", {"old_password": "ravi-pw", "new_password": "a-new-pass"})
    assert status == 200
    assert phone.call("GET", "/api/account/me")[0] == 200  # the one that changed it
    assert tablet.call("GET", "/api/account/me")[0] == 401  # every other one
    assert tablet.call("GET", "/api/transactions")[0] == 401  # its open profile too
    assert tablet.login("Ravi", "a-new-pass") == 200


def test_the_command_line_reset_ends_old_logins_too(shared):
    token = account_session.create_token("Asha")
    assert account_session.verify_token(token) == "Asha"
    registry.set_account_password("Asha", "reset-by-cli")
    assert account_session.verify_token(token) is None


def test_a_new_password_needs_eight_characters(shared):
    here = _here(host="127.0.0.1:8000")
    assert here.call("POST", "/api/account/Asha/set_password", {"old_password": "asha-pw", "new_password": "x"})[0] == 422
    assert here.call("POST", "/api/account/Asha/set_password", {"old_password": "asha-pw", "new_password": "1234567"})[0] == 422
    assert here.call("POST", "/api/account/Asha/set_password", {"old_password": "asha-pw", "new_password": "12345678"})[0] == 200


def test_every_answer_carries_the_safety_headers(shared):
    here = Device(HERE)
    here.call("GET", "/api/capabilities")
    page = here.answer_headers
    assert page["x-frame-options"] == "DENY" and page["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in page["content-security-policy"]
    assert "script-src 'self'" in page["content-security-policy"]
    here.headers = {"host": "evil.example"}
    assert here.call("GET", "/api/capabilities")[0] == 400
    assert here.answer_headers["x-frame-options"] == "DENY"  # refusals carry them too
    here.headers = {}
    here.call("GET", "/docs")
    assert "content-security-policy" not in here.answer_headers  # it loads from a CDN
