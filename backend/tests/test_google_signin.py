"""Google sign-in for an account admin made to use it (app/security/google_signin.py):
the choice when making an account, the sign-in client, signing in on this
computer, a new Sheet per profile, signing out. Google itself is never reached:
the token exchange and the Sheets service are replaced."""
import base64
import json
import urllib.parse

import pytest
from sqlalchemy import select

from app.api import google_signin as api
from app.core import db
from app.models import Transaction
from app.models.choices import SyncStatus
from app.repositories.app_settings import CREDENTIALS_PATH_KEY, SPREADSHEET_ID_KEY, AppSettingRepository
from app.security import credentials_crypto, google_signin, keys
from app.sheets import adapter
from app.security.user_registry import registry
from app.sync import new_sheets
from tests.fakes import FakeGoogleSheetsService
from tests.test_share_on_wifi import HERE, PHONE, Device, shared  # noqa: F401  (the fixture)

CLIENT = json.dumps({"installed": {"client_id": "123-abc.apps.googleusercontent.com", "client_secret": "s3cret-value",
                                   "redirect_uris": ["http://localhost"]}})


def _id_token(email):
    part = base64.urlsafe_b64encode(json.dumps({"email": email}).encode()).rstrip(b"=").decode()
    return f"x.{part}.y"


@pytest.fixture
def google(shared, tmp_path, monkeypatch):
    """Ravi signs in with Google; its keys and the client in a folder of their own."""
    monkeypatch.setattr(credentials_crypto, "CREDENTIALS_DIR", tmp_path / "credentials")
    google_signin._pending.clear()
    data = registry._load()
    next(a for a in data["accounts"] if a["username"] == "Ravi")["google"] = "signin"
    registry._save(data)
    sheets = FakeGoogleSheetsService()
    monkeypatch.setattr(api, "_sheets", lambda text: sheets)
    exchanged = []

    def exchange(code, verifier, redirect, client):
        exchanged.append((code, verifier, redirect))
        return {"refresh_token": "refresh-1", "access_token": "a", "id_token": _id_token("ravi@example.com")}
    monkeypatch.setattr(google_signin, "_exchange", exchange)
    return sheets, exchanged


def _signed_in_device():
    here = Device(HERE)
    assert here.login("Ravi", "ravi-pw") == 200
    return here


def _start(here):
    status, body = here.call("POST", "/api/google/start")
    assert status == 200, body
    return dict(urllib.parse.parse_qsl(urllib.parse.urlparse(body["url"]).query))


def test_admin_chooses_the_way_when_making_an_account(shared, tmp_path, monkeypatch):
    monkeypatch.setattr(credentials_crypto, "CREDENTIALS_DIR", tmp_path / "credentials")
    here = Device(HERE)
    # Not before the sign-in client is there: nobody could sign in.
    status, body = here.call("POST", "/api/account", {"username": "Meera", "google": "signin"})
    assert status == 409 and "sign-in client" in body["detail"] and not registry.get_account("Meera")
    google_signin.save_client(CLIENT)
    assert here.call("POST", "/api/account", {"username": "Meera", "google": "signin"})[0] == 200
    assert here.call("POST", "/api/account", {"username": "Kabir"})[0] == 200
    assert here.call("POST", "/api/account", {"username": "Zoya", "google": "both"})[0] == 422
    assert (registry.google_way("Meera"), registry.google_way("Kabir"), registry.google_way("Asha")) == ("signin", "key", "key")
    with pytest.raises(ValueError):
        registry.add_account("Odd", google="maybe")


def test_the_account_page_is_told_which_way(google):
    here = _signed_in_device()
    assert here.call("GET", "/api/account/me")[1]["google"] == "signin"


