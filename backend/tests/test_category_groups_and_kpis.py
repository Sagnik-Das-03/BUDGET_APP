from datetime import date, timedelta

import pytest
from fastapi import HTTPException

from app.dashboard import kpi_formula, ranges
from app.api import kpis as kpis_api
from app.dashboard import calculations as calc
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.category_groups import CategoryGroupRepository, key_for
from app.repositories.kpis import KpiRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import KpiIn

SEPT = (date(2026, 9, 1), date(2026, 9, 30))


def _txn(tx_repo, category, account, *, amount, kind=TransactionType.expense):
    return tx_repo.create(
        date=date(2026, 9, 10), description="txn", amount=amount,
        transaction_type=kind, category=category, account=account,
    )


def test_defaults_put_every_category_in_a_group(session):
    cat_repo, groups = CategoryRepository(session), CategoryGroupRepository(session)
    assert {g.key for g in groups.list()} >= {"expense", "savings", "investment", "emi", "insurance"}
    assert cat_repo.get_by_name("SIP").group.key == "investment"
    assert cat_repo.get_by_name("Savings").group.key == "savings"
    assert cat_repo.get_by_name("Shopping").group.key == "expense"
    assert all(c.group_id is not None for c in cat_repo.list(include_inactive=True) if not c.is_transfer)


def test_moving_a_category_between_groups_carries_its_spending_flag(session):
    cat_repo = CategoryRepository(session)
    fd = cat_repo.add("FD")
    assert fd.counts_as_expense is True  # new categories start as Expenses

    cat_repo.set_group(fd.id, "investment")
    assert fd.counts_as_expense is False

    cat_repo.set_group(fd.id, "emi")  # EMI counts as spending by default
    assert fd.counts_as_expense is True


def test_changing_a_custom_groups_spending_flag_updates_its_categories(session):
    cat_repo, groups = CategoryRepository(session), CategoryGroupRepository(session)
    gold = groups.create("Gold", counts_as_expense=True)
    coins = cat_repo.add("Gold Coins")
    cat_repo.set_group(coins.id, gold.key)
    assert coins.counts_as_expense is True

    groups.update(gold, counts_as_expense=False)
    assert coins.counts_as_expense is False


def test_group_keys_are_formula_safe_and_unique():
    assert key_for("Loan EMI", set()) == "loan_emi"
    assert key_for("2nd Home", set()) == "g_2nd_home"
    assert key_for("Income", set()) == "income_group"
    assert key_for("Gold", {"gold"}) == "gold_2"


def test_totals_report_every_group_and_feed_kpi_formulas(session):
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    account = acct_repo.get_or_create("Primary")
    fd, lic, home = cat_repo.add("FD"), cat_repo.add("LIC"), cat_repo.add("Home Loan")
    cat_repo.set_group(fd.id, "investment")
    cat_repo.set_group(lic.id, "insurance")
    cat_repo.set_group(home.id, "emi")

    _txn(tx_repo, cat_repo.get_by_name("Income"), account, amount=100000.0, kind=TransactionType.income)
    _txn(tx_repo, cat_repo.get_by_name("SIP"), account, amount=10000.0)
    _txn(tx_repo, fd, account, amount=20000.0)
    _txn(tx_repo, cat_repo.get_by_name("Savings"), account, amount=15000.0)
    _txn(tx_repo, lic, account, amount=3000.0)
    _txn(tx_repo, home, account, amount=12000.0)
    _txn(tx_repo, cat_repo.get_by_name("Shopping"), account, amount=8000.0)
    session.commit()

    t = calc.totals(session, *SEPT)
    by_key = {g["key"]: g["total"] for g in t["groups"]}
    assert by_key["investment"] == 30000.0 == t["sip"]
    investments = next(g for g in t["groups"] if g["key"] == "investment")
    assert [(c["name"], c["total"]) for c in investments["categories"]] == [("FD", 20000.0), ("SIP", 10000.0)]
    emi = next(g for g in t["groups"] if g["key"] == "emi")
    assert [c["name"] for c in emi["categories"]] == ["Home Loan"]
    assert by_key["savings"] == 15000.0 == t["cash_savings"]
    assert by_key["insurance"] == 3000.0 and by_key["emi"] == 12000.0
    assert t["expenses"] == 8000.0 + 3000.0 + 12000.0  # Shopping + Insurance + EMI all count as spending

    names = calc.kpi_variables(t)
    assert kpi_formula.evaluate("income - savings - investment", names) == (55000.0, None)
    remaining = next(k for k in KpiRepository(session).list() if k.name == "Remaining")
    assert kpi_formula.evaluate(remaining.formula, names) == (55000.0, None)


