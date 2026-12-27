"""A sync that fails halfway, or meets an edit made in the Sheet meanwhile,
never adds a transaction twice or writes one onto another's row."""
from datetime import date

import pytest

from app.models import Transaction, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas.goals import BudgetIn
from app.schemas.imports import ImportRowIn
from app.schemas.transactions import SplitPartIn, TransactionIn
from app.sheets import mapping
from app.sync import engine

SID = "sheet"
TAB = engine.TRANSACTIONS_SHEET


def typed(description: str, amount: str = "50", tid: str = "") -> list[str]:
    return [tid, "2026-12-20", description, "Food-Order", "", amount, "Expense", "", "", ""]


def start(sheets, rows: list[list[str]]) -> None:
    sheets.ensure_sheet(SID, TAB)  # made first: the fake empties a tab it makes
    sheets.overwrite(SID, TAB, rows)


def cycle(session, sheets):
    """Pull, then push, as one sync does."""
    out = engine.pull(session, sheets, SID, sheets.get_rows(SID, TAB))
    engine.push(session, sheets, SID, out["id_to_row_number"])


def descriptions(session) -> list[str]:
    return sorted(t.description for t in session.query(Transaction))


def test_a_row_typed_in_the_sheet_stays_one_when_its_id_cant_be_written(session, sheets):
    start(sheets, [mapping.HEADERS, typed("Chai")])
    real = sheets.update_rows

    def offline(*a, **k):
        raise TimeoutError("network")
    sheets.update_rows = offline
    with pytest.raises(TimeoutError):
        engine.pull(session, sheets, SID, sheets.get_rows(SID, TAB))
    session.rollback()  # as the sync does before logging the failure
    sheets.update_rows = real
    cycle(session, sheets)
    cycle(session, sheets)
    assert descriptions(session) == ["Chai"]
    rows = sheets.get_rows(SID, TAB)[1:]
    assert len(rows) == 1 and rows[0][0]  # one row, with its id now


def test_a_failed_pull_keeps_nothing_half_read(session, sheets, monkeypatch):
    start(sheets, [mapping.HEADERS, typed("Chai")])

    def offline(*a, **k):
        raise TimeoutError("network")
    monkeypatch.setattr(sheets, "update_rows", offline)
    summary = engine.run_sync_cycle(session, sheets, SID)
    assert any(e.startswith("pull:") for e in summary["errors"])
    assert descriptions(session) == []  # the log line is kept, the half-read row isn't


def _add(session, description: str, day: int = 20) -> Transaction:
    txn = TransactionRepository(session).create(
        date=date(2026, 12, day), description=description, amount=100.0,
        transaction_type=TransactionType.expense,
        category=CategoryRepository(session).add("Food-Order"),
        account=AccountRepository(session).default(),
    )
    session.commit()
    return txn


def test_an_update_lands_on_its_own_row_after_a_row_above_it_was_deleted(session, sheets):
    start(sheets, [mapping.HEADERS])
    _add(session, "Rent")
    _add(session, "Bus")
    chai = _add(session, "Chai", day=1)  # the oldest: the bottom row, newest first
    cycle(session, sheets)
    rows = sheets.get_rows(SID, TAB)
    assert [r[2] for r in rows[1:]][-1] == "Chai"
    out = engine.pull(session, sheets, SID, rows)  # the sync reads the Sheet...
    TransactionRepository(session).update(chai.transaction_id, description="Chai and samosa")
    session.commit()
    kept = rows[2]  # the middle row
    del sheets.values[TAB][1]  # ...then the top row is deleted on the phone
    engine.push(session, sheets, SID, out["id_to_row_number"])
    after = [(r[0], r[2]) for r in sheets.get_rows(SID, TAB)[1:] if any(r)]
    # Chai changed in its own row; the other row untouched, and nothing added twice.
    assert after == [(kept[0], kept[2]), (chai.transaction_id, "Chai and samosa")]


def test_tidying_never_overwrites_a_tab_changed_since_it_was_read(session, sheets):
    start(sheets, [mapping.HEADERS, typed("Old", tid="T1"), [""] * 10, typed("New", tid="T2")])
    real_get = sheets.get_rows
    reads = []

    def get_rows(*a):
        reads.append(1)
        rows = real_get(*a)
        if len(reads) == 2:  # someone adds a row between the read and the rewrite
            sheets.values[TAB].append(typed("Typed meanwhile", tid="T3"))
            rows = real_get(*a)
        return rows
    sheets.get_rows = get_rows
    out = engine.compact_and_sort(sheets, SID)
    assert out.get("changed_meanwhile")
    assert "Typed meanwhile" in [r[2] for r in real_get(SID, TAB)[1:]]


@pytest.mark.parametrize("typed_amount", ["inf", "Infinity", "-inf", "NaN", "1e400"])
def test_an_amount_typed_in_the_sheet_must_be_a_real_number(session, sheets, typed_amount):
    start(sheets, [mapping.HEADERS, typed("Typo", amount=typed_amount), typed("Chai", amount="1e2")])
    out = engine.pull(session, sheets, SID, sheets.get_rows(SID, TAB))
    assert descriptions(session) == ["Chai"]  # 1e2 is a real number: 100
    assert out["counts"]["errors"] == 1  # the typo stays in the Sheet, noted in the sync log


@pytest.mark.parametrize("bad", [float("inf"), float("-inf"), float("nan"), 0, -5])
def test_amounts_must_be_real_positive_numbers(bad):
    base = dict(date="2026-12-01", description="x", transaction_type="Expense", category="c")
    for model, fields in ((TransactionIn, base), (ImportRowIn, base), (SplitPartIn, {"category": "c"})):
        with pytest.raises(ValueError):
            model(**fields, amount=bad)
    if bad != bad or abs(bad) == float("inf"):
        with pytest.raises(ValueError):
            BudgetIn(category="c", goal_amount=bad)
