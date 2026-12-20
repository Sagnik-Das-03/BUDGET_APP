"""The Google Sheet part of the live schema page."""
import json
from datetime import date

import pytest
from fastapi import HTTPException

from app.api import schema
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.saved_views import SavedViewRepository
from app.repositories.transactions import TransactionRepository
from app.sheets import layout
from app.sync.engine import run_sync_cycle
from app.sync.reports import NOTE
from app.core.utils import period_key_for


@pytest.fixture()
def synced(session, sheets):
    """A Sheet with every kind of tab, as the app writes it."""
    today = date.today()
    category = CategoryRepository(session).get_by_name("RENT")
    for day in (today, date(today.year - 1, 4, 3)):
        TransactionRepository(session).create(date=day, description="Secret rent", amount=900.0, transaction_type=TransactionType.expense,
                                              category=category, account=AccountRepository(session).get_or_create("Primary"))
    BudgetRepository(session).set_goal(category, 1000)
    SavedViewRepository(session).create("Rents", json.dumps({"category": ["RENT"]}))
    session.commit()
    assert not run_sync_cycle(session, sheets, "s")["errors"]
    sheets.create_sheet("s", "Holiday")
    sheets.values["Holiday"] = [["Lisbon"], ["secret plan"]]
    return sheets


def described(sheets):
    return {t: layout.describe(t, 40, 16, rows[:20], NOTE) for t, rows in sheets.values.items()}


def test_every_tab_is_recognised(synced):
    today = date.today()
    assert {t: d["kind"] for t, d in described(synced).items()} == {
        "Transactions": "transactions", "Dashboard": "dashboard", "Config": "config", "Yearly Summary": "yearly",
        "Monthly Breakdown": "monthly", "Weekly Summary": "weekly", "Rents": "view", "Holiday": "other",
        period_key_for(today): "month", str(today.year - 1): "year"}


def test_the_tables_are_what_the_app_writes(synced):
    for title, tab in described(synced).items():
        written = [[str(c) for c in row] for row in synced.values[title]]
        for table in tab["tables"]:
            columns = [c["name"] for c in table["columns"]]
            if "one per month" in columns:
                assert any(r[:1] == ["Category"] and r[-1:] == ["Total"] and len(r) > 2 for r in written), title
            else:
                assert columns in written, (title, table["title"])


def test_changed_columns_of_the_transactions_tab_are_pointed_out():
    top = [list(layout.HEADERS) + ["Mood"]]
    top[0][3] = "Kind"
    columns = layout.describe("Transactions", 9, 16, top, NOTE)["tables"][0]["columns"]
    assert [c["name"] for c in columns if not c["ok"]] == ["Category", "Mood"]


def test_it_shows_neither_rows_nor_the_sheet_id(session, synced, monkeypatch, tmp_path):
    class Registry:
        get_active = staticmethod(lambda: "Asha")
        get_user = staticmethod(lambda name: {"username": name, "db_file": "a.db"} if name == "Asha" else None)
    (tmp_path / "a.db").write_text("")

    class Open:
        __enter__ = staticmethod(lambda: session)
        __exit__ = staticmethod(lambda *a: None)
    monkeypatch.setattr(schema, "registry", Registry)
    monkeypatch.setattr(schema, "_db_path_for", lambda f: tmp_path / f)
    monkeypatch.setattr(schema, "session_for", lambda f: Open())
    monkeypatch.setattr(schema.scheduler, "usable_key", lambda own: "key")
    monkeypatch.setattr(schema.scheduler, "GoogleSheetsService", lambda key: synced)
    assert schema.live_sheet_schema()["available"] is False  # no Sheet set
    AppSettingRepository(session).set(SPREADSHEET_ID_KEY, "sheet-id-1")
    out = schema.live_sheet_schema()
    assert out["available"] and len(out["tabs"]) == 10
    assert not any(s in json.dumps(out) for s in ("sheet-id-1", "ecret", "Lisbon"))
    with pytest.raises(HTTPException):
        schema.live_sheet_schema("Nobody")
    monkeypatch.setattr(synced, "get_sheets", lambda sid: 1 / 0)
    with pytest.raises(HTTPException) as e:
        schema.live_sheet_schema()
    assert e.value.status_code == 502
