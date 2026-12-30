"""Envelopes: the monthly budget is the median income of the 6 full months
before, goals are a percent of it, each month starts fresh, and what was left
unspent is tracked month by month."""
from datetime import date

import pytest
from fastapi import HTTPException

from app.api import budgets as budgets_api
from app.dashboard import calculations as calc
from app.dashboard import envelopes
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import BudgetIn

TODAY = date(2026, 12, 23)  # the 6 full months before: June to November; 9 days left with today


def add(session, day, amount, category, kind=TransactionType.expense):
    TransactionRepository(session).create(
        date=day, description=category, amount=amount, transaction_type=kind,
        category=CategoryRepository(session).add(category), account=AccountRepository(session).resolve(None))


def salary(session, months=range(6, 12), amount=50000, year=2026):
    for month in months:
        add(session, date(year, month, 1), amount, "Income", TransactionType.income)


def goal(session, category, percent=None, amount=0.0, period_key=None):
    BudgetRepository(session).set_goal(CategoryRepository(session).add(category), amount, period_key, percent)


def test_the_budget_is_the_median_month_so_a_bonus_doesnt_move_it(session):
    salary(session)
    add(session, date(2026, 9, 20), 100000, "Income", TransactionType.income)  # a bonus
    add(session, date(2026, 12, 1), 50000, "Income", TransactionType.income)  # this month isn't over: left out
    add(session, date(2026, 5, 1), 999999, "Income", TransactionType.income)  # before the 6 months: left out
    session.commit()
    base = calc.income_base(session, "2026-12")
    assert base["median"] == 50000 and base["average"] == 66666.67
    assert [m["period_key"] for m in base["months"]] == ["2026-06", "2026-07", "2026-08", "2026-09", "2026-10", "2026-11"]


def test_no_budget_until_three_months_have_anything(session):
    salary(session, months=(10, 11))
    session.commit()
    assert calc.income_base(session, "2026-12") is None
    add(session, date(2026, 9, 5), 300, "Food-Order")  # a month with spending only counts, as no income
    session.commit()
    assert calc.income_base(session, "2026-12")["median"] == 50000  # 0, 50000, 50000


def test_a_percent_goal_follows_income_and_an_amount_waits_for_a_budget(session):
    salary(session)
    goal(session, "Food-Order", percent=10, amount=1)
    goal(session, "Shopping", amount=2000)
    session.commit()
    assert calc.budget_goals(session, "2026-12") == {"Food-Order": 5000, "Shopping": 2000}
    salary(session, months=(12,), amount=110000)  # a raise in December: January's budget is higher
    session.commit()
    assert calc.budget_goals(session, "2027-01")["Food-Order"] == 5000  # median of 50000 x5 and 110000
    salary(session, months=(1, 2, 3), amount=110000, year=2027)
    session.commit()
    assert calc.budget_goals(session, "2027-04")["Food-Order"] == 11000  # October to March: 50000 x2, 110000 x4


def test_envelopes_this_month_and_what_is_safe_to_spend(session):
    salary(session)
    goal(session, "Food-Order", percent=10)  # 5000
    goal(session, "Shopping", percent=4)  # 2000
    goal(session, "SIP", percent=20)  # a target: money set aside, never "safe to spend"
    add(session, date(2026, 12, 10), 1400, "Food-Order")
    add(session, date(2026, 12, 11), 2500, "Shopping")  # over
    add(session, date(2026, 12, 12), 700, "Travel")  # no envelope
    add(session, date(2026, 11, 10), 4200, "Food-Order")  # last month: 800 left
    session.commit()
    v = envelopes.view(session, today=TODAY)
    rows = {r["category"]: r for r in v["envelopes"]}
    assert rows["Food-Order"]["goal"] == 5000 and rows["Food-Order"]["left"] == 3600 and rows["Food-Order"]["per_day"] == 400
    assert rows["Shopping"]["left"] == -500 and rows["Shopping"]["per_day"] == 0
    assert rows["SIP"]["kind"] == "target" and rows["SIP"]["per_day"] is None
    assert rows["Food-Order"]["last_month"] == {"goal": 5000, "spent": 4200, "left": 800}
    assert v["safe_to_spend"] == 3600 and v["safe_per_day"] == 400 and v["days_left"] == 9
    assert v["unplanned_spent"] == 700
    assert v["goals_total"] == 17000 and v["assigned_percent"] == 34 and v["unassigned"] == 33000


def test_unspent_is_tracked_month_by_month(session):
    salary(session, months=range(1, 12))
    goal(session, "Food-Order", percent=10)  # 5000 a month once there's a budget (from April)
    add(session, date(2026, 10, 5), 3000, "Food-Order")  # 2000 left
    add(session, date(2026, 11, 5), 6000, "Food-Order")  # 1000 over
    session.commit()
    v = envelopes.view(session, today=TODAY)
    by = {u["period_key"]: u for u in v["unspent"]}
    assert len(v["unspent"]) == 12 and v["unspent"][-1]["period_key"] == "2026-11"
    assert by["2026-10"] == {"period_key": "2026-10", "unspent": 2000, "over": 0}
    assert by["2026-11"] == {"period_key": "2026-11", "unspent": 0, "over": 1000}
    assert by["2026-01"]["unspent"] == 0  # no budget yet that month (no history before): the goal's own amount, 0
    assert v["unspent_total"] == sum(u["unspent"] for u in v["unspent"])


