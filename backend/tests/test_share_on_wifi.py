"""SHARE_ON_WIFI: other devices log in with their account, each into its own
profile; this computer is never asked (app/security/one_login.py)."""
import asyncio
import json
from datetime import date

import pytest

from app import __main__ as start
from app import main
from app.core import db
from app.core.config import Settings
from sqlalchemy import select

from app.models import Transaction, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.security import account_session, one_login
from app.security.user_registry import registry

PHONE, TABLET, HERE = "192.168.0.9", "192.168.0.10", "127.0.0.1"


@pytest.fixture
def shared(tmp_path, monkeypatch):
    """A registry and databases of their own: nothing touches this install's data."""
    monkeypatch.setattr(registry, "path", tmp_path / "registry.yaml")
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    monkeypatch.setattr(account_session, "_SECRET_PATH", tmp_path / "secret")
    monkeypatch.setattr(account_session, "_secret", None)
    monkeypatch.setattr(account_session, "_ENDED_PATH", tmp_path / "ended.json")
    monkeypatch.setattr(main.settings, "share_on_wifi", True)
    synced = []
    monkeypatch.setattr(main.profile_sync, "sync_soon", lambda names=None: synced.append(list(names or [])))
    for d in (one_login._wrong_device, one_login._wrong_name):
        d.clear()
    registry.ensure_admin_exists()
    for account, password, profiles in (("Asha", "asha-pw", ("Asha-HDFC", "Asha-SBI")), ("Ravi", "ravi-pw", ("Ravi",))):
        registry.add_account(account, password)
        for name in profiles:
            db.create_empty_db(f"{name}.db")
            with db.session_for(f"{name}.db") as s:
                CategoryRepository(s).ensure_defaults()
                AccountRepository(s).ensure_default()
                TransactionRepository(s).create(
                    date=date(2026, 12, 1), description=f"{name}'s rent", amount=100, transaction_type=TransactionType.expense,
                    category=CategoryRepository(s).add("Rent"), account=AccountRepository(s).resolve(None))
                s.commit()
            registry.add_user(name, f"{name}.db")
            registry.set_tenant_account(name, account)
    registry.set_active("Asha-HDFC")  # open on this computer
    yield synced
    one_login.begin(HERE, {})  # a test that called begin() itself leaves this thread looking like a phone
    with db._other_lock:
        for engine in db._other_engines.values():
            engine.dispose()
        db._other_engines.clear()


class Device:
    """A browser on another device (or this computer), through the real app."""

    def __init__(self, address):
        self.address, self.cookies, self.headers = address, {}, {}

    def call(self, method, path, body=None):
        sent = []
        headers = [(b"content-type", b"application/json")]
        headers += [(k.encode(), v.encode()) for k, v in self.headers.items()]
        if self.cookies:
            headers.append((b"cookie", "; ".join(f"{k}={v}" for k, v in self.cookies.items()).encode()))
        raw = json.dumps(body).encode() if body is not None else b""
        path, _, query = path.partition("?")
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
                 "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
                 "client": (self.address, 5000), "server": ("x", 8000), "headers": headers}

        received = []

        async def receive():
            if received:  # after the body, like a real connection: nothing until it closes
                await asyncio.Future()
            received.append(True)
            return {"type": "http.request", "body": raw, "more_body": False}

        async def send(message):
            sent.append(message)
        asyncio.run(main.app(scope, receive, send))
        status = sent[0]["status"]
        self.answer_headers = {k.decode(): v.decode() for k, v in sent[0]["headers"]}
        for name, value in sent[0]["headers"]:
            if name == b"set-cookie":
                key, _, rest = value.decode().partition("=")
                cookie = rest.split(";")[0]
                if cookie in ("", '""') or "Max-Age=0" in value.decode():
                    self.cookies.pop(key, None)
                else:
                    self.cookies[key] = cookie
        content = b"".join(m.get("body", b"") for m in sent[1:])
        try:
            return status, json.loads(content)
        except ValueError:
            return status, content

    def login(self, account, password):
        return self.call("POST", "/api/account/login", {"username": account, "password": password})[0]

    def open(self, profile, password=None):
        return self.call("POST", f"/api/users/{profile}/activate", {"password": password})[0]


def test_off_unless_asked_for():
    assert Settings(_env_file=None).share_on_wifi is False


