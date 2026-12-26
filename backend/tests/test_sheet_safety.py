"""What the app writes to the Sheet can't wipe it, run as a formula, or lose a row."""
from datetime import date

import pytest

from app.models import SyncStatus, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.sync import SyncRepository
from app.repositories.transactions import TransactionRepository
from app.sheets import adapter, mapping
from app.sync.engine import pull, push

SID = "fake-id"


class Call:
    def __init__(self, run):
        self.execute = run


class Google:
    """Under the real adapter: a tab as a grid, and every call in order."""

    def __init__(self, rows, fail_update=False):
        self.rows, self.calls, self.fail_update = [list(r) for r in rows], [], fail_update

    def spreadsheets(self):
        return self

    def values(self):
        return self

    def update(self, body, **_):
        def run():
            self.calls.append("update")
            if self.fail_update:
                raise TimeoutError("lost")
            for i, row in enumerate(body["values"]):
                while len(self.rows) <= i:
                    self.rows.append([])
                self.rows[i] = [c[1:] if isinstance(c, str) and c.startswith("'") else c for c in row]
        return Call(run)

    def batchClear(self, body, **_):
        def run():
            self.calls.append(("clear", body["ranges"]))
            first = int(body["ranges"][0].split("!A")[1].split(":")[0])
            del self.rows[first - 1:]
        return Call(run)


def service(google):
    s = adapter.GoogleSheetsService.__new__(adapter.GoogleSheetsService)
    s._sheets = google
    return s


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    monkeypatch.setattr(adapter.time, "sleep", lambda s: None)


def test_a_tab_is_written_over_then_only_the_rest_cleared():
    google = Google([["a", "b", "c"], ["d", "e", "f"], ["g", "h", "i"]])
    service(google).overwrite(SID, "Tab", [["x", "y"], ["z"]])
    assert google.calls[0] == "update"  # never cleared first
    assert google.rows == [["x", "y"], ["z", ""]]  # the short row's old cell emptied too
    assert google.calls[1] == ("clear", ["'Tab'!A3:AZ", "'Tab'!C1:AZ2"])


def test_a_failed_write_leaves_the_old_tab_as_it_was():
    google = Google([["a"], ["b"]], fail_update=True)
    with pytest.raises(Exception):
        service(google).overwrite(SID, "Tab", [["x"]])
    assert google.rows == [["a"], ["b"]] and not any(isinstance(c, tuple) for c in google.calls)


def test_text_goes_in_as_text_and_numbers_dates_and_ticks_as_typed():
    row = ["TXN-2026-000001", "2026-12-26", "=IMPORTXML(\"x\")", "+91 98", "1/2", "12.50", "-3", "TRUE", "", 4]
    assert adapter.as_typed([row]) == [[
        "'TXN-2026-000001", "2026-12-26", "'=IMPORTXML(\"x\")", "'+91 98", "'1/2", "12.50", "-3", "TRUE", "", 4]]


def _txn(session, description="Rent", day=1):
    cat, acct = CategoryRepository(session).get_by_name("Shopping"), AccountRepository(session).get_or_create("Primary")
    return TransactionRepository(session).create(date=date(2026, 9, day), description=description, amount=100.0,
                                                 transaction_type=TransactionType.expense, category=cat, account=acct)


def test_a_row_gone_from_the_sheet_is_sent_again_and_logged(session, sheets):
    sheets.ensure_sheet(SID, "Transactions")
    sheets.overwrite(SID, "Transactions", [mapping.HEADERS])
    kept, lost = _txn(session, "Kept", 1), _txn(session, "Lost by hand", 2)
    session.commit()
    push(session, sheets, SID, {})
    session.commit()
    rows = sheets.get_rows(SID, "Transactions")
    sheets.overwrite(SID, "Transactions", [r for r in rows if lost.transaction_id not in r])  # deleted in the Sheet
    out = pull(session, sheets, SID, sheets.get_rows(SID, "Transactions"))
    assert out["counts"]["vanished"] == 1
    assert TransactionRepository(session).get_by_transaction_id(lost.transaction_id).sync_status == SyncStatus.pending
    assert TransactionRepository(session).get_by_transaction_id(kept.transaction_id).sync_status == SyncStatus.synced
    assert any("gone from the Sheet" in e.message and "Lost by hand" in e.message for e in SyncRepository(session).recent_logs(10))
    push(session, sheets, SID, out["id_to_row_number"])
    assert any(lost.transaction_id in r for r in sheets.get_rows(SID, "Transactions"))  # back in the Sheet


def test_a_row_copied_with_its_id_becomes_a_second_transaction(session, sheets):
    sheets.ensure_sheet(SID, "Transactions")
    row = mapping.to_row(transaction_id="TXN-2026-000001", date=date(2026, 9, 1), description="Coffee", category="Shopping",
                         account="Primary", amount=50.0, transaction_type="Expense", period_key="2026-09", notes=None, deleted=False)
    copy = list(row)
    copy[mapping.COL["Description"]] = "Tea"
    sheets.overwrite(SID, "Transactions", [mapping.HEADERS, row, copy])
    pull(session, sheets, SID, sheets.get_rows(SID, "Transactions"))
    session.commit()
    assert sorted(t.description for t in TransactionRepository(session).filter()) == ["Coffee", "Tea"]
    ids = [r[0] for r in sheets.get_rows(SID, "Transactions")[1:]]
    assert len(set(ids)) == 2  # the copy got its own id, written back


def test_an_id_is_never_given_twice(session, sheets):
    repo = TransactionRepository(session)
    first, newest = _txn(session, "a"), _txn(session, "b")
    session.commit()
    session.delete(newest)  # gone for good, as a permanent delete leaves it
    session.commit()
    again = _txn(session, "c")
    assert again.transaction_id not in (first.transaction_id, newest.transaction_id)
    # Two rows typed into the Sheet without ids, in one sync: two ids.
    sheets.ensure_sheet(SID, "Transactions")
    blank = lambda d: mapping.to_row(transaction_id="", date=date(2026, 9, d), description=f"typed {d}", category="Shopping",
                                     account="Primary", amount=5.0, transaction_type="Expense", period_key="2026-09", notes=None, deleted=False)
    sheets.overwrite(SID, "Transactions", [mapping.HEADERS, blank(3), blank(4)])
    pull(session, sheets, SID, sheets.get_rows(SID, "Transactions"))
    session.commit()
    ids = [t.transaction_id for t in repo.filter()]
    assert len(ids) == len(set(ids)) == 4