def test_the_sign_in_client_is_checked_and_kept_encrypted(google, monkeypatch):
    here = Device(HERE)
    # Like Backups: admin, on this computer; no second password to type.
    monkeypatch.setattr(api, "is_admin_profile_active", lambda: False)
    assert here.call("POST", "/api/google/client", {"text": CLIENT})[0] == 403
    monkeypatch.setattr(api, "is_admin_profile_active", lambda: True)
    assert Device(PHONE).call("POST", "/api/google/client", {"text": CLIENT})[0] in (401, 403)  # another device
    status, body = here.call("POST", "/api/google/client", {"text": json.dumps({"web": {"client_id": "x"}})})
    assert status == 400 and "Desktop app" in body["detail"]
    assert here.call("POST", "/api/google/client", {"text": CLIENT}) == (200, {"configured": True, "client": "123-abc.apps…"})
    stored = (credentials_crypto.CREDENTIALS_DIR / "google_client.enc").read_bytes()
    assert b"s3cret-value" not in stored
    assert google_signin.read_client()["client_secret"] == "s3cret-value"
    assert here.call("DELETE", "/api/google/client")[1]["configured"] is False


def test_signing_in_needs_the_client_this_computer_and_a_sign_in_account(google):
    here = _signed_in_device()
    status, body = here.call("POST", "/api/google/start")
    assert status == 409 and "Admin page" in body["detail"]
    google_signin.save_client(CLIENT)
    phone = Device(PHONE)
    assert phone.login("Ravi", "ravi-pw") == 200
    assert phone.call("POST", "/api/google/start")[0] == 403  # Google sends the browser back to 127.0.0.1
    asha = Device(HERE)
    assert asha.login("Asha", "asha-pw") == 200
    assert asha.call("POST", "/api/google/start")[0] == 409  # a key account


def test_the_sign_in_address_asks_only_for_its_own_files_with_pkce(google):
    google_signin.save_client(CLIENT)
    asked = _start(_signed_in_device())
    assert asked["client_id"] == "123-abc.apps.googleusercontent.com"
    assert asked["redirect_uri"].startswith("http://127.0.0.1:") and asked["redirect_uri"].endswith("/api/google/callback")
    assert asked["scope"].split() == adapter.SIGNIN_SCOPES and "spreadsheets" not in asked["scope"]
    assert asked["code_challenge_method"] == "S256" and asked["access_type"] == "offline" and len(asked["state"]) > 20


def test_signing_in_gives_every_profile_a_new_sheet_filled_from_the_app(google):
    sheets, exchanged = google
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    asked = _start(here)
    status, page = here.call("GET", f"/api/google/callback?state={asked['state']}&code=the-code")
    assert status == 200 and b"Signed in with Google" in page
    assert exchanged and exchanged[0][0] == "the-code" and exchanged[0][2] == asked["redirect_uri"]
    # The sign-in is the account's writer: its profile syncs with it.
    writer = keys.account_key("Ravi", "writer")
    info = json.loads(credentials_crypto.read_service_account_text(writer))
    assert info["type"] == "authorized_user" and info["refresh_token"] == "refresh-1"
    assert b"refresh-1" not in open(writer, "rb").read()
    assert google_signin.signed_in_as("Ravi") == "ravi@example.com"
    with db.session_for("Ravi.db") as s:
        settings = AppSettingRepository(s)
        assert settings.get(CREDENTIALS_PATH_KEY) == writer
        new = settings.get(SPREADSHEET_ID_KEY)
        assert new in sheets.spreadsheets and sheets.spreadsheets[new] == "Budget Tracker - Ravi"
        assert {t.sync_status for t in s.scalars(select(Transaction))} == {SyncStatus.pending}
    assert registry.get_user("Ravi")["spreadsheet_id"] == new
    # Done once: asking again makes nothing, and the same answer can't be used twice.
    assert here.call("POST", "/api/google/sheets") == (200, {"made": [], "shared": []})
    assert here.call("GET", "/api/google/me")[1] == {
        "account": "Ravi", "configured": True, "email": "ravi@example.com", "signed_in": True, "without_sheet": [],
        "not_shared": [], "same_google": []}
    status, page = here.call("GET", f"/api/google/callback?state={asked['state']}&code=again")
    assert status == 400 and b"expired" in page
    # Asha's profiles weren't touched.
    assert not any("Asha" in t for t in sheets.spreadsheets.values())