def test_sharing_needs_no_lan_password(shared, monkeypatch):
    assert start.host() == "0.0.0.0"
    monkeypatch.setattr(start, "wifi_address", lambda: "192.168.0.50")
    port = start.settings.app_port
    shown = start.addresses(start.host())
    assert f"http://192.168.0.50:{port}" in shown and "log in with your account" in shown
    monkeypatch.setattr(start, "wifi_address", lambda: None)
    assert "isn't on a network" in start.addresses(start.host())
    monkeypatch.setattr(main.settings, "share_on_wifi", False)
    assert start.host() == "127.0.0.1" and "sharing is off" in start.addresses(start.host())


def test_other_devices_see_only_the_login_screen(shared):
    stranger = Device(PHONE)
    for path in ("/api/users", "/api/transactions", "/api/sync/config", "/api/phone_inbox", "/openapi.json", "/api/account/Asha/tenants"):
        assert stranger.call("GET", path) == (401, {"detail": "Log in first."}), path
    assert stranger.call("POST", "/api/transactions", {})[0] == 401
    assert stranger.call("GET", "/health")[0] == 200
    status, capabilities = stranger.call("GET", "/api/capabilities")
    assert status == 200 and set(capabilities) == {"read_only", "features", "can_close", "here"}
    assert capabilities["can_close"] is False  # only this computer may stop the app
    assert {a["username"] for a in stranger.call("GET", "/api/account")[1]} == {"Asha", "Ravi"}
    # This computer is never asked, and works in the profile open here.
    assert not one_login.begin(HERE, {}) and not one_login.begin("::1", {}) and registry.get_active() == "Asha-HDFC"
    assert one_login.begin(PHONE, {}) and registry.get_active() is None


def test_each_device_works_in_its_own_profile(shared):
    ravi, asha = Device(PHONE), Device(TABLET)
    assert ravi.login("Ravi", "ravi-pw") == 200
    assert ravi.call("GET", "/api/transactions") == (403, {"detail": "Open one of your profiles first."})
    assert ravi.open("Asha-HDFC") == 403  # not his
    assert ravi.open("Ravi") == 200
    assert [t["description"] for t in ravi.call("GET", "/api/transactions")[1]] == ["Ravi's rent"]
    assert asha.login("Asha", "asha-pw") == 200 and asha.open("Asha-SBI") == 200
    assert [t["description"] for t in asha.call("GET", "/api/transactions")[1]] == ["Asha-SBI's rent"]
    assert registry.stored_active() == "Asha-HDFC"  # this computer's profile didn't move

    # What a device adds goes into its own profile, and to that profile's Sheet.
    status, _ = ravi.call("POST", "/api/transactions", {"date": "2026-12-22", "description": "Chai", "amount": 20,
                                                       "transaction_type": "Expense", "category": "Food"})
    assert status == 200 and shared == [["Ravi"]]
    with db.session_for("Ravi.db") as s:
        assert {t.description for t in s.scalars(select(Transaction))} == {"Ravi's rent", "Chai"}
    with db.session_for("Asha-HDFC.db") as s:
        assert {t.description for t in s.scalars(select(Transaction))} == {"Asha-HDFC's rent"}

    assert ravi.call("POST", "/api/account/logout")[0] == 200
    assert ravi.call("GET", "/api/transactions")[0] == 401


def test_open_accounts_and_the_setup_password_let_no_other_device_in(shared):
    registry.add_account("Guest", None)  # no password yet: open on this computer only
    registry.add_account("New", "password")  # the one every account gets at setup
    phone = Device(PHONE)
    assert phone.login("Guest", "anything") == 403 and phone.login("New", "password") == 403
    assert phone.open("admin") == 403  # a profile without a password
    assert Device(HERE).login("Guest", "") == 200


def test_guessing_is_stopped(shared):
    phone, tablet = Device(PHONE), Device(TABLET)
    assert {phone.login("Asha", str(i)) for i in range(one_login.MAX_PER_DEVICE)} == {403}
    assert phone.login("Asha", "asha-pw") == 429  # even the right one, for a while
    assert phone.login("Nobody", "x") == 429
    assert tablet.login("Asha", "asha-pw") == 200  # another device isn't held back
    # Many devices guessing one account: that account waits, others don't.
    for i in range(one_login.MAX_PER_NAME):
        assert Device(f"192.168.1.{i}").login("Ravi", "wrong") in (403, 429)
    assert Device("192.168.2.1").login("Ravi", "ravi-pw") == 429
    assert Device("192.168.2.2").login("Asha", "asha-pw") == 200
    # This computer never is.
    assert {Device(HERE).login("Ravi", "wrong") for _ in range(30)} == {403}
    assert Device(HERE).login("Ravi", "ravi-pw") == 200


