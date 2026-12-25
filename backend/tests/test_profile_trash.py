"""A profile moved to the trash (Account settings): hidden everywhere, its
file kept and its name taken, restored by its own account only."""
from collections import defaultdict

from app.security import account_session, keys, one_login
from app.security.user_registry import registry
from app.sync import profiles as profile_sync
from tests.test_share_on_wifi import PHONE, Device
from tests.test_transfers import two, two_path  # noqa: F401  (the fixture)


def asha(monkeypatch):
    from app import main
    monkeypatch.setattr(main.settings, "share_on_wifi", True)
    monkeypatch.setattr(one_login, "_wrong_device", defaultdict(list))
    monkeypatch.setattr(one_login, "_wrong_name", defaultdict(list))
    monkeypatch.setattr(account_session, "_SECRET_PATH", two_path(monkeypatch) / "secret")
    monkeypatch.setattr(account_session, "_secret", None)
    here = Device(PHONE)  # another device: its tab has Asha-HDFC open
    assert here.login("Asha", "Asha-pw") == 200 and here.open("Asha-HDFC") == 200
    return here


def test_a_trashed_profile_is_hidden_everywhere_and_comes_back(two, monkeypatch):
    here = asha(monkeypatch)
    status, trash = here.call("POST", "/api/account_view/trash", {"profile": "Asha-SBI"})
    assert status == 200 and [t["name"] for t in trash] == ["Asha-SBI"]
    assert [u["username"] for u in registry.tenants_for_account("Asha")] == ["Asha-HDFC"]
    assert "Asha-SBI" not in {u["username"] for u in here.call("GET", "/api/users")[1]}
    assert [p["name"] for p in here.call("GET", "/api/account_view/sync")[1]] == ["Asha-HDFC"]
    assert here.open("Asha-SBI") == 404  # nothing opens it
    assert registry.exists("Asha-SBI") is False and registry.get_db_file("Asha-SBI") is None
    assert (two_path(monkeypatch) / "Asha-SBI.db").exists()  # its file is kept
    try:  # and its name stays taken
        registry.add_user("Asha-SBI", "other.db")
        raise AssertionError("a trashed profile's name was given away")
    except ValueError:
        pass

    # A key set while it was away reaches it when it comes back.
    keys.set_account_key("Asha", "writer", '{"type": "service_account", "project_id": "p", "private_key": "made-up", "client_email": "w@example.invalid"}')
    status, trash = here.call("POST", "/api/account_view/restore", {"profile": "Asha-SBI"})
    assert status == 200 and trash == []
    assert sorted(u["username"] for u in registry.tenants_for_account("Asha")) == ["Asha-HDFC", "Asha-SBI"]
    rows = {p["name"]: p for p in here.call("GET", "/api/account_view/sync")[1]}
    assert rows["Asha-SBI"]["keys"] == {"writer": "account", "reader": None}


def test_not_the_open_profile_nor_another_accounts(two, monkeypatch):
    here = asha(monkeypatch)
    assert here.call("POST", "/api/account_view/trash", {"profile": "Asha-HDFC"})[0] == 409  # open in this tab
    assert here.call("POST", "/api/account_view/trash", {"profile": "Ravi"})[0] == 404
    assert here.call("POST", "/api/account_view/restore", {"profile": "Asha-SBI"})[0] == 404  # not in the trash
    registry.set_active("Asha-SBI")  # open on this computer
    assert here.call("POST", "/api/account_view/trash", {"profile": "Asha-SBI"})[0] == 409
    assert "Asha-SBI" in {u["username"] for u in registry.list_users()}


def test_deleting_the_account_for_good_takes_its_trashed_profiles_too(two, monkeypatch):
    from app.api import account_login
    monkeypatch.setattr(account_login, "_require_admin", lambda password: None)
    registry.set_active("Ravi")
    registry.trash_user("Asha-SBI")
    account_login.delete_account("Asha")
    account_login.permanently_delete_account("Asha")
    assert not (two_path(monkeypatch) / "Asha-SBI.db").exists()
    assert not any(u["username"].startswith("Asha") for u in registry.list_users(include_trashed=True))


def test_each_profile_says_whose_keys_it_uses(two):
    keys.set_account_key("Asha", "reader", '{"type": "service_account", "project_id": "p", "private_key": "made-up", "client_email": "r@example.invalid"}')
    rows = {p["name"]: p["keys"] for p in profile_sync.status(registry.list_users())}
    assert rows["Asha-HDFC"] == rows["Asha-SBI"] == {"writer": None, "reader": "account"}
    assert rows["Ravi"] == {"writer": None, "reader": None}


def test_a_new_profile_gets_its_currency_colour_and_sheet_in_one_step(two, monkeypatch):
    from app.core import db
    from app.money import currency
    from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
    here = asha(monkeypatch)
    status, _ = here.call("POST", "/api/account/Asha/tenants", {
        "username": "Asha-Trips", "currency": "EUR", "color": "#123456", "spreadsheet_id": "sheet-trips"})
    assert status == 200
    user = registry.get_user("Asha-Trips")
    assert user["account"] == "Asha" and user["color"] == "#123456" and user["spreadsheet_id"] == "sheet-trips"
    with db.session_for(user["db_file"]) as s:
        assert currency.get(s).code == "EUR" and AppSettingRepository(s).get(SPREADSHEET_ID_KEY) == "sheet-trips"
    # Another profile's Sheet, a trashed profile's name or Sheet, an unknown currency: refused.
    assert here.call("POST", "/api/account/Asha/tenants", {"username": "Asha-Two", "spreadsheet_id": "sheet-trips"})[0] == 409
    registry.trash_user("Asha-Trips")
    assert here.call("POST", "/api/account/Asha/tenants", {"username": "Asha-Trips"})[0] == 409
    assert here.call("POST", "/api/account/Asha/tenants", {"username": "Asha-Two", "spreadsheet_id": "sheet-trips"})[0] == 409
    assert here.call("POST", "/api/account/Asha/tenants", {"username": "Asha-Two", "currency": "XYZ"})[0] == 400
    assert not registry.exists("Asha-Two")


def test_every_profile_is_in_an_account_but_admin(two, monkeypatch):
    """Profiles without an account are gone: one left over can't be opened, and
    only admin has a password of its own."""
    from app.core import db
    db.create_empty_db("Solo.db")
    registry.add_user("Solo", "Solo.db")  # an old one, in no account
    here = asha(monkeypatch)
    assert here.open("Solo") == 409
    assert here.call("POST", "/api/users/Asha-HDFC/set_password", {"new_password": "mine-only"})[0] == 409
    assert here.call("POST", "/api/users/Solo/clear_password", {})[0] in (404, 405)
    assert here.call("POST", "/api/users", {"username": "Solo2", "password": "pass"})[0] in (404, 405)
    assert not registry.exists("Solo2")