def test_the_old_sheet_is_remembered(google):
    with db.session_for("Ravi.db") as s:
        AppSettingRepository(s).set(SPREADSHEET_ID_KEY, "old-sheet")
        s.commit()
    sheets, _ = google
    made = new_sheets.give_new_sheets("Ravi", "ravi@example.com", sheets)
    assert made == ["Ravi"]
    with db.session_for("Ravi.db") as s:
        assert AppSettingRepository(s).get(new_sheets.OLD_SHEET_KEY) == "old-sheet"


def test_google_saying_no_changes_nothing(google):
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    asked = _start(here)
    status, page = here.call("GET", f"/api/google/callback?state={asked['state']}&error=access_denied")
    assert status == 400 and b"access_denied" in page
    assert keys.account_key("Ravi", "writer") is None


def test_signing_out_takes_the_sign_in_from_every_profile(google):
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    asked = _start(here)
    here.call("GET", f"/api/google/callback?state={asked['state']}&code=c")
    assert here.call("POST", "/api/google/signout") == (200, {"profiles": ["Ravi"]})
    assert google_signin.signed_in_as("Ravi") is None
    with db.session_for("Ravi.db") as s:
        assert AppSettingRepository(s).get(CREDENTIALS_PATH_KEY) is None


def test_a_sign_in_file_makes_user_credentials_without_reaching_google():
    creds = adapter.credentials_from({"type": "authorized_user", "client_id": "c", "client_secret": "s",
                                      "refresh_token": "r", "scopes": adapter.SIGNIN_SCOPES})
    assert creds.refresh_token == "r" and not hasattr(creds, "service_account_email")


def test_the_token_exchange_never_runs_in_tests():
    with pytest.raises(RuntimeError, match="never reach Google"):
        google_signin._exchange("c", "v", "r", {"client_id": "i", "client_secret": "s"})


def test_a_key_name_cannot_leave_the_credentials_folder(google):
    with pytest.raises(ValueError):
        keys.save("../outside", CLIENT, signin=True)
    with pytest.raises(ValueError):
        keys.stored("../../x")


def test_a_failed_sheet_shows_no_error_text(google, monkeypatch):
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    asked = _start(here)

    def boom(*a):
        raise RuntimeError("secret detail from deep inside")
    monkeypatch.setattr(new_sheets, "give_new_sheets", boom)
    status, page = here.call("GET", f"/api/google/callback?state={asked['state']}&code=c")
    assert status == 400 and b"Make their Sheets" in page and b"secret detail" not in page
    assert google_signin.signed_in_as("Ravi") == "ravi@example.com"


READER = json.dumps({"type": "service_account", "project_id": "p", "private_key": "made-up",
                     "client_email": "reader@example.invalid"})


def _sign_in(here):
    asked = _start(here)
    assert here.call("GET", f"/api/google/callback?state={asked['state']}&code=c")[0] == 200


def test_the_phone_key_can_read_the_new_sheets(google):
    """The phone never signs in: each new Sheet is shared, read-only, with the view-only key."""
    sheets, _ = google
    keys.set_account_key("Ravi", "reader", READER)
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    _sign_in(here)
    with db.session_for("Ravi.db") as s:
        new = AppSettingRepository(s).get(SPREADSHEET_ID_KEY)
    assert sheets.shares == [(new, "reader@example.invalid", "reader")]
    assert here.call("GET", "/api/google/me")[1]["not_shared"] == []
    # Done once.
    assert here.call("POST", "/api/google/sheets")[1] == {"made": [], "shared": []}
    assert len(sheets.shares) == 1