@pytest.mark.parametrize("formula,reason", [
    ("__import__('os')", "Only numbers"),
    ("income.real", "Only numbers"),
    ("income ** 2", "Only numbers"),
    ("salary - expenses", 'Unknown name "salary"'),
    ("income -", "Can't read"),
])
def test_formulas_reject_anything_but_arithmetic_on_known_names(formula, reason):
    with pytest.raises(kpi_formula.FormulaError, match=reason):
        kpi_formula.validate(formula, {"income", "expenses"})


def test_division_by_zero_is_an_error_value_not_a_crash():
    kpi_formula.validate("income / expenses", {"income", "expenses"})  # allowed to save
    assert kpi_formula.evaluate("income / expenses", {"income": 5.0, "expenses": 0.0}) == (None, "Division by zero")


@pytest.mark.parametrize("formula,share", [
    ("income", False), ("income - 5000", False), ("savings * 12", False), ("expenses / 30", False),
    ("savings / income", True), ("(emi + insurance) / income", True), ("1 - expenses / income", True),
    ("savings / income * 100", True), ("income / income * savings", False), ("-savings / income", True), ("12", False),
])
def test_which_formulas_are_a_share_already(formula, share):
    assert kpi_formula.is_share(formula) is share


TOTALS = {"income": 90000.0, "expenses": 45000.0, "net": 45000.0,
          "groups": [{"key": "emi", "total": 15000.0}, {"key": "insurance", "total": 3000.0}]}


@pytest.mark.parametrize("formula,format,value", [
    ("emi + insurance", "money", 18000), ("emi + insurance", "pct_of_income", 0.2),
    ("(emi + insurance) / income", "pct_of_income", 0.2),  # once showed 0%: divided by income twice
    ("(emi + insurance) / income", "percent", 0.2), ("insurance / expenses", "percent", 0.0667),
])
def test_what_a_kpi_shows(formula, format, value):
    assert kpis_api._work_out(formula, format, TOTALS) == {"value": value, "error": None}


def test_a_kpi_that_cannot_be_worked_out_says_why():
    nothing = {**TOTALS, "income": 0.0}
    assert kpis_api._work_out("emi", "pct_of_income", nothing)["error"] == "No income this period"
    assert kpis_api._work_out("emi / income", "percent", nothing)["error"] == "Division by zero"
    assert kpi_formula.evaluate(" * ".join(["9" * 60] * 4 + ["income"]), {"income": 1e100})[1] == "The result is too large"


def test_a_percent_has_to_be_a_share(session):
    with pytest.raises(HTTPException) as refused:
        kpis_api.create_kpi(KpiIn(name="Odd", formula="savings", format="percent"), session)
    assert refused.value.status_code == 400
    assert kpis_api.create_kpi(KpiIn(name="Rate", formula="savings / income", format="percent"), session).format == "percent"


def test_the_preview_has_this_month_and_the_last(session):
    cat_repo, tx_repo = CategoryRepository(session), TransactionRepository(session)
    account = AccountRepository(session).get_or_create("Primary")
    start = ranges.range_this_month()[0]
    for day, amount in ((start, 100.0), (start - timedelta(days=1), 40.0)):
        tx_repo.create(date=day, description="x", amount=amount, transaction_type=TransactionType.income,
                       category=cat_repo.get_by_name("Income"), account=account)
    session.commit()
    shown = kpis_api.preview("income", "money", session)
    assert (shown["is_share"], shown["this_month"]["value"], shown["last_month"]["value"]) == (False, 100, 40)
    with pytest.raises(HTTPException):
        kpis_api.preview("income +", "money", session)
