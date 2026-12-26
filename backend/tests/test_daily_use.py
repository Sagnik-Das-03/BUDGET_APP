"""v1.60: one tap for an expected payment, and Quick add's favourites."""
from datetime import date

import pytest
from fastapi import HTTPException

from app.api import recurring as recurring_api, transactions as transactions_api
from app.models import Transaction, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

TODAY = date(2026, 12, 26)


class Today(date):
    @classmethod
    def today(cls):
        return TODAY


@pytest.fixture()
def add(session, monkeypatch):
    monkeypatch.setattr(recurring_api, "date_type", Today)
    monkeypatch.setattr(transactions_api, "date_type", Today)
    categories, accounts = CategoryRepository(session), AccountRepository(session)

    def add(day, description, amount, category="Utilities", account="Primary", kind=TransactionType.expense):
        TransactionRepository(session).create(date=date(*day), description=description, amount=amount, transaction_type=kind,
                                              category=categories.add(category), account=accounts.get_or_create(account))
        session.commit()
    return add


def rent_key(session):
    (rent,) = [s for s in recurring_api.list_recurring(session)["items"] if s["name"].startswith("Rent")]
    return rent["key"]


def test_one_tap_adds_the_bill_like_last_time_dated_today(session, add):
    for m in range(7, 12):
        add((2026, m, 3), f"Rent (03/{m:02d}/26)", 22000 if m < 11 else 23000, "RENT", "HDFC")
    out = recurring_api.add_payment(recurring_api.AddIn(key=rent_key(session)), session)
    assert (out.description, out.amount, out.category, out.account, out.date) == \
        ("Rent (26/12/26)", 23000, "RENT", "HDFC", TODAY)
    assert session.query(Transaction).count() == 6
    # Now it's paid: a second tap doesn't add it twice.
    with pytest.raises(HTTPException) as again:
        recurring_api.add_payment(recurring_api.AddIn(key=rent_key(session)), session)
    assert again.value.status_code == 409 and session.query(Transaction).count() == 6


def test_a_payment_no_longer_in_the_list_isnt_added(session, add):
    with pytest.raises(HTTPException) as gone:
        recurring_api.add_payment(recurring_api.AddIn(key="nothing like this"), session)
    assert gone.value.status_code == 404


@pytest.mark.parametrize("written, today_written", [
    ("Rent (09/12/26)", "Rent (26/12/26)"), ("Mutton (06/12/2026)", "Mutton (26/12/2026)"),
    ("Gym (3-11-26)", "Gym (26-12-26)"), ("Netflix", "Netflix"), ("Plan (Pro 2)", "Plan (Pro 2)"),
])
def test_the_date_at_the_end_is_made_todays_the_same_way(written, today_written):
    assert recurring_api.dated_today(written, TODAY) == today_written


def test_favourites_are_what_is_entered_the_same_way_often(session, add):
    for day in (1, 5, 9, 14):
        add((2026, 12, day), "Chai", 20 if day < 14 else 25, "Food", "UPI")
    for day in (2, 6, 10):
        add((2026, 12, day), "Metro", 60, "Travel", "UPI")
    add((2026, 12, 3), "Metro", 60, "Travel", "HDFC")  # another account: another favourite, too rare
    add((2026, 12, 4), "Flight", 9000, "Travel")
    for m in (1, 2, 3, 4):
        add((2026, m, 1), "Old habit", 10, "Food")  # more than four months ago
    favourites = transactions_api.frequent(session)
    assert [(f["description"], f["amount"], f["account"], f["times"]) for f in favourites] == \
        [("Chai", 25, "UPI", 4), ("Metro", 60, "UPI", 3)]
