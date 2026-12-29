"""Google's empty "Sheet1" goes once the app's own tabs are there; a Sheet1
with anything in it, or the only tab, stays (app/sync/engine.py)."""
from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
from app.sync import engine


def sync(session, sheets):
    AppSettingRepository(session).set(SPREADSHEET_ID_KEY, "s")
    session.commit()
    return engine.run_sync_cycle(session, sheets, "s")


def test_the_empty_default_tab_goes_after_the_first_sync(session, sheets):
    sheets.ensure_sheet("s", "Sheet1")  # what Google makes a new Sheet with
    summary = sync(session, sheets)
    assert "Sheet1" not in sheets.sheets and "Transactions" in sheets.sheets
    assert summary.get("removed_tabs") == ["Sheet1"]


def test_a_default_tab_with_something_in_it_stays(session, sheets):
    sheets.ensure_sheet("s", "Sheet1")
    sheets.values["Sheet1"] = [["", "my notes"]]
    sync(session, sheets)
    assert "Sheet1" in sheets.sheets


def test_looked_at_once_per_sheet(session, sheets):
    sync(session, sheets)
    sheets.ensure_sheet("s", "Sheet1")  # made by hand later: left alone
    sync(session, sheets)
    assert "Sheet1" in sheets.sheets
    assert AppSettingRepository(session).get(engine.DEFAULT_TAB_CHECKED_KEY) == "s"
