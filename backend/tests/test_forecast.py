"""What repeats every month, and where the month is heading."""
import json
from datetime import date, timedelta

import pytest
from fastapi import HTTPException

from app.api import recurring as api
from app.dashboard import forecast, recurring
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

TODAY = date(2026, 12, 10)
MONTHS = [(2026, m) for m in range(6, 12)]


@pytest.fixture()
def add(session):
    categories, account = CategoryRepository(session), AccountRepository(session).get_or_create("Primary")

    def add(day, description, amount, category="Utilities", kind=TransactionType.expense):
        TransactionRepository(session).create(date=date(*day), description=description, amount=amount, transaction_type=kind,
                                              category=categories.get_by_name(category), account=account)
        session.commit()
    return add


def found(session, today=TODAY, **by):
    items = recurring.find(recurring.load(session), today)
    return [s for s in items if all(getattr(s.last, k) == v for k, v in by.items())]


@pytest.mark.parametrize("written", ["Rent (03/{m:02d})", "Rent {m}/2026", "RENT", "Rent for {name} 2026", "Rent - {name}"])
def test_a_bill_is_found_however_the_month_is_written(session, add, written):
    for y, m in MONTHS:
        add((y, m, 3), written.format(m=m, name=date(y, m, 1).strftime("%B")), 22000, "RENT")
    (rent,) = found(session)
    assert (rent.amount, rent.day, rent.status, rent.was) == (22000, 3, "due", None)


def test_what_is_not_a_monthly_payment(session, add):
    for y, m in MONTHS:
        for day in (2, 9, 16, 23):  # often, not monthly
            add((y, m, day), "Coffee", 150, "Food-Order")
        add((y, m, m), "Shoes", 400 * (m - 5) ** 2, "Shopping")  # never the same amount
    for m in (6, 7, 8):
        add((2026, m, 5), "Old gym", 900)  # stopped
    for m in (10, 11):
        add((2026, m, 5), "New app", 99)  # only twice so far
    assert found(session) == []


def test_two_loans_written_the_same_way_are_two(session, add):
    for y, m in MONTHS:
        add((y, m, 5), "EMI", 5000)
        add((y, m, 7), "EMI", 8000)
    assert [(s.amount, s.day) for s in found(session)] == [(8000, 7), (5000, 5)]


def test_a_price_rise_is_noticed_and_expected_to_stay(session, add):
    for y, m in MONTHS:
        add((y, m, 20), "Netflix", 649 if m < 11 else 899, "Subscriptions")
    (netflix,) = found(session)
    assert (netflix.was, netflix.amount, netflix.status) == (649, 899, "due")


@pytest.mark.parametrize("today, paid, status", [
    ((2026, 12, 1), None, "due"), ((2026, 12, 10), None, "due"), ((2026, 12, 11), None, "missing"),
    ((2026, 12, 4), (2026, 12, 4), "paid"), ((2026, 12, 2), (2026, 11, 30), "paid"),  # before it was due
])
def test_where_a_bill_stands(session, add, today, paid, status):
    for y, m in MONTHS[:-1] if paid == (2026, 11, 30) else MONTHS:
        add((y, m, 3), "Rent", 22000, "RENT")
    if paid:
        add(paid, "Rent", 22000, "RENT")
    (rent,) = found(session, date(*today))
    assert rent.status == status


def test_a_salary_is_known_by_its_amount(session, add):
    for (y, m), words in zip(MONTHS, ("Paycheck June", "Salary credited", "ACME payroll", "Pay Sep", "From ACME", "Salary Nov")):
        add((y, m, 28), words, 90000, "Income", TransactionType.income)
    (salary,) = found(session)
    assert (salary.last.kind, salary.amount) == ("income", 90000)


def month_of_spending(add, y, m, until=31, food=300):
    """Rent on the 3rd, internet on the 20th, food every day."""
    day = date(y, m, 1)
    while day.month == m and day.day <= until:
        add((y, m, day.day), f"Lunch {day.day}", food, "Food-Order")
        day += timedelta(days=1)
    for when, name, amount, category in ((3, "Rent", 20000, "RENT"), (20, "Internet", 1000, "Utilities")):
        if when <= until:
            add((y, m, when), name, amount, category)
    add((y, m, 1), "Salary", 60000, "Income", TransactionType.income)