def test_no_password_yet_opens_nothing_for_other_devices(shared):
    """Admin, a profile or an account without a password: open on this
    computer only, also for the routes that change passwords or delete."""
    registry.add_account("Guest", None)
    registry.add_account("New", "password")
    ravi = Device(PHONE)
    assert ravi.login("Ravi", "ravi-pw") == 200
    assert ravi.call("DELETE", "/api/users/Asha-SBI", {"admin_password": None})[0] == 403
    assert registry.exists("Asha-SBI") and (db._db_path_for("Asha-SBI.db")).exists()
    assert ravi.call("POST", "/api/users/admin/set_password", {"new_password": "taken-now"})[0] == 403
    assert ravi.call("POST", "/api/account/Guest/set_password", {"new_password": "taken-now"})[0] == 403
    assert ravi.call("POST", "/api/account/New/set_password",
                     {"old_password": "password", "new_password": "taken-now"})[0] == 403
    assert not registry.has_password("admin")
    # Wrong guesses at a real password are limited like at login.
    registry.set_password("admin", "admin-pw")
    for i in range(one_login.MAX_PER_DEVICE):
        assert ravi.call("DELETE", "/api/users/Asha-SBI", {"admin_password": f"guess{i}"})[0] == 403
    assert ravi.call("DELETE", "/api/users/Asha-SBI", {"admin_password": "admin-pw"})[0] == 429
    # This computer keeps "no password yet = open".
    assert Device(HERE).call("POST", "/api/account/Guest/set_password", {"new_password": "guest-pw"})[0] == 200


def test_the_page_never_serves_files_outside_the_build(shared):
    if not main.FRONTEND_DIST.is_dir():
        pytest.skip("no frontend build")
    secret = main.FRONTEND_DIST.parent.parent / "backend" / "requirements.txt"
    for path in ("/../../backend/requirements.txt", "/" + secret.resolve().as_posix()):
        status, body = Device(PHONE).call("GET", path)
        assert status == 200 and b"fastapi" not in body and b"<html" in body.lower(), path


@pytest.fixture
def tabs(shared, monkeypatch):
    """Opening a profile here switches the database, not the real sync scheduler."""
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app.api import users
    monkeypatch.setattr(db, "engine", db.engine)
    monkeypatch.setattr(db, "SessionLocal", db.SessionLocal)
    engines = []

    def switch(db_file):
        engines.append(create_engine(f"sqlite:///{db._db_path_for(db_file)}", connect_args={"check_same_thread": False}))
        db.engine, db.SessionLocal = engines[-1], sessionmaker(bind=engines[-1], expire_on_commit=False)
    monkeypatch.setattr(users, "switch_active_db", switch)
    one, two = Device(HERE), Device(HERE)
    assert one.login("Asha", "asha-pw") == 200
    two.cookies = dict(one.cookies)  # the same browser
    yield one, two
    for engine in engines:
        engine.dispose()


