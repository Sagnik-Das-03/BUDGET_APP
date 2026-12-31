"""The financial year (April to March) as a range, on every page that takes
one: its days, its trend, and what it's compared with. Quarters are picked
within a year as plain dates (a custom range)."""
from datetime import date

import pytest

from app.dashboard import calculations as calc, ranges
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository


@pytest.mark.parametrize("today, fy", [
    (date(2026, 1, 1), (date(2025, 4, 1), date(2026, 3, 31))),
    (date(2026, 3, 31), (date(2025, 4, 1), date(2026, 3, 31))),
    (date(2026, 4, 1), (date(2026, 4, 1), date(2027, 3, 31))),
    (date(2026, 12, 24), (date(2026, 4, 1), date(2027, 3, 31))),
])
def test_the_days_of_a_financial_year(today, fy):
    assert ranges.range_this_fy(today) == fy


def test_each_is_compared_with_as_many_days_of_the_one_before():
    assert ranges.same_days_before("this_fy", date(2028, 4, 1), date(2029, 2, 28)) == (date(2027, 4, 1), date(2028, 2, 28))
    assert ranges.previous_range("this_fy", date(2026, 4, 1)) == (date(2025, 4, 1), date(2026, 3, 31))


def test_the_pages_take_them_by_name(session):
    cats, acct, repo = CategoryRepository(session), AccountRepository(session).resolve(None), TransactionRepository(session)
    for day, amount in ((date(2026, 7, 10), 300), (date(2026, 10, 10), 500), (date(2026, 3, 10), 900)):
        repo.create(date=day, description="Lunch", amount=amount, transaction_type=TransactionType.expense,
                    category=cats.add("Food-Order"), account=acct)
    session.commit()
    today = date(2026, 12, 24)
    fy = ranges.range_this_fy(today)
    assert calc.totals(session, *fy)["expenses"] == 800  # March is last financial year
    assert calc.trend_for_range(session, "this_fy", *fy)["granularity"] == "monthly"
    assert calc.period_comparison(session, "this_fy", *fy, today=today) is not None
    assert ranges.resolve_range("this_fy") == ranges.range_this_fy()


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
