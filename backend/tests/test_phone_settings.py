"""Settings made on the desktop reach the phone through the Sheets: the
Config tab is written again when only a setting changed, and holds the
sections the phone reads (tests/test_android_host.py checks the phone side)."""
import ast
from datetime import date
from pathlib import Path

from app.api.appearance import PALETTE_SETTING_KEYS
from app.money import balances
from app.repositories.app_settings import AppSettingRepository
from app.sync import engine as engine_mod
from app.sync.engine import run_sync_cycle

SPREADSHEET_ID = "fake-id"
PHONE = Path(__file__).resolve().parents[2] / "android" / "app" / "src" / "main" / "python" / "viewers.py"


def _phone_constant(name: str) -> dict:
    tree = ast.parse(PHONE.read_text(encoding="utf-8"))
    return next(ast.literal_eval(node.value) for node in tree.body
                if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == name)


def test_a_setting_alone_rewrites_the_config_tab(session, sheets, monkeypatch):
    writes = []
    real = sheets.clear_and_write
    monkeypatch.setattr(sheets, "clear_and_write", lambda sid, tab, rows: (writes.append(tab), real(sid, tab, rows)))

    run_sync_cycle(session, sheets, SPREADSHEET_ID)  # the first one writes every tab
    writes.clear()
    run_sync_cycle(session, sheets, SPREADSHEET_ID)
    assert "Config" not in writes  # nothing changed: no Google call for it

    AppSettingRepository(session).set(PALETTE_SETTING_KEYS["income"], "#112233")
    balances.record(session, "Primary", date(2026, 9, 1), 12000)
    session.commit()
    summary = run_sync_cycle(session, sheets, SPREADSHEET_ID)

    assert writes.count("Config") == 1 and not summary["errors"]
    rows = sheets.get_rows(SPREADSHEET_ID, "Config")
    assert ["income", "#112233"] in rows
    assert any(r[:2] == ["Primary", "2026-09-01"] for r in rows)


def test_the_config_tab_has_the_sections_the_phone_reads(session, sheets, monkeypatch):
    """Renaming a title or header on one side only would quietly stop it reaching the phone."""
    monkeypatch.setattr(engine_mod.reports_mod, "regenerate_all", lambda *a, **k: {})
    run_sync_cycle(session, sheets, SPREADSHEET_ID)
    rows = [r[0] if r else "" for r in sheets.get_rows(SPREADSHEET_ID, "Config")]

    headers = _phone_constant("WHOLE_HEADERS")
    for title, section in _phone_constant("WHOLE_SECTIONS").items():
        at = rows.index(title)
        assert rows[at + 1] == headers[section]
        # before Category Groups: an older phone reads anything after Saved Views as saved views
        assert at < rows.index("Category Groups")
