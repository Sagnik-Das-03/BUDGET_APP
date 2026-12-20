import json
from types import SimpleNamespace

from app.api import docs_live
from app.main import app
from app.security.user_registry import UserRegistry


def test_repo_stats_count_the_real_source_tree():
    out = docs_live.repo_stats(SimpleNamespace(app=app))
    assert out["available"] is True
    files, fig = out["files"], out["figures"]
    assert files["backend/app/api/docs_live.py"] > 0
    assert any(f.startswith("frontend/src/") for f in files)
    assert fig["tables"] == 18 and fig["endpoints"] > 50 and fig["tests"] > 0
    assert fig["python_lines"] == sum(n for f, n in files.items() if f.startswith("backend/app/"))


def test_repo_stats_say_unavailable_without_a_source_tree(monkeypatch, tmp_path):
    # The Android host bundles only backend/app, so the page must keep its built-in figures.
    monkeypatch.setattr(docs_live, "REPO_ROOT", tmp_path)
    assert docs_live.repo_stats(SimpleNamespace(app=app)) == {"available": False}


def test_registry_graph_links_accounts_to_profiles_without_leaking_secrets(monkeypatch, tmp_path):
    reg = UserRegistry(tmp_path / "users_registry.yaml")
    reg.add_account("asha", password="secret-pass")
    reg.add_user("asha-sbi", "no-such-file-for-test.db")
    reg.set_tenant_account("asha-sbi", "asha")
    reg.add_user("admin", "also-missing-for-test.db", password="admin-pass")
    reg.set_active("asha-sbi")
    monkeypatch.setattr(docs_live, "registry", reg)

    out = docs_live.registry_graph()
    assert out["active"] == "asha-sbi"
    assert out["accounts"] == [{"name": "asha", "has_password": True, "deleted": False}]
    profiles = {p["name"]: p for p in out["profiles"]}
    assert profiles["asha-sbi"]["account"] == "asha" and profiles["asha-sbi"]["is_active"]
    assert profiles["admin"]["account"] is None and profiles["admin"]["is_admin"] and profiles["admin"]["has_password"]
    assert profiles["asha-sbi"]["db_exists"] is False and profiles["asha-sbi"]["rows"] == {}
    text = json.dumps(out)
    assert "password_hash" not in text and "secret-pass" not in text and "pbkdf2" not in text.lower()


def test_docs_are_for_the_admin_profile_only(monkeypatch, tmp_path):
    import pytest
    from fastapi import HTTPException

    from app.security import auth, user_registry

    reg = UserRegistry(tmp_path / "users_registry.yaml")
    reg.add_user("admin", "a.db")
    reg.add_user("asha-sbi", "b.db")
    monkeypatch.setattr(user_registry, "registry", reg)

    reg.set_active("asha-sbi")
    assert auth.is_admin_profile_active() is False
    with pytest.raises(HTTPException) as e:
        auth.require_admin_profile()
    assert e.value.status_code == 403

    reg.set_active("admin")
    assert auth.is_admin_profile_active() is True
    auth.require_admin_profile()  # no error

    # The phone: who is active is asked per browser, whatever the file says.
    reg.set_active_resolver(lambda: None)
    assert auth.is_admin_profile_active() is False
