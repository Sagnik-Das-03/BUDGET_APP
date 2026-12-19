"""The spending calendar: each day, against a usual one."""
from datetime import date

import pytest

from app.api.transactions import spending_days
from app.dashboard import days, recurring
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

TODAY = date(2026, 12, 10)


@pytest.fixture()
def add(session):
    categories, account = CategoryRepository(session), AccountRepository(session).get_or_create("Primary")

    def add(day, description, amount, category="Food-Order", kind=TransactionType.expense):
        TransactionRepository(session).create(date=date(*day), description=description, amount=amount, transaction_type=kind,
                                              category=categories.get_by_name(category), account=account)
        session.commit()
    return add


def test_nothing_yet(session):
    out = days.by_day(session, 2026, today=TODAY)
    assert (out["days"], out["due"], out["usual"], out["first"]) == ([], [], None, TODAY)


def test_bills_are_kept_apart_in_every_month(session, add):
    for m in range(1, 13):
        add((2026, m, 3), "Rent", 22000, "RENT")
        add((2026, m, 3), f"Shop {'abcdefghijkl'[m - 1]}", 100 * m)
    out = days.by_day(session, 2026, today=TODAY)
    assert len(out["days"]) == 12
    assert all(d["bills"] == 22000 and d["spent"] == 100 * d["date"].month for d in out["days"])
    assert [i["bill"] for i in out["days"][0]["items"]] == [True, False]
    assert out["usual"] == 650 and out["usual_with_bills"] == 22650


def test_a_bill_that_stopped_is_still_one_and_a_new_one_counts_from_the_start(session, add):
    for m in range(1, 5):
        add((2026, m, 7), "Old gym", 900, "Utilities")
    for m in range(9, 13):
        add((2026, m, 7), "New gym", 1200, "Utilities")
    out = days.by_day(session, 2026, today=TODAY)
    assert sum(d["bills"] for d in out["days"]) == 4 * 900 + 4 * 1200
    assert not any(d["spent"] for d in out["days"])


def test_not_recurring_means_everyday(session, add):
    for m in range(8, 13):
        add((2026, m, 7), "Weekend trip", 900, "Utilities")
    (trip,) = recurring.find(recurring.load(session), TODAY)
    recurring.set_ignored(session, [trip.key])
    assert all(d["spent"] == 900 for d in days.by_day(session, 2026, today=TODAY)["days"])


def test_income_and_money_set_aside_are_not_spending(session, add):
    add((2026, 12, 1), "Salary", 90000, "Income", TransactionType.income)
    add((2026, 12, 2), "Index fund", 8000, "SIP")
    assert days.by_day(session, 2026, today=TODAY)["days"] == []


def test_the_usual_day_looks_a_year_back_and_not_ahead(session, add):
    add((2024, 12, 1), "Long ago", 9999)
    for d in range(1, 6):
        add((2025, 12, d), f"Lunch {'abcde'[d - 1]}", 100 * d)
    add((2026, 1, 20), "Entered ahead", 5000)
    out = days.by_day(session, 2026, today=date(2026, 1, 2))
    assert out["usual"] == 300
    assert [d["date"] for d in out["days"]] == [date(2026, 1, 20)]
    assert out["first"] == date(2024, 12, 1)


def test_a_week_over_new_year_has_both_years(session, add):
    add((2025, 12, 30), "Before", 10)
    add((2026, 1, 2), "After", 20)
    for year in (2025, 2026):
        assert [d["date"] for d in days.by_day(session, year, today=TODAY)["days"]] == [date(2025, 12, 30), date(2026, 1, 2)]


def test_what_is_still_due(session, add):
    for m in range(6, 12):
        add((2026, m, 8), "Electricity", 2700, "Utilities")
        add((2026, m, 25), "Insurance", 500, "Utilities")
    due = {d["name"]: d["date"] for d in days.by_day(session, 2026, today=TODAY)["due"]}
    assert due == {"Electricity": date(2026, 12, 11), "Insurance": date(2026, 12, 25)}
    assert days.by_day(session, 2025, today=TODAY)["due"] == []
    assert days.by_day(session, 2026, today=date(2026, 12, 31))["due"] == []


def test_the_page_filters_apply_but_bills_are_still_known(session, add):
    for m in range(6, 13):
        add((2026, m, 3), "Rent", 22000, "RENT")
    add((2026, 12, 4), "Zomato", 400)
    add((2026, 12, 4), "Blinkit", 300, "Quick-Commerce")

    def ask(**filters):
        return spending_days(**{"year": 2026, "category": None, "category_exclude": False, "account": None, "account_exclude": False,
                                "search": None, "session": session, **filters})
    food = ask(category=["Food-Order"])
    assert [(d["spent"], d["bills"]) for d in food["days"]] == [(400, 0)] and food["due"] == []
    assert [d["spent"] for d in ask(search="blink")["days"]] == [300]
    rent = ask(category=["RENT"])
    assert rent["usual"] is None and rent["usual_with_bills"] == 22000 and len(rent["days"]) == 7
    assert [d["spent"] for d in ask(category=["RENT"], category_exclude=True)["days"]] == [700]
    assert len(ask()["days"]) == 8
