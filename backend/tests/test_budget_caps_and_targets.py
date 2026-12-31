from datetime import date

from app.dashboard import goal_math
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

PERIOD = "2026-09"


def _spend(session, category_name, amount):
    TransactionRepository(session).create(
        date=date(2026, 9, 10), description="txn", amount=amount, transaction_type=TransactionType.expense,
        category=CategoryRepository(session).get_by_name(category_name), account=AccountRepository(session).default(),
    )


def _goal(session, category_name, amount):
    BudgetRepository(session).set_goal(CategoryRepository(session).get_by_name(category_name), amount, PERIOD)


def test_budgets_are_caps_for_spending_and_targets_for_set_aside(session):
    _goal(session, "Shopping", 5000.0)
    _goal(session, "SIP", 10000.0)
    _goal(session, "Savings", 20000.0)
    session.commit()
    kinds = {r["category"]: r["kind"] for r in goal_math.budget_vs_actual(session, PERIOD)}
    assert kinds["Shopping"] == "cap"
    assert kinds["SIP"] == "target" and kinds["Savings"] == "target"


def test_going_over_a_target_is_met_not_over_budget(session):
    _goal(session, "Shopping", 5000.0)
    _goal(session, "SIP", 10000.0)
    _goal(session, "Savings", 20000.0)
    _spend(session, "Shopping", 6000.0)   # over a cap -> critical
    _spend(session, "SIP", 14110.0)       # past a target -> met
    _spend(session, "Savings", 12000.0)   # short of a target mid-month -> no banner
    session.commit()

    alerts = {a["category"]: a for a in goal_math.budget_alerts(session, PERIOD)}
    assert alerts["Shopping"]["status"] == "critical" and alerts["Shopping"]["kind"] == "cap"
    assert alerts["SIP"]["status"] == "met" and alerts["SIP"]["kind"] == "target"
    assert "Savings" not in alerts


def test_a_capped_category_close_to_its_limit_still_warns(session):
    _goal(session, "Food-Order", 1000.0)
    _spend(session, "Food-Order", 950.0)
    session.commit()
    assert goal_math.budget_alerts(session, PERIOD)[0]["status"] == "warning"
