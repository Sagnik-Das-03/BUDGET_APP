"""Edits and deletes asked for on the phone (app/phone_link/changes.py): they
travel like quick add entries and the desktop always asks first."""
from datetime import date

import pytest
from pydantic import ValidationError

from app.core import db
from app.models import SyncStatus, TransactionType
from app.money import splits, transfers
from app.phone_link import changes, desktop, entry, inbox_sheet, queue
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import TransactionIn
from tests.android_host import _txn_id
from tests.test_phone_link import desk, linked, pair, phone  # noqa: F401  (fixtures)

pytestmark = pytest.mark.xdist_group("phone")


@pytest.fixture()
def both(pair, desk, monkeypatch):  # noqa: F811
    """The phone's side reads the same profiles here, as if just refreshed."""
    monkeypatch.setattr(entry, "registry", desk)
    monkeypatch.setattr(transfers, "registry", desk)
    linked(pair)
    return desk


def _row(description="Coffee", amount=120.5, day=1, category="Food", profile="Asha-HDFC") -> str:
    with db.session_for(f"{profile}.db") as s:
        txn = TransactionRepository(s).create(
            date=date(2026, 12, day), description=description, amount=amount, transaction_type=TransactionType.expense,
            category=CategoryRepository(s).add(category), account=AccountRepository(s).resolve(None), notes=None)
        s.commit()
        return txn.transaction_id


def _after(**changed) -> dict:
    return {"date": "2026-12-01", "description": "Coffee", "amount": 120.5, "category": "Food", **changed}


def _send() -> list[dict]:
    queue.send("Asha")
    desktop._call(desktop._read_link())
    return desktop.waiting_for("Asha")["items"]


def _row_now(tid: str, profile="Asha-HDFC") -> dict:
    with db.session_for(f"{profile}.db") as s:
        txn = TransactionRepository(s).get_by_transaction_id(tid)
        return {**changes.fields(txn), "deleted": txn.deleted_at is not None, "sync": txn.sync_status}


def test_an_edit_waits_for_a_yes_then_is_made_and_synced(both):
    tid = _row()
    entry.change("Asha", "Asha-HDFC", tid, _after(description="Coffee with Ravi", amount=240, date="2026-12-02", category="Eating out"))
    (item,) = _send()
    assert item["change"]["kind"] == "edit" and item["now"] is None and item["problem"] == ""
    assert _row_now(tid)["description"] == "Coffee"  # nothing until the yes
    assert desktop.decide("Asha", [(item["id"], True, None)])["added"] == 1
    now = _row_now(tid)
    assert now == {**_after(description="Coffee with Ravi", amount=240, date="2026-12-02", category="Eating out"),
                   "deleted": False, "sync": SyncStatus.pending}  # pending: goes to the Sheet with the next sync
    desktop._call(desktop._read_link())
    assert queue.items_for("Asha")[0]["state"] == "added"


def test_a_delete_waits_for_a_yes(both):
    tid, kept = _row(), _row("Tea")
    entry.change("Asha", "Asha-HDFC", tid)
    (item,) = _send()
    assert item["change"]["kind"] == "delete"
    desktop.decide("Asha", [(item["id"], True, None)])
    assert _row_now(tid)["deleted"] and not _row_now(kept)["deleted"]


def test_a_declined_change_changes_nothing(both):
    tid = _row()
    entry.change("Asha", "Asha-HDFC", tid)
    (item,) = _send()
    assert desktop.decide("Asha", [(item["id"], False, None)])["declined"] == 1
    assert not _row_now(tid)["deleted"]


def test_changed_on_the_desktop_since_shows_both(both):
    tid = _row()
    entry.change("Asha", "Asha-HDFC", tid, _after(category="Eating out"))
    with db.session_for("Asha-HDFC.db") as s:  # someone edited it here meanwhile
        TransactionRepository(s).update(tid, amount=99)
        s.commit()
    (item,) = _send()
    assert item["now"] == {**_after(), "amount": 99} and item["change"]["before"] == _after()
    desktop.decide("Asha", [(item["id"], True, None)])  # the person chose the phone's
    assert (_row_now(tid)["amount"], _row_now(tid)["category"]) == (120.5, "Eating out")


def test_gone_split_or_transfer_rows_are_not_changed(both):
    gone, split, moved = _row(), _row("Shopping", 300), _row("To savings")
    for tid in (gone, split, moved):
        entry.change("Asha", "Asha-HDFC", tid, _after(description="New"))
    with db.session_for("Asha-HDFC.db") as s:
        TransactionRepository(s).soft_delete(gone)
        splits.split(s, split, [("Food", 100), ("Home", 200)])
        transfers.mark(s, "Asha-HDFC", moved, "Asha-SBI-new", create=True)
    items = _send()
    assert [i["problem"] for i in items] == ["It isn't there any more.", "It's part of a split: change it on the desktop.",
                                             "It's a transfer: change it on the desktop."]
    done = desktop.decide("Asha", [(i["id"], True, None) for i in items])
    assert done["added"] == 0 and len(done["problems"]) == 3
    assert len(desktop.waiting_for("Asha")["items"]) == 3  # still there to decline


def test_an_edit_cant_make_a_transfer_by_its_category(both):
    tid = _row()
    with db.session_for("Asha-HDFC.db") as s:
        transfer = CategoryRepository(s).ensure_transfer().name
        s.commit()
    entry.change("Asha", "Asha-HDFC", tid, _after(category=transfer))
    (item,) = _send()
    done = desktop.decide("Asha", [(item["id"], True, None)])
    assert done["added"] == 0 and "Mark as transfer" in done["problems"][0]
    assert _row_now(tid)["category"] == "Food"


