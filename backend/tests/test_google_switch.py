"""Switching an account between a Google key and Google sign-in, both ways
(app/sync/google_switch.py, app/api/google_switch.py). Google is never
reached: the token exchange, the revoke and the Sheets services are replaced."""
import json
import time
import urllib.parse

import pytest
from cryptography.fernet import Fernet

from app.api import google_signin as signin_api
from app.api import google_switch as switch_api
from app.core import db
from app.repositories.app_settings import CREDENTIALS_PATH_KEY, SPREADSHEET_ID_KEY, AppSettingRepository
from app.security import credentials_crypto, google_signin, keys, two_step
from app.security.user_registry import registry
from app.sync import google_switch, new_sheets, scheduler
from tests.fakes import FakeGoogleSheetsService
from tests.test_google_signin import CLIENT, _id_token
from tests.test_share_on_wifi import HERE, PHONE, Device, shared  # noqa: F401  (the fixture)


def _key(email):
    return json.dumps({"type": "service_account", "project_id": "p", "private_key": "made-up", "client_email": email})


REAL_SYNC_ALL = google_switch.sync_all
OLD_KEY = _key("old-writer@p.iam.gserviceaccount.com")
NEW_KEY = _key("new-writer@p.iam.gserviceaccount.com")


class Google:
    """What the tests see of Google: the Sheets made and shared, the keys that
    open them, the sign-ins ended."""

    def __init__(self):
        self.signed_in = FakeGoogleSheetsService()
        self.opened, self.revoked, self.closed_to_key = [], [], set()
        self.email = "ravi@example.com"

    def service(self, text):
        if json.loads(text).get("type") == "authorized_user":
            return self.signed_in
        google = self

        class WithKey:
            def get_sheets(self, sheet):
                if sheet in google.closed_to_key:
                    raise PermissionError("not shared")
                google.opened.append(sheet)
                return []
        return WithKey()


@pytest.fixture
def google(shared, tmp_path, monkeypatch):
    """Ravi: a key account with an old Sheet; Google replaced."""
    monkeypatch.setattr(credentials_crypto, "CREDENTIALS_DIR", tmp_path / "credentials")
    monkeypatch.setattr(two_step.paths, "KEYS", tmp_path / "keys")
    monkeypatch.setattr(credentials_crypto, "_fernet", Fernet(Fernet.generate_key()))  # never this computer's key
    google_signin._pending.clear()
    google_switch._to_signin.clear()
    g = Google()
    monkeypatch.setattr(signin_api, "_sheets", g.service)
    monkeypatch.setattr(switch_api, "_sheets", g.service)
    monkeypatch.setattr(google_signin, "_exchange", lambda code, verifier, redirect, client: {
        "refresh_token": "refresh-1", "access_token": "a", "id_token": _id_token(g.email)})
    monkeypatch.setattr(google_signin, "_revoke", g.revoked.append)
    monkeypatch.setattr(google_switch, "sync_all", lambda account: [{"name": "Ravi", "error": "", "conflicts": 0}])
    google_signin.save_client(CLIENT)
    keys.set_account_key("Ravi", "writer", OLD_KEY)
    with db.session_for("Ravi.db") as s:
        AppSettingRepository(s).set(SPREADSHEET_ID_KEY, "old-sheet")
        s.commit()
    return g


def _ravi():
    here = Device(HERE)
    assert here.login("Ravi", "ravi-pw") == 200
    return here


def _sign_in(here):
    status, body = here.call("POST", "/api/google/start")
    assert status == 200, body
    state = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(body["url"]).query))["state"]
    return here.call("GET", f"/api/google/callback?state={state}&code=c")


def _setting(key):
    with db.session_for("Ravi.db") as s:
        return AppSettingRepository(s).get(key)


def test_key_to_sign_in_syncs_first_then_switches_only_when_google_answers(google):
    here = _ravi()
    assert here.call("POST", "/api/google/start")[0] == 409  # a key account, no switch asked
    assert here.call("POST", "/api/google_switch/to_signin", {"password": "wrong"})[0] == 403
    status, body = here.call("POST", "/api/google_switch/to_signin", {"password": "ravi-pw"})
    assert status == 200 and body["synced"] == [{"name": "Ravi", "error": "", "conflicts": 0}]
    assert registry.google_way("Ravi") == "key"  # not yet: only once Google says yes
    assert here.call("GET", "/api/google_switch")[1]["pending"] is True
    status, page = _sign_in(here)
    assert status == 200 and b"instead of its service account key" in page
    assert registry.google_way("Ravi") == "signin"
    # A new Sheet from the app's data; the old one kept, its key replaced by the sign-in.
    new = _setting(SPREADSHEET_ID_KEY)
    assert new in google.signed_in.spreadsheets and _setting(new_sheets.OLD_SHEET_KEY) == "old-sheet"
    writer = keys.account_key("Ravi", "writer")
    assert json.loads(credentials_crypto.read_service_account_text(writer))["type"] == "authorized_user"
    assert _setting(CREDENTIALS_PATH_KEY) == writer
    assert here.call("GET", "/api/google_switch")[1]["pending"] is False


