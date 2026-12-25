"""The profile list is kept in each profile's own database too
(app/security/registry_copy.py), and rebuilt from them when the file is lost
or broken; a forgotten password is reset on this computer (cli reset-password)."""
import json

import pytest
from typer.testing import CliRunner

from app import cli
from app.core import db
from app.security import registry_copy
from app.security.user_registry import UserRegistry


@pytest.fixture()
def reg(tmp_path, monkeypatch):
    """Asha's two profiles (one coloured and tagged), a profile of its own,
    and admin, each in a database in tmp_path."""
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    monkeypatch.setattr(registry_copy, "_written", {})
    r = UserRegistry(tmp_path / "users_registry.yaml")
    r.after_save = lambda data: registry_copy.write(data, db._db_path_for)
    r.ensure_admin_exists()
    r.set_password("admin", "admin-pw")
    r.add_account("Asha", "asha-pw")
    for name in ("admin", "Asha-HDFC", "Asha-SBI", "Solo"):
        db.create_empty_db(f"{name}.db")
        if name != "admin":
            r.add_user(name, f"{name}.db", "solo-pw" if name == "Solo" else None)
    for name in ("Asha-HDFC", "Asha-SBI"):
        r.set_tenant_account(name, "Asha")
    r.set_spreadsheet_id("Asha-HDFC", "s1")
    r.set_color("Asha-HDFC", "#12ab9f")
    r.set_tags("Asha-HDFC", ["family"])
    return r


def test_a_lost_profile_list_comes_back_from_the_databases(reg):
    before = reg._load()
    reg.path.unlink()
    assert sorted(registry_copy.rebuild(reg.path, reg.path.parent)) == ["Asha-HDFC", "Asha-SBI", "Solo", "admin"]
    after = reg._load()
    assert {u["username"]: u for u in after["users"]} == {u["username"]: u for u in before["users"]}
    assert after["accounts"] == before["accounts"] and after["active"] == "admin"
    assert reg.verify_account_password("Asha", "asha-pw") and reg.verify_password("Solo", "solo-pw")
    assert reg.verify_password("admin", "admin-pw")


def test_a_broken_one_is_kept_aside_and_rebuilt(reg):
    reg.path.write_text("users: [unclosed", encoding="utf-8")
    assert len(registry_copy.rebuild(reg.path, reg.path.parent)) == 4
    assert reg.path.with_name("users_registry.yaml.broken").read_text(encoding="utf-8") == "users: [unclosed"
    assert registry_copy.rebuild(reg.path, reg.path.parent) == []  # a good file is left alone


def test_each_change_reaches_the_databases(reg):
    def kept(name):
        with db.session_for(f"{name}.db") as s:
            from app.repositories.app_settings import AppSettingRepository
            return json.loads(AppSettingRepository(s).get(registry_copy.KEY))

    reg.set_account_password("Asha", "new-pw")
    new_hash = reg.get_account("Asha")["password_hash"]
    assert kept("Asha-HDFC")["account"]["password_hash"] == kept("Asha-SBI")["account"]["password_hash"] == new_hash
    reg.rename_user("Asha-SBI", "Asha-Savings")
    assert kept("Asha-SBI")["user"]["username"] == "Asha-Savings"  # the file keeps its name
    assert kept("Solo")["account"] is None


def test_a_forgotten_password_is_reset_here(reg, monkeypatch):
    monkeypatch.setattr(cli, "registry", reg)
    run = lambda *args, typed="": CliRunner().invoke(cli.app, ["reset-password", *args], input=typed)

    done = run("Asha", typed="fresh-pw\nfresh-pw\n")
    assert done.exit_code == 0 and reg.verify_account_password("Asha", "fresh-pw")
    assert "fresh-pw" not in done.output  # never shown
    assert run("admin", typed="admin-new\nadmin-new\n").exit_code == 0 and reg.verify_password("admin", "admin-new")

    # A profile logs in with its account's password: reset the account instead.
    refused = run("Asha-HDFC")
    assert refused.exit_code == 1 and "reset 'Asha' instead" in refused.output
    assert run("Solo", typed="solo-new\nsolo-new\n").exit_code == 1 and not reg.verify_password("Solo", "solo-new")
    assert run("Nobody").exit_code == 1
    assert run("Asha", typed="abc\nabc\n").exit_code == 1 and reg.verify_account_password("Asha", "fresh-pw")