def test_the_phone_refuses_what_cant_be_asked(both):
    tid = _row()
    with pytest.raises(ValueError, match="Nothing changed"):
        entry.change("Asha", "Asha-HDFC", tid, _after())
    with pytest.raises(ValueError, match="isn't there"):
        entry.change("Asha", "Asha-HDFC", "TXN-2026-999999")
    with pytest.raises(LookupError):
        entry.change("Asha", "Ravi", tid)
    entry.change("Asha", "Asha-HDFC", tid)
    with pytest.raises(ValueError, match="already waiting"):
        entry.change("Asha", "Asha-HDFC", tid, _after(description="Other"))


def test_what_the_phone_sends_is_checked_again(both):
    tid = _row()
    good = {"kind": "edit", "transaction_id": tid, "before": _after(), "after": _after(amount=5)}
    bad = [{**good, "kind": "move"}, {**good, "after": _after(amount=-5)}, {**good, "after": _after(amount=float("inf"))},
           {**good, "after": _after(date="x")}, {**good, "after": _after(category=" ")}, {**good, "after": good["before"]},
           {**good, "transaction_id": "x" * 65}, {**good, "before": None}, {**good, "kind": "delete", "before": {}}]
    rows = [{"id": f"{n:032d}", "account": "Asha", "profile": "Asha-HDFC", "spreadsheet_id": "s1", "transaction": {"change": c}}
            for n, c in enumerate(bad + [good])]
    desktop._collect({"items": rows})
    assert [i["id"] for i in desktop.waiting_for("Asha")["items"]] == [f"{len(bad):032d}"]


def test_a_desktop_from_before_declines_a_change_rather_than_adding_it():
    """What older desktops did with an entry: TransactionIn(**transaction), declined when it fails."""
    with pytest.raises(ValidationError):
        TransactionIn(**{"change": {"kind": "delete", "transaction_id": "TXN-2026-000001", "before": _after()}})


def test_a_change_is_made_once_even_after_a_crash(both):
    tid = _row()
    entry.change("Asha", "Asha-HDFC", tid)
    (item,) = _send()
    before = desktop._inbox_file.read()
    desktop.decide("Asha", [(item["id"], True, None)])
    desktop._inbox_file.write(before)  # as if it stopped before noting it down
    assert desktop.decide("Asha", [(item["id"], True, None)]) == {"added": 1, "declined": 0, "problems": []}


def test_a_filed_change_closes_once_the_profile_shows_it(both):
    tid = _row()
    entry.change("Asha", "Asha-HDFC", tid, _after(category="Eating out"))
    (item,) = queue.items_for("Asha")
    assert entry.already_there(item) == 0
    with db.session_for("Asha-HDFC.db") as s:
        changes.apply(s, item["transaction"]["change"])
    assert entry.already_there(item) == 1


def test_changes_are_never_accepted_by_themselves(both, monkeypatch):
    """The inbox Sheet can accept quick add entries without asking; never a change."""
    tid = _row()
    rows = [{"id": "a" * 32, "account": "Asha", "profile": "Asha-HDFC", "spreadsheet_id": "s1", "answer": "",
             "transaction": {"change": {"kind": "delete", "transaction_id": tid, "before": _after()}}},
            {"id": "b" * 32, "account": "Asha", "profile": "Asha-HDFC", "spreadsheet_id": "s1", "answer": "",
             "transaction": {**_after(description="Tea", amount=50), "transaction_type": "Expense"}}]

    class Sheet:
        def get_rows(self, *a):
            return [inbox_sheet.HEADER] + [[r["id"], r["account"], r["profile"], r["spreadsheet_id"], "", "", "", ""] for r in rows]

        def update_rows(self, *a):
            pass

    monkeypatch.setattr(inbox_sheet, "sheet_id", lambda account: "inbox")
    monkeypatch.setattr(inbox_sheet, "_client", lambda account, who: Sheet())
    monkeypatch.setattr(inbox_sheet, "_row", lambda cells: next(r for r in rows if r["id"] == cells[0]))
    monkeypatch.setattr(inbox_sheet, "_read", lambda: {"Asha": {"auto": True}})
    assert inbox_sheet.poll("Asha") == {"new": 2, "added": 1}
    assert [i["id"] for i in desktop.waiting_for("Asha")["items"]] == ["a" * 32]
    assert not _row_now(tid)["deleted"]


def test_the_phone_page_asks_for_a_change(phone):  # noqa: F811
    asha = phone.browser()
    metro = _txn_id(3)  # "Metro card 1" in Asha-HDFC on the simulated phone
    status, view = asha.post("/api/phone_queue/change", {"profile": "Asha-HDFC", "transaction_id": metro,
                                                         "after": {"date": "2026-12-01", "description": "Metro", "amount": 520, "category": "Travel"}})
    assert status == 200
    first = view["items"][0]
    assert first["change"]["kind"] == "edit" and first["change"]["after"]["description"] == "Metro"
    assert asha.post("/api/phone_queue/change", {"profile": "Asha-HDFC", "transaction_id": _txn_id(1)}) == \
        (422, {"detail": "It's a transfer: change it on the desktop."})
    assert asha.post(f"/api/phone_queue/{first['id']}/remove")[0] == 200  # taken back, like any queued one
