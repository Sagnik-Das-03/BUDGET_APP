"""This Quarter and the financial year (April to March) as ranges, on every
page that takes one: their days, their trend, and what they're compared with."""
from datetime import date

import pytest

from app.dashboard import calculations as calc
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository


@pytest.mark.parametrize("today, quarter, fy", [
    (date(2026, 1, 1), (date(2026, 1, 1), date(2026, 3, 31)), (date(2025, 4, 1), date(2026, 3, 31))),
    (date(2026, 3, 31), (date(2026, 1, 1), date(2026, 3, 31)), (date(2025, 4, 1), date(2026, 3, 31))),
    (date(2026, 4, 1), (date(2026, 4, 1), date(2026, 6, 30)), (date(2026, 4, 1), date(2027, 3, 31))),
    (date(2026, 12, 24), (date(2026, 10, 1), date(2026, 12, 31)), (date(2026, 4, 1), date(2027, 3, 31))),
])
def test_the_days_of_a_quarter_and_a_financial_year(today, quarter, fy):
    assert calc.range_this_quarter(today) == quarter
    assert calc.range_this_fy(today) == fy


def test_each_is_compared_with_as_many_days_of_the_one_before():
    assert calc.same_days_before("this_quarter", date(2026, 10, 1), date(2026, 12, 24)) == (date(2026, 7, 1), date(2026, 9, 23))
    # A longer quarter's last day can't run past the shorter one before it.
    assert calc.same_days_before("this_quarter", date(2026, 4, 1), date(2026, 6, 30)) == (date(2026, 1, 1), date(2026, 3, 31))
    assert calc.same_days_before("this_fy", date(2028, 4, 1), date(2029, 2, 28)) == (date(2027, 4, 1), date(2028, 2, 28))
    assert calc._previous_range_bounds("this_quarter", date(2026, 1, 1)) == (date(2025, 10, 1), date(2025, 12, 31))
    assert calc._previous_range_bounds("this_fy", date(2026, 4, 1)) == (date(2025, 4, 1), date(2026, 3, 31))


def test_the_pages_take_them_by_name(session):
    cats, acct, repo = CategoryRepository(session), AccountRepository(session).resolve(None), TransactionRepository(session)
    for day, amount in ((date(2026, 7, 10), 300), (date(2026, 10, 10), 500), (date(2026, 3, 10), 900)):
        repo.create(date=day, description="Lunch", amount=amount, transaction_type=TransactionType.expense,
                    category=cats.add("Food-Order"), account=acct)
    session.commit()
    today = date(2026, 12, 24)
    q, fy = calc.range_this_quarter(today), calc.range_this_fy(today)
    assert calc.totals(session, *q)["expenses"] == 500
    assert calc.totals(session, *fy)["expenses"] == 800  # March is last financial year
    assert calc.trend_for_range(session, "this_quarter", *q)["granularity"] == "weekly"
    assert calc.trend_for_range(session, "this_fy", *fy)["granularity"] == "monthly"
    compared = calc.period_comparison(session, "this_quarter", *q, today=today)
    assert compared is not None
    assert calc.resolve_range("this_quarter") == calc.range_this_quarter()
    assert calc.resolve_range("this_fy") == calc.range_this_fy()


def test_a_picked_quarter_is_shown_week_by_week(session):
    cats, acct, repo = CategoryRepository(session), AccountRepository(session).resolve(None), TransactionRepository(session)
    for day in (date(2026, 7, 1), date(2026, 8, 12), date(2026, 9, 30), date(2026, 10, 1)):
        repo.create(date=day, description="Lunch", amount=100, transaction_type=TransactionType.expense,
                    category=cats.add("Food-Order"), account=acct)
    session.commit()
    trend = calc.trend_for_range(session, "custom", date(2026, 7, 1), date(2026, 9, 30))
    assert trend["granularity"] == "weekly"
    assert sum(r["expenses"] for r in trend["rows"]) == 300  # 1 October is the next quarter
    # A longer custom span keeps its year-by-year view.
    assert calc.trend_for_range(session, "custom", date(2026, 7, 1), date(2026, 10, 1))["granularity"] == "yearly"