def test_a_phone_key_set_later_is_shared_the_sheets(google):
    sheets, _ = google
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    _sign_in(here)
    assert sheets.shares == []
    keys.set_account_key("Ravi", "reader", READER)
    assert here.call("GET", "/api/google/me")[1]["not_shared"] == ["Ravi"]
    assert api.share_now("Ravi") == ["Ravi"]
    assert sheets.shares[0][1:] == ("reader@example.invalid", "reader")
    assert api.share_now("Ravi") == []
    # Another key: shared again with that one.
    keys.set_account_key("Ravi", "reader", READER.replace("reader@", "other@"))
    assert api.share_now("Ravi") == ["Ravi"] and sheets.shares[-1][1] == "other@example.invalid"


def test_the_phone_is_told_whose_sign_in_made_each_sheet(google):
    google_signin.save_client(CLIENT)
    _sign_in(_signed_in_device())
    sent = keys.for_phone(["Ravi"])
    assert [(p["username"], p.get("google")) for p in sent["registry"]["profiles"]] == [("Ravi", "ravi@example.com")]
    assert "google" not in json.dumps(keys.for_phone(["Asha"])["registry"]["profiles"])


def test_the_profiles_table_says_the_account_signs_in_with_google(google):
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    _sign_in(here)
    rows = here.call("GET", "/api/account_view/sync")[1]
    rows = rows["profiles"] if isinstance(rows, dict) else rows
    assert [(r["name"], r["google"], r["keys"]["writer"]) for r in rows] == [("Ravi", "signin", "account")]


def test_a_sign_in_link_counts_only_in_the_browser_that_started_it(google):
    """Someone else's sign-in link, opened here, can't put this browser's
    Google account into their app account (or the other way round)."""
    google_signin.save_client(CLIENT)
    asked = _start(_signed_in_device())
    other = Device(HERE)  # another browser: logged in, but it didn't start this one
    assert other.login("Ravi", "ravi-pw") == 200
    status, page = other.call("GET", f"/api/google/callback?state={asked['state']}&code=c")
    assert status == 400 and b"started in this browser" in page
    assert google_signin.signed_in_as("Ravi") is None


def test_signing_out_ends_the_sign_in_at_google(google, monkeypatch):
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    _sign_in(here)
    ended = []
    monkeypatch.setattr(google_signin, "_revoke", ended.append)
    assert here.call("POST", "/api/google/signout")[0] == 200
    assert ended == ["refresh-1"] and google_signin.signed_in_as("Ravi") is None


def test_signing_out_offline_still_forgets_it_here(google):
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    _sign_in(here)
    # _revoke can't reach Google (here: never under tests): forgotten here all the same.
    assert here.call("POST", "/api/google/signout") == (200, {"profiles": ["Ravi"]})
    assert google_signin.signed_in_as("Ravi") is None


def test_signing_out_signs_out_every_app_account_on_that_google_account(google, monkeypatch):
    """Google ends the app's access for the whole Google account: the screen
    warns (same_google), then every app account on it is signed out here too."""
    google_signin.save_client(CLIENT)
    here = _signed_in_device()
    _sign_in(here)
    same = json.dumps({"type": "authorized_user", "client_id": "c", "client_secret": "s", "refresh_token": "refresh-2",
                       "email": "ravi@example.com"})
    keys.set_account_signin("Asha", same)
    assert here.call("GET", "/api/google/me")[1]["same_google"] == ["Asha"]
    ended = []
    monkeypatch.setattr(google_signin, "_revoke", ended.append)
    status, body = here.call("POST", "/api/google/signout")
    assert status == 200 and ended == ["refresh-1"] and "Ravi" in body["profiles"]
    assert google_signin.signed_in_as("Ravi") is None and google_signin.signed_in_as("Asha") is None


def test_the_account_list_says_how_each_reaches_google(google):
    def listed():
        return {a["username"]: (a["google"], a["phone_key"]) for a in Device(HERE).call("GET", "/api/account")[1]}
    assert listed()["Ravi"] == ("signin", False) and listed()["Asha"] == ("key", False)
    keys.set_account_key("Ravi", "reader", READER)
    assert listed()["Ravi"] == ("signin", True)