def test_each_tab_on_this_computer_keeps_its_own_profile(shared, tabs):
    """Opening a profile in one tab moved every other tab there on its next refetch."""
    rent = lambda tab: [t["description"] for t in tab.call("GET", "/api/transactions")[1]]
    one, two = tabs
    status, opened = one.call("POST", "/api/users/Asha-SBI/activate", {})
    assert status == 200 and opened["tab_token"]
    one.headers["x-profile-token"] = opened["tab_token"]
    _, fresh = two.call("GET", "/api/users/tab")  # a new tab pins itself to what it shows
    assert fresh["profile"] == "Asha-SBI"

    status, opened = two.call("POST", "/api/users/Asha-HDFC/activate", {})
    two.headers["x-profile-token"] = opened["tab_token"]
    assert registry.stored_active() == "Asha-HDFC"
    assert rent(one) == ["Asha-SBI's rent"] and rent(two) == ["Asha-HDFC's rent"]
    assert [u["username"] for u in one.call("GET", "/api/users")[1] if u["is_active"]] == ["Asha-SBI"]

    # What tab one adds lands in its profile, and goes to that profile's Sheet.
    status, _ = one.call("POST", "/api/transactions", {"date": "2026-12-22", "description": "Chai", "amount": 20,
                                                      "transaction_type": "Expense", "category": "Food"})
    assert status == 200 and shared == [["Asha-SBI"]]
    with db.session_for("Asha-SBI.db") as s:
        assert {t.description for t in s.scalars(select(Transaction))} == {"Asha-SBI's rent", "Chai"}

    # A token that doesn't check out is ignored: the tab follows this computer.
    one.headers["x-profile-token"] = "Asha-SBI:9999999999:forged"
    assert rent(one) == ["Asha-HDFC's rent"]
    # Another device can't use the header: it still has to log in.
    stranger = Device(PHONE)
    stranger.headers["x-profile-token"] = opened["tab_token"]
    assert stranger.call("GET", "/api/transactions")[0] == 401


def test_two_tabs_can_be_logged_into_two_accounts(shared, tabs):
    """The account login was one cookie for the whole browser: logging into
    another account in one tab gave every tab that account's profiles."""
    one, two = tabs
    two.cookies = one.cookies  # the same browser, one cookie jar
    status, pinned = one.call("GET", "/api/account/tab")  # a tab opened before pins what it has
    assert status == 200
    one.headers["x-account-token"] = pinned["token"]

    status, ravi = two.call("POST", "/api/account/login", {"username": "Ravi", "password": "ravi-pw"})
    assert status == 200 and ravi["tab_token"]
    two.headers["x-account-token"] = ravi["tab_token"]
    assert one.call("GET", "/api/account/me")[1]["username"] == "Asha"
    assert two.call("GET", "/api/account/me")[1]["username"] == "Ravi"
    assert [p["name"] for p in one.call("GET", "/api/account_view")[1]["profiles"]] == ["Asha-HDFC", "Asha-SBI"]

    # Each opens only its own account's profiles, though the cookie is Ravi's now.
    assert one.open("Asha-SBI") == 200
    assert two.open("Ravi") == 200 and two.open("Asha-SBI") == 403

    # Logging out of one tab leaves the other logged in.
    assert two.call("POST", "/api/account/logout")[0] == 200
    two.headers.pop("x-account-token")
    assert two.call("GET", "/api/account/me")[0] == 401
    assert one.call("GET", "/api/account/me")[1]["username"] == "Asha"

    # Another device can't use the header; its login is its own cookie.
    stranger = Device(PHONE)
    stranger.headers["x-account-token"] = pinned["token"]
    assert stranger.call("GET", "/api/account/me")[0] == 401
    assert stranger.call("GET", "/api/account/tab")[0] == 401
    assert stranger.call("POST", "/api/account/login", {"username": "Ravi", "password": "ravi-pw"})[1]["tab_token"] is None


def test_a_tab_in_another_profile_syncs_that_profile(shared, tabs, monkeypatch):
    """Its sync status, Sync now and Settings were the open profile's: setting a
    Sheet there pointed this computer's sync at the other profile's Sheet."""
    from app.sync import scheduler
    for name in ("_current_spreadsheet_id", "_current_credentials_path", "_current_interval", "_status",
                 "_settings_engine", "_generation"):
        monkeypatch.setattr(scheduler, name, getattr(scheduler, name))
    one, two = tabs
    one.headers["x-profile-token"] = one.call("POST", "/api/users/Asha-SBI/activate", {})[1]["tab_token"]
    two.headers["x-profile-token"] = two.call("POST", "/api/users/Asha-HDFC/activate", {})[1]["tab_token"]
    scheduler._current_spreadsheet_id = "hdfc-sheet"  # what the open profile's sync uses
    scheduler._status = {**scheduler._NEVER_SYNCED, "state": "idle", "last_synced_at": "2026-12-23T10:00:00+00:00"}

    assert two.call("GET", "/api/sync/status")[1]["state"] == "idle"
    assert one.call("GET", "/api/sync/status")[1]["state"] == "not_configured"  # Asha-SBI has no Sheet

    assert one.call("POST", "/api/sync/spreadsheet_id", {"spreadsheet_id": "sbi-sheet"})[0] == 200
    assert scheduler._current_spreadsheet_id == "hdfc-sheet"  # this computer's sync didn't move
    assert one.call("GET", "/api/sync/config")[1]["google_spreadsheet_id"] == "sbi-sheet"
    assert two.call("GET", "/api/sync/config")[1]["google_spreadsheet_id"] == "hdfc-sheet"
    assert one.call("POST", "/api/sync/interval", {"seconds": 120})[0] == 200
    assert two.call("GET", "/api/sync/config")[1]["sync_interval_seconds"] != 120

    assert one.call("POST", "/api/sync/now")[1] == {"queued": True} and shared[-1] == ["Asha-SBI"]
    assert "error" in one.call("POST", "/api/sync/compact")[1]

    # A tab still in Asha-SBI that opens a profile: the scheduler reloads from
    # the profile now open, not from the tab's old one.
    outside = db.request_db.set("Asha-SBI.db")
    try:
        scheduler._load_settings_for_active_user()
    finally:
        db.request_db.reset(outside)
    assert scheduler._current_spreadsheet_id == "" and scheduler._settings_engine is db.engine


