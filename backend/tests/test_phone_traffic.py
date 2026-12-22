"""The phone app's Connections card: who is connected, and who is guessing."""
import asyncio
import importlib.util

import pytest

from tests.android_host import ROOT

SOURCE = ROOT / "android/app/src/main/python/traffic.py"
pytestmark = pytest.mark.skipif(not SOURCE.is_file(), reason="no Android project in this checkout")

CHROME = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36"


@pytest.fixture
def traffic(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("phone_traffic", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_blocked_file", lambda: tmp_path / "phone" / "blocked.json")
    return module


def send(traffic, path, status=200, ip="192.168.0.5", agent=CHROME, lan=b"Basic x", profile=None):
    async def app(scope, receive, reply):
        await reply({"type": "http.response.start", "status": status, "headers": []})

    sent = []

    async def reply(message):
        sent.append(message.get("status"))

    headers = [(b"user-agent", agent.encode())] + ([(b"authorization", lan)] if lan else [])
    scope = {"type": "http", "path": path, "client": (ip, 5000), "headers": headers}
    asyncio.run(traffic.TrafficMiddleware(app, profile_of=lambda s: profile)(scope, None, reply))
    return sent[0]


@pytest.mark.parametrize("agent,name", [
    (CHROME, "Chrome on Windows"),
    (CHROME + " Edg/140.0", "Edge on Windows"),
    ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Version/18.0 Mobile/15E148 Safari/604.1", "Safari on iPhone"),
    ("Mozilla/5.0 (Linux; Android 15) Chrome/140.0 Mobile Safari/537.36", "Chrome on Android"),
    ("curl/8.5", "curl"), ("<b>x", "bx"), ("", "Unknown"),
])
def test_device_names(traffic, agent, name):
    assert traffic.describe(agent) == name


def test_a_device_shows_the_profile_it_has_open(traffic):
    send(traffic, "/api/kpis", profile="Asha")
    send(traffic, "/assets/app.js")                  # files don't say who is logged in
    send(traffic, "/api/account/me", status=401)     # "no account yet" isn't a wrong password
    [row] = traffic.snapshot()
    assert (row["profile"], row["requests"], row["wrong_passwords"], row["active"]) == ("Asha", 3, 0, True)
    send(traffic, "/api/sync/config")                # logged out
    assert traffic.snapshot()[0]["profile"] == ""


def test_wrong_passwords_are_wrong_logins(traffic):
    for _ in range(5):
        send(traffic, "/api/users", status=401)  # not logged in yet: not a guess
    send(traffic, "/api/account/login", status=403)
    send(traffic, "/api/account/login", status=404)  # an account that isn't there
    send(traffic, "/api/users/admin/activate", status=403)
    send(traffic, "/api/account/login", status=200)
    assert traffic.snapshot()[0]["wrong_passwords"] == 3
    assert "Basic" not in traffic.traffic_json()


def test_the_list_stays_small(traffic):
    for i in range(traffic.MAX_DEVICES + 10):
        send(traffic, "/", ip=f"10.0.0.{i}")
    assert len(traffic.snapshot()) == traffic.MAX_DEVICES


def test_blocking_goes_by_device_and_outlives_a_restart(traffic):
    send(traffic, "/api/kpis", profile="Asha")
    traffic.set_blocked("192.168.0.5", True)
    assert send(traffic, "/") == send(traffic, "/api/kpis", agent="other browser", profile="Asha") == 403
    assert send(traffic, "/", ip="192.168.0.6") == 200
    traffic._blocked = None  # what a restart forgets
    assert send(traffic, "/") == 403
    assert {(r["ip"], r["blocked"], r["active"]) for r in traffic.snapshot()} == {
        ("192.168.0.5", True, False), ("192.168.0.6", False, True)}
    assert all(r["wrong_passwords"] == 0 for r in traffic.snapshot())  # being refused isn't a guess
    traffic.set_blocked("192.168.0.5", False)
    assert send(traffic, "/") == 200


def test_clearing_history_keeps_blocks_undoable(traffic):
    send(traffic, "/")
    send(traffic, "/", ip="192.168.0.6")
    traffic.set_blocked("192.168.0.6", True)
    traffic.clear_history()
    [row] = traffic.snapshot()
    assert (row["ip"], row["blocked"], row["requests"]) == ("192.168.0.6", True, 0)


def test_the_phone_cannot_block_itself(traffic):
    with pytest.raises(ValueError):
        traffic.set_blocked("127.0.0.1", True)


def test_a_damaged_block_list_does_not_stop_the_server(traffic):
    traffic._blocked_file().parent.mkdir()
    traffic._blocked_file().write_text("{oops")
    assert send(traffic, "/") == 200
