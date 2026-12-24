"""Splitting one transaction into parts with their own categories, and back."""
from datetime import date

import pytest
from fastapi import HTTPException

from app.api.transactions import list_transactions, split_transaction, unsplit_transaction
from app.dashboard.calculations import totals
from app.models import TransactionType, TransferLink
from app.money import splits
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import SplitIn

DAY = date(2026, 12, 5)


@pytest.fixture
def bill(session):
    AccountRepository(session).ensure_default()
    cats = CategoryRepository(session)
    cats.ensure_defaults()
    txn = TransactionRepository(session).create(
        date=DAY, description="DMart", amount=1200.0, transaction_type=TransactionType.expense,
        category=cats.add("Groceries"), account=AccountRepository(session).resolve(None), notes="weekly")
    session.commit()
    return txn


def parts(*pairs):
    return SplitIn(parts=[{"category": c, "amount": a} for c, a in pairs])


def listed(session):
    return {t.transaction_id: t for t in list_transactions(
        year=None, month=None, category=None, category_exclude=False, account=None, account_exclude=False,
        type=None, date_from=None, date_to=None, amount_min=None, amount_max=None, search=None, session=session)}


def test_a_split_keeps_the_row_and_adds_the_other_parts(session, bill):
    made = split_transaction(bill.transaction_id, parts(("Groceries", 900), ("Household", 300)), session)
    assert [(t.category, t.amount) for t in made] == [("Groceries", 900), ("Household", 300)]
    assert made[0].transaction_id == bill.transaction_id
    assert {(t.description, t.date, t.notes) for t in made} == {("DMart", DAY, "weekly")}

    rows = listed(session)
    assert len(rows) == 2
    assert [(r.split_part, r.split_parts, r.split_total) for r in sorted(rows.values(), key=lambda r: r.split_part)] \
        == [(1, 2, 1200), (2, 2, 1200)]
    assert {r.split_of for r in rows.values()} == {bill.transaction_id}
    # Spending stays the same, now in two categories.
    assert totals(session, DAY, DAY)["expenses"] == 1200


def test_parts_must_add_up_and_have_categories(session, bill):
    for bad in (parts(("Groceries", 900), ("Household", 200)), parts(("Groceries", 1200), ("Household", 0.004))):
        with pytest.raises(Exception):
            split_transaction(bill.transaction_id, bad, session)
    CategoryRepository(session).ensure_transfer()
    with pytest.raises(HTTPException) as e:
        split_transaction(bill.transaction_id, parts(("Groceries", 900), ("Transfer", 300)), session)
    assert e.value.status_code == 400
    assert TransactionRepository(session).get_by_transaction_id(bill.transaction_id).amount == 1200


def test_unsplit_puts_it_back_and_undo_splits_again(session, bill):
    made = split_transaction(bill.transaction_id, parts(("Groceries", 700), ("Household", 300), ("Snacks", 200)), session)
    out = unsplit_transaction(made[2].transaction_id, session)  # from any part
    assert out["parts"] == [{"category": "Groceries", "amount": 700}, {"category": "Household", "amount": 300},
                            {"category": "Snacks", "amount": 200}]
    rows = listed(session)
    assert list(rows) == [bill.transaction_id]
    back = rows[bill.transaction_id]
    assert (back.category, back.amount, back.split_of) == ("Groceries", 1200, None)
    assert len(TransactionRepository(session).list_trash()) == 2  # the other parts

    again = split_transaction(bill.transaction_id, SplitIn(parts=out["parts"]), session)
    assert [t.amount for t in again] == [700, 300, 200]


def test_a_deleted_part_comes_back_into_the_split(session, bill):
    made = split_transaction(bill.transaction_id, parts(("Groceries", 900), ("Household", 300)), session)
    repo = TransactionRepository(session)
    repo.soft_delete(made[1].transaction_id)
    session.commit()
    assert listed(session)[bill.transaction_id].split_parts == 1
    repo.restore(made[1].transaction_id)
    session.commit()
    assert listed(session)[bill.transaction_id].split_parts == 2


def test_no_splitting_a_transfer_and_no_pairing_a_part(session, bill):
    session.add(TransferLink(transaction_id=bill.transaction_id, other_profile="Other", other_transaction_id="x"))
    session.commit()
    with pytest.raises(HTTPException) as e:
        split_transaction(bill.transaction_id, parts(("Groceries", 900), ("Household", 300)), session)
    assert e.value.status_code == 409


def test_a_part_is_not_free_to_be_a_transfer(session, bill):
    from app.money import transfers
    made = split_transaction(bill.transaction_id, parts(("Groceries", 900), ("Household", 300)), session)
    assert not transfers._free(session, TransactionRepository(session).get_by_transaction_id(made[1].transaction_id))
    with pytest.raises(splits.SplitError):
        splits.split(session, made[1].transaction_id, [("A", 100), ("B", 200)])


def test_the_import_still_knows_the_split_row(session, bill):
    split_transaction(bill.transaction_id, parts(("Groceries", 900), ("Household", 300)), session)
    found = TransactionRepository(session).find_duplicates(date=DAY, amount=1200, transaction_type="Expense")
    assert [t.transaction_id for t in found] == [bill.transaction_id]
    # A part on its own isn't a match for the statement line's amount.
    assert TransactionRepository(session).find_duplicates(date=DAY, amount=900, transaction_type="Expense") == []


def test_unsplit_still_works_when_the_original_was_deleted_for_good(session, bill):
    made = split_transaction(bill.transaction_id, parts(("Groceries", 900), ("Household", 300)), session)
    repo = TransactionRepository(session)
    repo.soft_delete(bill.transaction_id)
    session.commit()
    assert repo.permanent_delete(bill.transaction_id) == "deleted"
    session.commit()
    out = unsplit_transaction(made[1].transaction_id, session)
    assert out["parts"] == [{"category": "Household", "amount": 300}]
    left = listed(session)[made[1].transaction_id]
    assert (left.amount, left.split_of) == (300, None)  # kept as it is, no longer a split


def test_unsplit_after_a_rename_puts_back_the_new_name(session, bill):
    """A split remembers the row's category by name, for Unsplit: renaming the
    category mustn't bring the old name back."""
    split_transaction(bill.transaction_id, parts(("Groceries", 900), ("Household", 300)), session)
    cats = CategoryRepository(session)
    cats.rename(cats.add("Groceries").id, "Food")
    session.commit()
    unsplit_transaction(bill.transaction_id, session)
    assert listed(session)[bill.transaction_id].category == "Food"
    assert "Groceries" not in {c.name for c in cats.list(include_inactive=True)}