def test_another_device_sets_no_key_beyond_its_profile(shared):
    """Account keys are set on this computer only."""
    import json as _json
    key = _json.dumps({"type": "service_account", "project_id": "p", "private_key": "made-up",
                       "client_email": "reader@example.invalid"})
    ravi = Device(PHONE)
    assert ravi.login("Ravi", "ravi-pw") == 200
    assert ravi.call("POST", "/api/users/Ravi/activate", {})[0] == 200
    body = {"credentials_json": key}
    for role in ("writer", "reader"):
        assert ravi.call("POST", f"/api/sync/account_credentials/{role}", body)[0] == 403
        assert ravi.call("DELETE", f"/api/sync/account_credentials/{role}")[0] == 403
    assert ravi.call("POST", "/api/sync/reader_credentials", body)[0] == 200  # its own: fine


def test_another_device_tags_only_its_own_profiles(shared):
    ravi = Device(PHONE)
    assert ravi.login("Ravi", "ravi-pw") == 200
    assert ravi.call("PUT", "/api/users/Asha-SBI/tags", {"tags": ["mine"]})[0] == 403
    assert ravi.call("PUT", "/api/users/admin/tags", {"tags": ["mine"]})[0] == 403
    assert ravi.call("PUT", "/api/users/Ravi/tags", {"tags": ["home"]})[0] == 200
    assert registry.get_user("Asha-SBI").get("tags", []) == [] and registry.get_user("Ravi")["tags"] == ["home"]
    assert Device(HERE).call("PUT", "/api/users/Asha-SBI/tags", {"tags": ["family"]})[0] == 200  # this computer: any
    # A profile opened with its own password: that device may tag it.
    registry.set_password("admin", "admin-pw")
    laptop = Device(TABLET)
    assert laptop.open("admin", "admin-pw") == 200
    assert laptop.call("PUT", "/api/users/admin/tags", {"tags": ["setup"]})[0] == 200
    assert laptop.call("PUT", "/api/users/Ravi/tags", {"tags": ["nope"]})[0] == 403


def test_a_tab_in_another_profile_empties_its_own_trash(shared, tabs):
    """Its trash listed that profile's deleted rows, but Delete permanently
    looked them up in the profile open on this computer: "Transaction not found"."""
    one, two = tabs
    one.headers["x-profile-token"] = one.call("POST", "/api/users/Asha-SBI/activate", {})[1]["tab_token"]
    two.headers["x-profile-token"] = two.call("POST", "/api/users/Asha-HDFC/activate", {})[1]["tab_token"]
    _, added = one.call("POST", "/api/transactions", {"date": "2026-12-22", "description": "Chai", "amount": 20,
                                                     "transaction_type": "Expense", "category": "Food"})
    tid = added["transaction_id"]
    assert one.call("DELETE", f"/api/transactions/{tid}")[0] == 200
    assert [t["transaction_id"] for t in one.call("GET", "/api/transactions/trash")[1]] == [tid]
    status, body = one.call("DELETE", f"/api/transactions/{tid}/permanent")
    assert status == 200, body
    assert one.call("GET", "/api/transactions/trash")[1] == []
