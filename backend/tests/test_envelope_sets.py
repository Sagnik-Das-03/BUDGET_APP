"""Envelope sets (app/dashboard/envelope_sets.py): every goal at once, from
this profile's own spending, another profile of the account, or a saved set."""
from datetime import date

import pytest
from fastapi import HTTPException

from app.api import budgets as budgets_api
from app.core import db
from app.dashboard import envelope_sets as sets
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.security.user_registry import UserRegistry
from tests.test_envelopes import TODAY, add, goal, salary


def monthly(session, category, amounts, kind=TransactionType.expense):
    """One amount per month, June to November (0: none that month)."""
    for month, amount in zip(range(6, 12), amounts):
        if amount:
            add(session, date(2026, month, 10), amount, category, kind)


def goals(session) -> dict:
    return {b.category.name: (b.goal_percent, b.goal_amount) for b in BudgetRepository(session).list() if b.period_key is None}


def test_from_spending_is_each_categorys_usual_month_as_a_share_of_income(session):
    salary(session)  # 50000 a month
    monthly(session, "Rent", [15000] * 6)
    monthly(session, "Food-Order", [4000, 5000, 6000, 0, 5000, 7000])  # median of 0,4,5,5,6,7 thousand: 5000
    monthly(session, "Savings", [10000] * 6)  # set aside: a target, counted too
    monthly(session, "Gift", [3000, 0, 0, 0, 0, 2000])  # two months: a one-off, left out
    session.commit()
    assert sets.from_spending(session, TODAY) == {"Rent": 30.0, "Savings": 20.0, "Food-Order": 10.0}


def test_no_set_from_spending_without_a_budget(session):
    monthly(session, "Rent", [15000] * 6)
    session.commit()
    with pytest.raises(sets.SetError, match="no monthly budget"):
        sets.from_spending(session, TODAY)


def test_applying_replaces_the_monthly_goals_and_leaves_one_month_goals(session):
    salary(session)
    goal(session, "Rent", percent=25, amount=12500)
    goal(session, "Shopping", percent=8, amount=4000)
    goal(session, "Shopping", percent=50, amount=25000, period_key="2026-12")  # this month only
    session.commit()
    preview = sets.preview(session, {"Rent": 30, "Food-Order": 10, "Pets": 2}, TODAY)
    assert [(r["category"], r["now"], r["after"], r["amount"]) for r in preview["rows"]] == [
        ("Rent", 25.0, 30.0, 15000.0), ("Food-Order", None, 10.0, 5000.0), ("Shopping", 8.0, None, None)]
    assert preview["missing"] == ["Pets"] and preview["total_percent"] == 40.0
    assert sets.apply(session, {"Rent": 30, "Food-Order": 10, "Pets": 2}, TODAY) == {"set": 2, "cleared": 1, "missing": ["Pets"]}
    assert goals(session) == {"Rent": (30.0, 15000.0), "Food-Order": (10.0, 5000.0)}
    assert BudgetRepository(session).rows_for_period("2026-12")["Shopping"].goal_percent == 50  # untouched


def test_a_hidden_category_is_left_out_as_the_preview_says(session):
    salary(session)
    CategoryRepository(session).add("Rent")
    CategoryRepository(session).add("Pets").is_active = False
    session.commit()
    assert sets.preview(session, {"Rent": 30, "Pets": 2}, TODAY)["missing"] == ["Pets"]
    assert sets.apply(session, {"Rent": 30, "Pets": 2}, TODAY)["missing"] == ["Pets"]
    assert "Pets" not in goals(session)


def test_nothing_is_applied_without_a_budget(session):
    goal(session, "Rent", amount=12000)
    session.commit()
    with pytest.raises(sets.SetError):
        sets.apply(session, {"Rent": 30}, TODAY)
    assert goals(session) == {"Rent": (None, 12000.0)}


@pytest.mark.parametrize("bad", [{}, {"Rent": 0}, {"Rent": 101}, {"Rent": "x"}, {"": 5}, {"x" * 65: 5}, ["Rent"]])
def test_a_set_is_checked(bad):
    with pytest.raises(sets.SetError):
        sets.clean(bad)


def test_sets_are_saved_by_name_replaced_and_deleted(session, monkeypatch):
    sets.save(session, "Tight month", {"Rent": 30, "Food-Order": 5})
    sets.save(session, "tight MONTH", {"Rent": 31})  # same name: replaced
    sets.save(session, "Normal", {"Rent": 30, "Food-Order": 10})
    assert [(s["name"], s["goals"]) for s in sets.saved(session)] == [("Normal", {"Rent": 30.0, "Food-Order": 10.0}),
                                                                      ("tight MONTH", {"Rent": 31.0})]
    for bad in (" ", "Rent/Food"):  # a / couldn't be deleted by its address
        with pytest.raises(sets.SetError, match="name"):
            sets.save(session, bad, {"Rent": 30})
    monkeypatch.setattr(sets, "MAX_SAVED", 2)
    with pytest.raises(sets.SetError, match="delete one"):
        sets.save(session, "Third", {"Rent": 30})
    assert [s["name"] for s in sets.delete(session, "normal")] == ["tight MONTH"]


def test_another_profile_only_of_the_same_account(tmp_path, monkeypatch, session):
    reg = UserRegistry(tmp_path / "registry.yaml")
    for account in ("Asha", "Ravi"):
        reg.add_account(account, "pw")
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    for name, account in (("Asha-HDFC", "Asha"), ("Asha-SBI", "Asha"), ("Ravi", "Ravi")):
        db.create_empty_db(f"{name}.db")
        with db.session_for(f"{name}.db") as s:
            CategoryRepository(s).ensure_defaults()
            AccountRepository(s).ensure_default()
            salary(s)
            goal(s, "Rent", percent={"Asha-SBI": 35, "Ravi": 40}.get(name, 20), amount=1)
            s.commit()
        reg.add_user(name, f"{name}.db")
        reg.set_tenant_account(name, account)
    reg.set_active("Asha-HDFC")
    from app.money import transfers
    monkeypatch.setattr(transfers, "registry", reg)
    monkeypatch.setattr(budgets_api, "registry", reg)
    assert budgets_api.envelope_set_sources(session)["profiles"] == ["Asha-SBI"]
    got = budgets_api.envelope_set_from(budgets_api.SetSourceIn(source="profile", name="Asha-SBI"), session)
    assert got["goals"] == {"Rent": 35.0}
    with pytest.raises(HTTPException) as refused:
        budgets_api.envelope_set_from(budgets_api.SetSourceIn(source="profile", name="Ravi"), session)
    assert refused.value.status_code == 404
