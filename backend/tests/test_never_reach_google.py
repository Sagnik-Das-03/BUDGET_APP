"""Tests can't reach this install's data or its Google sheets (app/core/config.py).
A test once published its throwaway registry to the real manifest, and the
phone lost every profile."""
from pathlib import Path

import pytest

from app.core import config
from app.sheets.adapter import GoogleSheetsService
from app.security.user_registry import REGISTRY_PATH
from app.sync import scheduler

REPO_BACKEND = Path(__file__).resolve().parents[1]


def test_tests_get_an_empty_home_of_their_own():
    assert config.UNDER_TEST
    assert REPO_BACKEND not in config.BASE_DIR.resolve().parents and config.BASE_DIR.resolve() != REPO_BACKEND
    assert not (config.BASE_DIR / ".env").exists()  # backend/.env names the real sheets
    assert REGISTRY_PATH.parent.parent == config.BASE_DIR


def test_no_real_sheet_is_named():
    assert config.settings.viewer_manifest_spreadsheet_id == ""
    assert not hasattr(config.settings, "google_service_account_key_path")  # there is no default key


def test_a_real_sheets_client_cannot_be_built():
    with pytest.raises(RuntimeError, match="never reach Google"):
        GoogleSheetsService("any-key.json")


def test_only_this_installs_registry_is_published(tmp_path, monkeypatch):
    """Even with a manifest named, a stand-in registry (what tests use) is
    never published."""
    called = []
    monkeypatch.setattr(config.settings, "viewer_manifest_spreadsheet_id", "manifest")
    monkeypatch.setattr(scheduler, "phone_list_sheets", lambda: object())
    monkeypatch.setattr(scheduler, "regenerate_viewer_manifest", lambda *a: called.append("viewers"))
    monkeypatch.setattr(scheduler, "regenerate_registry_backup", lambda *a: called.append("backup"))
    monkeypatch.setattr(scheduler.registry, "path", tmp_path / "users_registry.yaml")
    scheduler.publish_viewer_manifest()
    assert called == []
    monkeypatch.setattr(scheduler.registry, "path", REGISTRY_PATH)
    scheduler.publish_viewer_manifest()
    assert called == ["viewers", "backup"]