def test_key_to_sign_in_stops_while_a_profile_couldnt_sync_or_has_conflicts(google, monkeypatch):
    monkeypatch.setattr(google_switch, "sync_all", REAL_SYNC_ALL)  # with the scheduler's answers replaced below
    here = _ravi()
    monkeypatch.setattr(scheduler, "sync_profile", lambda name: "Google said 403")
    status, body = here.call("POST", "/api/google_switch/to_signin", {"password": "ravi-pw"})
    assert status == 409 and "Ravi: Google said 403" in body["detail"]
    monkeypatch.setattr(scheduler, "sync_profile", lambda name: None)
    monkeypatch.setattr(google_switch, "_conflicts", lambda user: 2)
    status, body = here.call("POST", "/api/google_switch/to_signin", {"password": "ravi-pw"})
    assert status == 409 and "2 conflict(s)" in body["detail"]
    assert not google_switch.signin_pending("Ravi") and registry.google_way("Ravi") == "key"


def test_a_cancelled_switch_leaves_the_key(google):
    here = _ravi()
    assert here.call("POST", "/api/google_switch/to_signin", {"password": "ravi-pw"})[0] == 200
    assert here.call("POST", "/api/google_switch/cancel")[0] == 200
    assert here.call("POST", "/api/google/start")[0] == 409
    assert registry.google_way("Ravi") == "key" and _setting(SPREADSHEET_ID_KEY) == "old-sheet"


def _as_signin_account(here, google):
    assert here.call("POST", "/api/google_switch/to_signin", {"password": "ravi-pw"})[0] == 200
    assert _sign_in(here)[0] == 200
    return _setting(SPREADSHEET_ID_KEY)


def test_sign_in_to_key_keeps_the_same_sheets(google):
    here = _ravi()
    sheet = _as_signin_account(here, google)
    status, body = here.call("POST", "/api/google_switch/to_key", {"password": "ravi-pw", "key": NEW_KEY})
    assert status == 200 and body == {"moved": ["Ravi"], "way": "key"}
    assert (sheet, "new-writer@p.iam.gserviceaccount.com", "writer") in google.signed_in.shares
    assert google.opened == [sheet]  # the key proved it can open it first
    assert _setting(SPREADSHEET_ID_KEY) == sheet  # nothing copied, nothing new
    writer = keys.account_key("Ravi", "writer")
    assert json.loads(credentials_crypto.read_service_account_text(writer))["client_email"].startswith("new-writer")
    assert registry.google_way("Ravi") == "key" and google.revoked == ["refresh-1"]


def test_sign_in_to_key_changes_nothing_if_the_key_cant_open_a_sheet(google):
    here = _ravi()
    sheet = _as_signin_account(here, google)
    google.closed_to_key.add(sheet)
    status, body = here.call("POST", "/api/google_switch/to_key", {"password": "ravi-pw", "key": NEW_KEY})
    assert status == 409 and "can't open Ravi's Sheet" in body["detail"]
    assert registry.google_way("Ravi") == "signin" and google_signin.signed_in_as("Ravi") == "ravi@example.com"
    assert google.revoked == []
    status, body = here.call("POST", "/api/google_switch/to_key", {"password": "ravi-pw", "key": '{"type": "x"}'})
    assert status == 409 and "service account" in body["detail"]


def test_the_sign_in_isnt_ended_at_google_while_another_account_uses_it(google, monkeypatch):
    here = _ravi()
    _as_signin_account(here, google)
    monkeypatch.setattr(google_signin, "same_google", lambda account: ["Asha"])
    assert here.call("POST", "/api/google_switch/to_key", {"password": "ravi-pw", "key": NEW_KEY})[0] == 200
    assert google.revoked == [] and registry.google_way("Ravi") == "key"


def test_switching_needs_this_computer_the_password_and_the_two_step_code(google):
    phone = Device(PHONE)
    assert phone.login("Ravi", "ravi-pw") == 200
    assert phone.call("POST", "/api/google_switch/to_signin", {"password": "ravi-pw"})[0] == 403
    here = _ravi()
    two_step.begin(two_step.account("Ravi"), "Ravi")
    secret = two_step._pending[two_step.account("Ravi")][0]
    two_step.confirm(two_step.account("Ravi"), two_step.code_at(secret, int(time.time() // 30)))
    status, body = here.call("POST", "/api/google_switch/to_signin", {"password": "ravi-pw"})
    assert status == 401 and body["detail"] == two_step.CODE_NEEDED
    code = two_step.code_at(secret, int(time.time() // 30) + 1)
    assert here.call("POST", "/api/google_switch/to_signin", {"password": "ravi-pw", "code": code})[0] == 200


def test_a_failed_sync_shows_our_words_not_the_error(monkeypatch):
    """The exception's text (paths, library details) stays in the log."""
    from app.core import errors
    from app.sync import scheduler
    monkeypatch.setattr(google_switch, "profiles", lambda account: [{"name": "p1", "sheet": "s"}])
    monkeypatch.setattr(google_switch.registry, "stored_active", lambda: "other")
    monkeypatch.setattr(google_switch.registry, "get_user", lambda name: None)

    def broken(name):
        raise FileNotFoundError(r"C:\Users\someone\data\p1.db")
    monkeypatch.setattr(scheduler, "sync_profile", broken)
    assert REAL_SYNC_ALL("acct") == [{"name": "p1", "error": errors.SOMETHING, "conflicts": 0}]
