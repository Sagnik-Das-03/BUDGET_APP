"""v1.58: the open profile syncs about 30 s after a change, Sync now is
queued instead of dropped, other profiles' unsent changes go at startup and
before closing, and "Sync and close" only works on this computer."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core import shutdown
from app.sync import profiles as profile_sync, scheduler
from tests.test_share_on_wifi import HERE, PHONE, Device, shared  # noqa: F401  (the fixture)


class FakeJobs:
    def __init__(self, next_run):
        self.next_run = next_run

    def get_job(self, _):
        return type("Job", (), {"next_run_time": self.next_run})()

    def modify_job(self, _, next_run_time):
        self.next_run = next_run_time


@pytest.fixture
def configured(monkeypatch):
    jobs = FakeJobs(datetime.now(timezone.utc) + timedelta(hours=1))
    monkeypatch.setattr(scheduler, "_scheduler", jobs)
    monkeypatch.setattr(scheduler, "is_credentials_configured", lambda: True)
    monkeypatch.setattr(scheduler, "_current_spreadsheet_id", "sheet")
    monkeypatch.setattr(scheduler, "is_off", lambda name=None: False)
    monkeypatch.setattr(scheduler, "sheet_owner", lambda *a: None)
    scheduler._closing.clear()
    scheduler._open_profile_waiting.clear()
    yield jobs
    scheduler._closing.clear()
    scheduler._open_profile_waiting.clear()


def test_a_change_brings_the_next_sync_to_about_30_seconds(configured):
    scheduler.sync_after_change()
    left = (configured.next_run - datetime.now(timezone.utc)).total_seconds()
    assert scheduler.CHANGE_DELAY_SECONDS - 2 < left <= scheduler.CHANGE_DELAY_SECONDS


def test_a_sync_due_sooner_anyway_isnt_pushed_back(configured):
    soon = datetime.now(timezone.utc) + timedelta(seconds=5)
    configured.next_run = soon
    scheduler.sync_after_change()
    assert configured.next_run == soon


def test_no_sync_is_brought_forward_while_closing_or_without_a_sheet(configured, monkeypatch):
    later = configured.next_run
    scheduler._closing.set()
    scheduler.sync_after_change()
    scheduler._closing.clear()
    monkeypatch.setattr(scheduler, "_current_spreadsheet_id", "")
    scheduler.sync_after_change()
    assert configured.next_run == later


def test_only_changes_that_reach_the_sheet_count():
    assert scheduler.changes_sheet("POST", "/api/transactions")
    assert scheduler.changes_sheet("DELETE", "/api/transactions/TXN-2026-000001")
    assert scheduler.changes_sheet("PUT", "/api/budgets/5")
    assert not scheduler.changes_sheet("GET", "/api/transactions")
    assert not scheduler.changes_sheet("POST", "/api/account/login")
    assert not scheduler.changes_sheet("POST", "/api/sync/now")
    assert not scheduler.changes_sheet("POST", "/api/transactionsx")


def test_sync_now_while_another_sync_runs_is_queued_not_dropped(configured):
    assert scheduler._sync_lock.acquire(blocking=False)
    try:
        assert scheduler.run_once() == {"queued": True}
        assert scheduler._open_profile_waiting.is_set()  # the running one makes way, then this one runs
    finally:
        scheduler._sync_lock.release()


def test_a_change_in_the_open_profile_from_this_computer_starts_the_30_second_sync(shared, monkeypatch):
    calls = []
    monkeypatch.setattr(scheduler, "sync_after_change", lambda: calls.append("soon"))
    here = Device(HERE)
    status, _ = here.call("POST", "/api/categories", {"name": "Pets"})
    assert status in (200, 201) and calls == ["soon"]
    here.call("GET", "/api/transactions")
    here.call("POST", "/api/account/logout")
    assert calls == ["soon"]  # reading, or logging out, doesn't


def test_closing_sends_the_open_profile_then_every_other_with_changes(monkeypatch, configured):
    order = []
    monkeypatch.setattr(scheduler, "run_once", lambda wait=0: order.append(("open", wait, scheduler._closing.is_set())) or {})
    monkeypatch.setattr(scheduler, "sync_profile", lambda name: order.append(name) or ("" if name == "B" else None))
    monkeypatch.setattr(profile_sync, "with_changes_waiting", lambda: ["A", "B"])
    monkeypatch.setattr(profile_sync, "_set_due", lambda *a: None)
    monkeypatch.setattr(scheduler, "get_status", lambda: {"state": "idle"})
    monkeypatch.setattr(profile_sync.registry, "stored_active", lambda: "Open")
    done = profile_sync.sync_before_closing(wait=7)
    assert order == [("open", 7, True), "A", "B"]
    assert done["others"] == {"A": "sent", "B": "sent"}
    assert done["profiles"] == [{"name": "Open", "error": ""}, {"name": "A", "error": ""}, {"name": "B", "error": ""}]


def test_closing_says_which_profile_failed_and_leaves_out_one_without_a_sheet(monkeypatch, configured):
    monkeypatch.setattr(scheduler, "run_once", lambda wait=0: {"error": "no Sheet"})
    monkeypatch.setattr(scheduler, "get_status", lambda: {"state": "not_configured"})
    monkeypatch.setattr(scheduler, "sync_profile", lambda name: "Google said no")
    monkeypatch.setattr(profile_sync, "with_changes_waiting", lambda: ["A"])
    due = []
    monkeypatch.setattr(profile_sync, "_set_due", lambda name, d: due.append((name, d)))
    done = profile_sync.sync_before_closing()
    assert done["profiles"] == [{"name": "A", "error": "Google said no"}]
    assert due == [("A", True)]  # tried again later


def test_sync_and_close_only_on_this_computer_and_only_when_it_can_stop(shared, monkeypatch):
    stopped = []
    monkeypatch.setattr(shutdown, "_stop", None)
    assert Device(HERE).call("POST", "/api/sync/close")[0] == 409
    assert Device(HERE).call("GET", "/api/capabilities")[1]["can_close"] is False
    monkeypatch.setattr(shutdown, "_stop", lambda: stopped.append(True))
    monkeypatch.setattr(shutdown, "stop_soon", lambda delay=0.5, sent=False: shutdown._stop())
    phone = Device(PHONE)
    assert phone.login("Ravi", "ravi-pw") == 200
    assert phone.call("POST", "/api/sync/close")[0] == 403 and not stopped
    assert Device(HERE).call("GET", "/api/capabilities")[1]["can_close"] is True
    monkeypatch.setattr(profile_sync, "sync_before_closing", lambda: {"profiles": []})
    assert Device(HERE).call("POST", "/api/sync/close") == (200, {"closing": True, "profiles": []}) and stopped == [True]


def test_sync_and_close_stays_open_when_a_profile_failed_until_told_to_close_anyway(shared, monkeypatch):
    import threading
    from app import main
    stopped, sent_again = [], []
    monkeypatch.setattr(shutdown, "_stop", lambda: stopped.append(True))
    monkeypatch.setattr(shutdown, "_sent", threading.Event())
    monkeypatch.setattr(shutdown, "stop_soon", lambda delay=0.5, sent=False: (sent and shutdown._sent.set(), shutdown._stop()))
    failed = [{"name": "A", "error": "Google said no"}, {"name": "B", "error": ""}]
    monkeypatch.setattr(profile_sync, "sync_before_closing", lambda: (scheduler.closing(), sent_again.append(1))[0] or {"profiles": failed})
    monkeypatch.setattr(profile_sync, "sync_soon", lambda names=(): None)
    here = Device(HERE)
    assert here.call("POST", "/api/sync/close") == (200, {"closing": False, "profiles": failed})
    assert not stopped and not scheduler._closing.is_set()  # still open, syncing as before
    assert here.call("POST", "/api/sync/close", {"force": True}) == (200, {"closing": True, "profiles": failed})
    assert stopped == [True] and shutdown.already_sent()
    # The shutdown doesn't send everything a second time.
    monkeypatch.setattr(main.scheduler, "stop", lambda: None)
    monkeypatch.setattr(main.backup, "stop", lambda: None)
    monkeypatch.setattr(main.llm_router, "shutdown", lambda: None)
    main.on_shutdown()
    assert len(sent_again) == 2
    scheduler.not_closing()