def test_amount_goals_become_percents_once(session):
    goal(session, "Shopping", amount=2000)
    session.commit()
    assert envelopes.adopt_percents(session, today=TODAY) == 0  # no budget yet: left as it is
    salary(session)
    session.commit()
    assert envelopes.adopt_percents(session, today=TODAY) == 1
    assert BudgetRepository(session).list()[0].goal_percent == 4
    goal(session, "Food-Order", amount=3000)  # 6% of 50000; a third of a percent can't be exact in 2 decimals
    goal(session, "Transport", amount=1000)
    session.commit()
    envelopes.adopt_percents(session, today=TODAY)
    assert calc.budget_goals(session, "2026-12")["Transport"] == 1000  # 2% exactly
    goal(session, "Gift", amount=3333)
    session.commit()
    envelopes.adopt_percents(session, today=TODAY)
    assert calc.budget_goals(session, "2026-12")["Gift"] == 3333  # 6.666%: comes back to the same amount
    assert envelopes.adopt_percents(session, today=TODAY) == 0


def test_saving_a_goal(session, monkeypatch):
    monkeypatch.setattr(budgets_api, "date", type("D", (), {"today": staticmethod(lambda: TODAY)}))
    CategoryRepository(session).add("Food-Order")
    session.commit()
    with pytest.raises(HTTPException) as caught:
        budgets_api.set_budget(BudgetIn(category="Food-Order", goal_percent=10), session)
    assert caught.value.status_code == 409  # no budget yet: an amount for now
    budgets_api.set_budget(BudgetIn(category="Food-Order", goal_amount=1500), session)
    salary(session)
    session.commit()
    for bad in (BudgetIn(category="Food-Order", goal_percent=0), BudgetIn(category="Food-Order", goal_percent=101),
                BudgetIn(category="Food-Order"), BudgetIn(category="Food-Order", goal_percent=5, goal_amount=9)):
        with pytest.raises(HTTPException):
            budgets_api.set_budget(bad, session)
    assert budgets_api.set_budget(BudgetIn(category="Food-Order", goal_percent=12.5), session)["goal_amount"] == 6250
    saved = budgets_api.set_budget(BudgetIn(category="Food-Order", goal_amount=2500), session)
    assert saved["goal_percent"] == 5  # kept as a percent while there's a budget


def test_a_fixed_goal_keeps_its_amount_whatever_the_income(session):
    salary(session)
    rent = budgets_api.set_budget(BudgetIn(category="RENT", goal_amount=26000, fixed=True), session=session)
    food = budgets_api.set_budget(BudgetIn(category="Food-Order", goal_amount=5000), session=session)
    assert rent["fixed"] and rent["goal_percent"] is None and rent["goal_amount"] == 26000
    assert not food["fixed"] and food["goal_percent"] == 10  # 5000 of 50000, follows income
    salary(session, months=(12,), amount=110000)
    salary(session, months=(1, 2, 3), amount=110000, year=2027)
    session.commit()
    assert calc.budget_goals(session, "2027-04") == {"RENT": 26000, "Food-Order": 11000}
    # Never turned into a percent later, and listed as fixed.
    assert envelopes.adopt_percents(session, today=TODAY) == 0
    listed = {g["category"]: g for g in budgets_api.list_budgets(session=session)["goals"]}
    assert listed["RENT"]["fixed"] and listed["RENT"]["goal_amount"] == 26000 and not listed["Food-Order"]["fixed"]
    # Back to a percent: no longer fixed.
    budgets_api.set_budget(BudgetIn(category="RENT", goal_percent=20), session=session)
    rent_row = next(b for b in BudgetRepository(session).list() if b.category.name == "RENT")
    assert not rent_row.fixed and rent_row.goal_percent == 20
    with pytest.raises(HTTPException) as refused:
        budgets_api.set_budget(BudgetIn(category="RENT", goal_percent=20, fixed=True), session=session)
    assert refused.value.status_code == 422


def test_a_fixed_goal_comes_back_from_an_export(session):
    from app.imports import export_import
    salary(session)
    budgets_api.set_budget(BudgetIn(category="RENT", goal_amount=26000, fixed=True), session=session)
    data = export_import.export_tenant_data(session, "x")
    assert [b for b in data["budgets"] if b["category"] == "RENT"][0]["fixed"] is True
    BudgetRepository(session).set_goal(CategoryRepository(session).add("RENT"), 1, None, 50)  # changed since
    session.commit()
    export_import.import_tenant_data(session, data)
    session.commit()
    rent = next(b for b in BudgetRepository(session).list() if b.category.name == "RENT")
    assert rent.fixed and rent.goal_amount == 26000 and rent.goal_percent is None