def test_the_month_is_bills_plus_everyday_spending(session, add):
    for y, m in MONTHS:
        month_of_spending(add, y, m)
    add((2026, 11, 15), "Flight", 18000, "Travel")  # not a habit
    month_of_spending(add, 2026, 12, until=10)
    f = forecast.month_end(session, TODAY)
    assert (f["ready"], f["days_left"], f["spent"], f["bills"]) == (True, 21, 23000, 1000)
    assert [b["name"] for b in f["bills_due"]] == ["Internet"]
    assert f["everyday_total"] == pytest.approx(21 * 300) and f["expenses"] == pytest.approx(30300)
    assert f["savings_rate"] == pytest.approx((60000 - 30300) / 60000, abs=1e-4)
    # Only November, with its flight, was far off.
    assert f["accuracy"]["checked"] == 4 and f["accuracy"]["times"] == 3 and f["accuracy"]["within"] < 400
    line = f["line"]
    assert len(line["spent"]) == 10 and len(line["expected"]) == 22 and line["expected"][0] == line["spent"][-1] == 23000
    assert line["expected"][-1] == pytest.approx(f["expenses"], abs=0.05)
    assert line["expected"][10] - line["expected"][9] == pytest.approx(1300, abs=0.05)  # the internet bill, on the 20th


def test_a_faster_month_counts_but_a_single_splurge_does_not_run_on(session, add):
    for y, m in MONTHS:
        month_of_spending(add, y, m)
    month_of_spending(add, 2026, 12, until=10, food=450)
    faster = forecast.month_end(session, TODAY)["everyday_total"]
    assert 21 * 300 < faster < 21 * 450
    add((2026, 12, 9), "Laptop", 70000, "Shopping")
    assert forecast.month_end(session, TODAY)["everyday_total"] == faster


def test_a_budget_that_will_not_hold(session, add):
    for y, m in MONTHS:
        month_of_spending(add, y, m)
    month_of_spending(add, 2026, 12, until=10)
    categories, budgets = CategoryRepository(session), BudgetRepository(session)
    budgets.set_goal(categories.get_by_name("Food-Order"), 8000, None)
    budgets.set_goal(categories.get_by_name("Utilities"), 1000, None)  # just enough
    budgets.set_goal(categories.get_by_name("RENT"), 15000, None)  # over already, said elsewhere
    session.commit()
    assert [(b["category"], b["actual"], b["heading"]) for b in forecast.month_end(session, TODAY)["over_budget"]] == [
        ("Food-Order", 3000, 9300)]


def test_without_enough_history_nothing_is_claimed(session, add):
    assert forecast.month_end(session, TODAY) == {"ready": False}
    add((2026, 10, 20), "Lunch", 300, "Food-Order")  # October is not a full month
    add((2026, 11, 20), "Lunch", 300, "Food-Order")
    assert forecast.month_end(session, TODAY) == {"ready": False}


def test_on_the_last_day_nothing_is_left_to_expect(session, add):
    for y, m in MONTHS:
        month_of_spending(add, y, m)
    f = forecast.month_end(session, date(2026, 11, 30))
    assert f["expenses"] == f["spent"] == 30000 and f["line"]["expected"] == [] and f["accuracy"] is None


def test_a_wrong_guess_can_be_corrected_and_taken_back(session, add):
    today = date.today()
    for n in range(1, 5):
        add(((today.replace(day=1) - timedelta(days=30 * n - 10)).timetuple())[:3], "Chai", 500, "Food-Order")
    (chai,) = api.list_recurring(session)["items"]
    after = api.ignore(api.IgnoreIn(key=chai["key"]), session)
    assert after["items"] == [] and [s["key"] for s in after["ignored"]] == [chai["key"]]
    assert json.loads(api.recurring.AppSettingRepository(session).get(recurring.IGNORED_KEY)) == [chai["key"]]
    assert len(api.ignore(api.IgnoreIn(key=chai["key"], ignored=False), session)["items"]) == 1
    with pytest.raises(HTTPException):
        api.ignore(api.IgnoreIn(key="made up"), session)
