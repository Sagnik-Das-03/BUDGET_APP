"""Yearly set-aside funds (app/money/yearly.py): how much a month, and how far
along each should be, for bills found a year apart and ones typed in."""
from datetime import date

import pytest
from fastapi import HTTPException

from app.api import yearly as api
from app.dashboard import recurring
from app.models import TransactionType
from app.money import yearly
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository


def _paid(session, d, amount=24000, description="Car insurance"):
    TransactionRepository(session).create(
        date=d, description=description, amount=amount, transaction_type=TransactionType.expense,
        category=CategoryRepository(session).get_or_create("Insurance"), account=AccountRepository(session).get_or_create("Primary"))


def test_a_fund_grows_a_months_share_each_month():
    start, due = date(2026, 3, 10), date(2027, 3, 10)
    assert [yearly.fund("k", "Car", 24000, start, due, today, "added").saved for today in (
        date(2026, 3, 25), date(2026, 4, 1), date(2026, 12, 27), date(2027, 3, 1))] == [0, 2000, 18000, 24000]
    f = yearly.fund("k", "Car", 24000, start, due, date(2026, 12, 27), "added")
    assert (f.monthly, f.months_left) == (2000, 3)


def test_an_overdue_fund_is_full_not_more():
    f = yearly.fund("k", "Car", 1200, date(2025, 1, 5), date(2026, 1, 5), date(2026, 3, 1), "found")
    assert (f.saved, f.months_left) == (1200, 0)


@pytest.mark.parametrize("today, due", [
    (date(2026, 12, 27), date(2027, 3, 15)),   # later this year: next year's
    (date(2026, 2, 1), date(2026, 3, 15)),     # still to come this year
    (date(2026, 3, 15), date(2026, 3, 15)),    # due today
    (date(2026, 3, 16), date(2027, 3, 15)),    # just passed
])
def test_the_next_due_date(today, due):
    assert yearly.next_due(3, 15, today) == due


def test_the_31st_in_a_short_month_is_its_last_day():
    assert yearly.next_due(2, 31, date(2027, 1, 1)) == date(2027, 2, 28)


def test_a_bill_paid_a_year_apart_is_found_and_one_said_not_to_repeat_isnt(session):
    today = date(2026, 12, 27)
    _paid(session, date(2025, 3, 10))
    _paid(session, date(2026, 3, 12))
    _paid(session, date(2025, 6, 1), 999, "Concert")  # once: not yearly
    session.commit()
    [found] = yearly.funds(session, today)
    assert (found.name, found.source, found.amount, found.due) == ("Car insurance", "found", 24000, date(2027, 3, 12))
    assert (found.saved, found.monthly, found.months_left) == (18000, 2000, 3)
    recurring.set_ignored(session, [found.key])
    assert yearly.funds(session, today) == []


def test_typed_costs_are_added_listed_by_due_date_and_removed(session):
    out = api.add_cost(api.AddIn(name=" School fees ", amount=60000, month=6), session)
    out = api.add_cost(api.AddIn(name="Property tax", amount=6000, month=1, day=31), session)
    names = [f["name"] for f in out["funds"]]
    assert set(names) == {"School fees", "Property tax"}
    dues = [f["due"] for f in out["funds"]]
    assert dues == sorted(dues)
    assert out["monthly"] == round(60000 / 12 + 500, 2)
    fees = next(f for f in out["funds"] if f["name"] == "School fees")
    assert fees["source"] == "added" and fees["key"].startswith("added|")
    out = api.remove_cost(fees["key"].split("|", 1)[1], session)
    assert [f["name"] for f in out["funds"]] == ["Property tax"]
    with pytest.raises(HTTPException) as gone:
        api.remove_cost("nope", session)
    assert gone.value.status_code == 404


def test_a_cost_needs_a_real_amount_and_month():
    for bad in ({"amount": 0, "month": 3}, {"amount": float("inf"), "month": 3}, {"amount": 10, "month": 13}):
        with pytest.raises(ValueError):
            api.AddIn(name="x", **bad)


# ---------- save-up targets ----------

def test_a_target_is_spread_from_the_day_it_was_added_to_its_month(session):
    yearly.add_target(session, "Laptop", 60000, date(2027, 6, 20), today=date(2026, 12, 30))
    (t,) = yearly.targets(session, date(2026, 12, 30))
    assert (t.name, t.amount, t.due, t.monthly, t.saved, t.months_left, t.source) == \
        ("Laptop", 60000, date(2027, 6, 1), 10000, 0, 6, "target")  # December to June: 6 months
    (t,) = yearly.targets(session, date(2027, 3, 15))
    assert (t.saved, t.months_left) == (30000, 3)
    (t,) = yearly.targets(session, date(2027, 6, 30))
    assert (t.saved, t.months_left) == (60000, 0)  # its month: all of it
    assert yearly.targets(session, date(2027, 7, 1)) == []  # then it ends


def test_a_target_this_month_is_all_of_it_now_and_a_past_month_is_refused(session):
    yearly.add_target(session, "Gift", 5000, date(2026, 12, 1), today=date(2026, 12, 30))
    (t,) = yearly.targets(session, date(2026, 12, 30))
    assert t.monthly == 5000
    with pytest.raises(ValueError, match="this month or a later one"):
        yearly.add_target(session, "Late", 100, date(2026, 11, 1), today=date(2026, 12, 30))


def test_targets_through_the_api(session):
    body = api.add_target(api.TargetIn(name=" Trip ", amount=24000, due=date(date.today().year + 1, 1, 1)), session)
    (t,) = body["targets"]
    assert t["name"] == "Trip" and body["monthly"] == t["monthly"] > 0
    assert api.remove_target(t["key"].split("|")[1], session) == {"targets": [], "monthly": 0}
    with pytest.raises(HTTPException) as caught:
        api.remove_target("nope", session)
    assert caught.value.status_code == 404
    with pytest.raises(HTTPException) as caught:
        api.add_target(api.TargetIn(name="Old", amount=1, due=date(2020, 1, 1)), session)
    assert caught.value.status_code == 422
