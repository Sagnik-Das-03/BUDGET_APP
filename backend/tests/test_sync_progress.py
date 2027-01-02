"""What the sync reports while it runs, and what it must never get wrong when
something happens at the same time."""
import sqlite3
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from app.api import sync as sync_api
from app.core.db import Base
from app.models import SyncStatus, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.sync import engine as engine_mod
from app.sync import periods as periods_mod
from app.sync import reports as reports_mod
from app.sync import scheduler
from app.sync.engine import STEPS, run_sync_cycle


@pytest.fixture()
def Session(tmp_path):
    """A real file, so two sessions see each other's commits like the app's do."""
    engine = create_engine(f"sqlite:///{tmp_path / 'p.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    made = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    with made() as s:
        CategoryRepository(s).ensure_defaults()
        AccountRepository(s).ensure_default()
        s.commit()
    yield made
    engine.dispose()


@pytest.fixture(autouse=True)
def separate_from(monkeypatch):
    """The months that keep their own tab would change with the calendar."""
    def set_to(month):
        monkeypatch.setattr(periods_mod, "first_separate_month", lambda: month)
    set_to("2026-09")
    return set_to


def add(session, description="Coffee", month=12):
    txn = TransactionRepository(session).create(
        date=date(2026, month, 1), description=description, amount=100.0, transaction_type=TransactionType.expense,
        category=CategoryRepository(session).get_by_name("Shopping"), account=AccountRepository(session).get_or_create("Primary"),
    )
    session.commit()
    return txn.transaction_id


def sheet_rows(sheets):
    return [r for r in sheets.get_rows("s", "Transactions")[1:] if any(r)]


def test_steps_are_reported_in_order_with_tab_progress(Session, sheets):
    seen = []
    with Session() as s:
        add(s)
        run_sync_cycle(s, sheets, "s", progress=lambda *step: seen.append(step))
    assert list(dict.fromkeys(key for key, _, _ in seen)) == list(STEPS)
    assert {key for key, state, _ in seen if state == "done"} == set(STEPS)
    assert ("push", "done", {"pushed": 1, "updated": 0, "appended": 1}) in seen
    tabs = [(d["done"], d["total"]) for key, _, d in seen if key == "reports" and "done" in d]
    assert tabs[0][0] == 0 and tabs[-1][0] == tabs[-1][1] == len(tabs) - 1


def test_an_edit_made_while_sending_is_not_called_synced(Session, sheets):
    with Session() as s:
        tid = add(s)
    real_append = sheets.append_rows

    def slow_append(*args):
        real_append(*args)
        with Session() as other:  # the user, in the browser
            TransactionRepository(other).update(tid, description="Coffee and cake")
            other.commit()

    sheets.append_rows = slow_append
    with Session() as s:
        run_sync_cycle(s, sheets, "s")
        assert TransactionRepository(s).count_waiting() == (1, 0)
    sheets.append_rows = real_append
    with Session() as s:
        run_sync_cycle(s, sheets, "s")
        txn = TransactionRepository(s).get_by_transaction_id(tid)
        assert (txn.description, txn.sync_status) == ("Coffee and cake", SyncStatus.synced)
        assert TransactionRepository(s).count_waiting() == (0, 0)
    [row] = sheet_rows(sheets)
    assert "Coffee and cake" in row


def test_a_row_wrongly_marked_synced_is_sent_again(Session, sheets):
    with Session() as s:
        tid = add(s)
        run_sync_cycle(s, sheets, "s")
        repo = TransactionRepository(s)
        repo.update(tid, description="Tea")
        repo.get_by_transaction_id(tid).sync_status = SyncStatus.synced
        s.commit()
        assert repo.count_waiting() == (1, 0)
        run_sync_cycle(s, sheets, "s")
    assert "Tea" in sheet_rows(sheets)[0]


def test_nothing_is_sent_when_the_sheet_could_not_be_read(Session, sheets):
    with Session() as s:
        tid = add(s)
        run_sync_cycle(s, sheets, "s")
        TransactionRepository(s).update(tid, description="Tea")
        s.commit()
    real_get, seen = sheets.get_rows, []
    sheets.get_rows = lambda *a: (_ for _ in ()).throw(OSError("offline"))
    with Session() as s:
        run_sync_cycle(s, sheets, "s", progress=lambda key, state, d: seen.append((key, state)))
        assert TransactionRepository(s).count_waiting() == (1, 0)
    assert ("pull", "failed") in seen and ("push", "skipped") in seen
    sheets.get_rows = real_get
    assert len(sheet_rows(sheets)) == 1
    with Session() as s:
        run_sync_cycle(s, sheets, "s")
    [row] = sheet_rows(sheets)
    assert "Tea" in row


def tabs_written(sheets, session):
    """Report tabs rewritten by one cycle."""
    real, seen = sheets.overwrite, []
    sheets.overwrite = lambda sid, tab, rows: (seen.append(tab), real(sid, tab, rows))
    try:
        run_sync_cycle(session, sheets, "s")
    finally:
        sheets.overwrite = real
    return [t for t in seen if t != "Transactions"]


def test_only_report_tabs_that_changed_are_rewritten(Session, sheets):
    with Session() as s:
        for month in (9, 10, 11):
            add(s, month=month)
        assert {"2026-09", "2026-10", "2026-11", "Dashboard", "Config"} <= set(tabs_written(sheets, s))
        add(s, "Tea", month=10)
        again = tabs_written(sheets, s)
        assert "2026-10" in again and "Monthly Breakdown" in again
        assert not {"2026-09", "2026-11", "Config"} & set(again)
        assert any("Tea" in row for row in sheets.values["2026-10"])
        # someone deletes a month's tab by hand: the next change brings it back
        del sheets.sheets["2026-09"], sheets.values["2026-09"]
        add(s, "Milk", month=11)
        assert "2026-09" in tabs_written(sheets, s)


def test_a_new_change_interrupts_the_reports_and_they_finish_later(Session, sheets, monkeypatch):
    real = reports_mod.regenerate_config_tab

    def user_adds_one(*args):
        real(*args)
        monkeypatch.setattr(reports_mod, "regenerate_config_tab", real)
        with Session() as other:
            add(other, "Added meanwhile", month=11)

    monkeypatch.setattr(reports_mod, "regenerate_config_tab", user_adds_one)
    with Session() as s:
        add(s)
        assert run_sync_cycle(s, sheets, "s")["reports"] == engine_mod.REPORTS_PAUSED
        assert "Yearly Summary" not in sheets.values
        assert run_sync_cycle(s, sheets, "s")["push"]["pushed"] == 1
    assert {"Yearly Summary", "2026-11", "2026-12"} <= set(sheets.values)


def test_failed_report_tabs_are_retried_without_another_change(Session, sheets, monkeypatch):
    with Session() as s:
        add(s)
        with monkeypatch.context() as m:
            m.setattr(reports_mod, "regenerate_yearly_summary", lambda *a: 1 / 0)
            assert run_sync_cycle(s, sheets, "s")["errors"]
        assert tabs_written(sheets, s) == ["Yearly Summary"]
        assert tabs_written(sheets, s) == []


# ---------- the status the sidebar shows ----------

@pytest.fixture()
def live(Session, sheets, monkeypatch):
    from contextlib import contextmanager

    @contextmanager
    def scope():
        with Session() as s:
            yield s
            s.commit()

    monkeypatch.setattr(scheduler, "session_scope", scope)
    monkeypatch.setattr(scheduler, "is_credentials_configured", lambda: True)
    monkeypatch.setattr(scheduler, "_sheets_client", lambda: sheets)
    monkeypatch.setattr(scheduler, "_current_spreadsheet_id", "s")
    monkeypatch.setattr(scheduler, "_settings_engine", Session.kw["bind"])
    monkeypatch.setattr(scheduler, "_status", dict(scheduler._NEVER_SYNCED, state="idle"))
    with Session() as s:
        add(s)
    return sheets


def test_transactions_count_as_synced_before_the_reports(live, monkeypatch):
    during = []
    real = reports_mod.regenerate_dashboard
    monkeypatch.setattr(reports_mod, "regenerate_dashboard", lambda *a: (during.append(scheduler.get_status()), real(*a)))
    scheduler.run_once()
    assert during[0]["state"] == "syncing" and during[0]["transactions_synced_at"] and not during[0]["last_synced_at"]
    after = scheduler.get_status()
    assert after["state"] == "idle" and after["last_synced_at"]
    assert {s["state"] for s in after["steps"]} == {"done"}


def test_failed_reports_do_not_hide_that_transactions_went_through(live, monkeypatch):
    monkeypatch.setattr(reports_mod, "regenerate_dashboard", lambda *a: 1 / 0)
    scheduler.run_once()
    status = scheduler.get_status()
    steps = {s["key"]: s["state"] for s in status["steps"]}
    assert status["state"] == "error" and status["transactions_synced_at"]
    assert (steps["push"], steps["reports"]) == ("done", "failed")


def test_switching_profile_mid_sync_shows_nothing_of_the_old_one(live, monkeypatch):
    monkeypatch.setattr(reports_mod, "regenerate_dashboard", lambda *a: scheduler._start_fresh_status())
    scheduler.run_once()
    status = scheduler.get_status()
    assert (status["state"], status["steps"], status["transactions_synced_at"], status["last_synced_at"]) == ("idle", [], None, None)


def test_settings_of_one_profile_never_meet_the_data_of_another(live, monkeypatch):
    monkeypatch.setattr(scheduler, "_settings_engine", object())  # the database was switched, the settings not yet
    assert "switched" in scheduler.run_once()["error"]
    assert "Transactions" not in live.values
    assert scheduler.get_status()["state"] == "idle"


def test_the_last_sync_is_still_known_after_a_restart(live, Session, monkeypatch):
    def shown():
        with Session() as s:
            return sync_api.status(s)["transactions_synced_at"]

    def restart():
        monkeypatch.setattr(scheduler, "_status", dict(scheduler._NEVER_SYNCED, state="idle"))

    read = live.get_rows
    monkeypatch.setattr(live, "get_rows", lambda *a: 1 / 0)
    scheduler.run_once()
    restart()
    assert shown() is None  # a failed one doesn't count
    monkeypatch.setattr(live, "get_rows", read)
    scheduler.run_once()
    restart()
    assert datetime.fromisoformat(shown()).tzinfo
    monkeypatch.setattr(scheduler, "_current_spreadsheet_id", "another sheet")
    assert shown() is None


# ---------- the database busy with another write ----------

def _locked(*_a, **_k):
    # As in the installed app: the sync's UPDATE sync_meta waited out another held write.
    raise OperationalError("UPDATE sync_meta SET last_synced_at=?", {}, sqlite3.OperationalError("database is locked"))


def test_a_busy_database_skips_the_turn_quietly_and_tries_again_soon(live, Session, monkeypatch):
    from app.repositories.sync import SyncRepository
    monkeypatch.setattr(SyncRepository, "touch_meta", _locked)
    moved = []
    monkeypatch.setattr(scheduler, "_scheduler", type("S", (), {"modify_job": lambda self, job, next_run_time: moved.append(next_run_time)})())
    scheduler.run_once()
    status = scheduler.get_status()
    steps = {s["key"]: s["state"] for s in status["steps"]}
    assert status["state"] == "idle" and not status["last_error"] and not status["last_synced_at"]  # not "Something went wrong"
    assert steps["push"] == "skipped"
    with Session() as s:
        assert not [log for log in SyncRepository(s).recent_logs() if log.level.value == "error"]
    assert moved and (moved[0] - datetime.now(timezone.utc)).total_seconds() <= scheduler.BUSY_RETRY_SECONDS


def test_another_profile_busy_stays_in_line_without_an_error(monkeypatch):
    from app.sync import profiles
    monkeypatch.setattr(profiles, "_file", type("F", (), {"read": lambda self: {"due": due}})())
    due = ["Asha"]
    notes, wanted = [], []
    monkeypatch.setattr(profiles, "_set_due", lambda name, on: (due.remove(name) if not on and name in due else None, wanted.append(on)))
    monkeypatch.setattr(profiles, "_note", lambda name, state, *a, **k: notes.append(state))
    monkeypatch.setattr(scheduler, "is_off", lambda name: False)
    monkeypatch.setattr(profiles._wanted, "wait", lambda seconds: due.clear())  # the retry wait: stop the loop here

    def busy(name):
        raise scheduler.SyncBusy(name)
    monkeypatch.setattr(scheduler, "sync_profile", busy)
    profiles._work()
    assert notes == ["syncing", "queued"] and wanted == [False, True]  # back in line, never "error"
