"""SHARE_ON_WIFI: other devices need the password, this computer doesn't."""
import asyncio
from base64 import b64encode

import pytest

from app import __main__ as start
from app import main
from app.core.config import Settings
from app.security import lan
from app.security.user_registry import UserRegistry


@pytest.fixture
def shared(tmp_path, monkeypatch):
    reg = UserRegistry(tmp_path / "registry.yaml")
    reg.ensure_admin_exists()
    for module in (lan, start):
        monkeypatch.setattr(module, "registry", reg)
    monkeypatch.setattr(main.settings, "share_on_wifi", True)
    lan._right.clear(), lan._wrong.clear()
    return reg


def basic(username, password):
    return "Basic " + b64encode(f"{username}:{password}".encode()).decode()


def get(path, client, authorization=None):
    """Through the real app, as if from that address."""
    sent = []
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "GET", "scheme": "http", "path": path, "raw_path": path.encode(),
             "query_string": b"", "root_path": "", "client": (client, 5), "server": ("x", 8000),
             "headers": [(b"authorization", authorization.encode())] if authorization else []}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        sent.append(message)
    asyncio.run(main.app(scope, receive, send))
    return sent[0]["status"], dict(sent[0]["headers"])


def test_off_unless_asked_for():
    assert Settings(_env_file=None).share_on_wifi is False


def test_without_a_password_it_stays_on_this_computer(shared, monkeypatch):
    assert start.host() == "127.0.0.1" and lan.refusal("192.168.0.9", None) == 403
    shared.set_lan_auth("home", "right")
    assert start.host() == "0.0.0.0"
    monkeypatch.setattr(main.settings, "share_on_wifi", False)
    assert start.host() == "127.0.0.1"


def test_the_window_shows_the_wifi_address_only_when_it_works(shared, monkeypatch):
    monkeypatch.setattr(start, "wifi_address", lambda: "192.168.0.50")
    port = start.settings.app_port
    assert "no password yet" in start.addresses(start.host())
    shared.set_lan_auth("home", "right")
    shown = start.addresses(start.host())
    assert f"http://192.168.0.50:{port}" in shown and f"http://127.0.0.1:{port}" in shown
    monkeypatch.setattr(start, "wifi_address", lambda: None)
    assert "isn't on a network" in start.addresses(start.host())
    monkeypatch.setattr(main.settings, "share_on_wifi", False)
    assert "sharing is off" in start.addresses(start.host())


def test_every_address_asks_other_devices(shared):
    shared.set_lan_auth("home", "right")
    for path in ("/health", "/", "/openapi.json", "/api/users", "/assets/x.js"):
        status, headers = get(path, "192.168.0.9")
        assert status == 401 and headers[b"www-authenticate"].startswith(b"Basic")
    assert get("/health", "192.168.0.9", basic("home", "right"))[0] == 200
    assert get("/health", "192.168.0.9", basic("home", "wrong"))[0] == 401
    assert get("/health", "127.0.0.1")[0] == get("/health", "::1")[0] == 200


def test_a_new_password_ends_the_old_one(shared):
    shared.set_lan_auth("home", "right")
    assert lan.refusal("192.168.0.9", basic("home", "right")) is None
    shared.set_lan_auth("home", "new")
    assert lan.refusal("192.168.0.9", basic("home", "right")) == 401
    assert lan.refusal("192.168.0.9", basic("home", "new")) is None


def test_guessing_is_stopped(shared, monkeypatch):
    shared.set_lan_auth("home", "right")
    monkeypatch.setattr(shared, "verify_lan_auth", lambda u, p: p == "right")
    assert {lan.refusal("192.168.0.9", basic("home", str(i))) for i in range(lan.MAX_WRONG)} == {401}
    assert lan.refusal("192.168.0.9", basic("home", "right")) == 429
    assert lan.refusal("192.168.0.10", basic("home", "right")) is None
    for nonsense in ("Basic", "Basic ???", "Bearer x"):
        assert lan.refusal("192.168.0.11", nonsense) == 401
