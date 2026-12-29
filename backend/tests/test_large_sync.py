"""Sending many transactions: in batches, none of them twice, and no faster than allowed."""
from datetime import date, timedelta

import pytest

from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.sheets import adapter
from app.sync import engine


class Call:
    def __init__(self, run):
        self.execute = run


class FakeGoogle:
    """Stands in for googleapiclient, under the real adapter. `fail`: what
    happens to each append in turn: "lost" or "late" (done, but no answer)."""

    def __init__(self, *fail):
        self.rows, self.fail, self.appends = [["ID"]], list(fail), 0

    def spreadsheets(self):
        return self

    def values(self):
        return self

    def get(self, **_):
        return Call(lambda: {"values": [r[:1] for r in self.rows]})

    def append(self, body, **_):
        def run():
            self.appends += 1
            how = self.fail.pop(0) if self.fail else ""
            if how != "lost":  # like Sheets, a leading ' only marks text and isn't kept
                self.rows += [[c[1:] if isinstance(c, str) and c.startswith("'") else c for c in r] for r in body["values"]]
            if how:
                raise TimeoutError("timed out")
        return Call(run)


@pytest.fixture()
def clock(monkeypatch):
    """Time that only passes by sleeping."""
    now = [1000.0]
    monkeypatch.setattr(adapter.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(adapter.time, "sleep", lambda s: now.__setitem__(0, now[0] + s))
    monkeypatch.setattr(adapter, "_call_times", [])
    return now


def append(google, rows):
    service = adapter.GoogleSheetsService.__new__(adapter.GoogleSheetsService)
    service._sheets = google
    service.append_rows("s", "Transactions", rows)


@pytest.mark.parametrize("fail,appends", [((), 1), (("late",), 1), (("lost",), 2), (("lost", "late"), 2)])
def test_rows_are_added_once_whatever_happened_to_the_request(clock, fail, appends):
    google = FakeGoogle(*fail)
    append(google, [["T1", "a"], ["T2", "b"]])
    assert google.rows == [["ID"], ["T1", "a"], ["T2", "b"]] and google.appends == appends


def test_it_gives_up_in_the_end(clock):
    google = FakeGoogle(*["lost"] * 9)
    with pytest.raises(TimeoutError):
        append(google, [["T1"]])


@pytest.mark.parametrize("setting,allowed", [(60, 60), (20, 20), (1, 10), (5000, 100)])
def test_the_limit_can_be_set(clock, monkeypatch, setting, allowed):
    monkeypatch.setattr(adapter.settings, "sheets_calls_per_minute", setting)
    for _ in range(allowed):
        adapter.with_retry(lambda: None)
    assert clock[0] == 1000.0
    adapter.with_retry(lambda: None)
    assert clock[0] == 1060.0


@pytest.fixture()
def many(session, monkeypatch):
    monkeypatch.setattr(engine, "BATCH_ROWS", 10)
    repo, category = TransactionRepository(session), CategoryRepository(session).get_by_name("RENT")
    account = AccountRepository(session).get_or_create("Primary")
    for i in range(25):
        repo.create(date=date(2026, 1, 1) + timedelta(days=i), description=f"n{i}", amount=10.0 + i,
                    transaction_type=TransactionType.expense, category=category, account=account)
    session.commit()


def test_many_go_in_batches_already_in_order(session, sheets, many, monkeypatch):
    sizes, steps, real = [], [], sheets.append_rows
    monkeypatch.setattr(sheets, "append_rows", lambda sid, tab, rows: (sizes.append(len(rows)), real(sid, tab, rows)))
    summary = engine.run_sync_cycle(session, sheets, "s", progress=lambda *step: steps.append(step))
    assert not summary["errors"] and sizes == [10, 10, 5] and summary["compact"]["reordered"] is False
    assert [d for key, state, d in steps if key == "push" and d.get("total")] == [{"done": n, "total": 25} for n in (10, 20, 25)]


def test_after_a_failure_only_the_rest_is_sent(session, sheets, many, monkeypatch):
    sizes, real = [], sheets.append_rows

    def second_one_fails(sid, tab, rows):
        sizes.append(len(rows))
        if len(sizes) == 2:
            raise TimeoutError("timed out")
        real(sid, tab, rows)
    monkeypatch.setattr(sheets, "append_rows", second_one_fails)
    assert "Couldn't reach Google" in engine.run_sync_cycle(session, sheets, "s")["errors"][0]
    assert TransactionRepository(session).count_waiting()[0] == 15
    assert not engine.run_sync_cycle(session, sheets, "s")["errors"]
    assert sizes == [10, 10, 10, 5]
    ids = [r[0] for r in sheets.values["Transactions"][1:]]
    assert len(ids) == len(set(ids)) == 25
