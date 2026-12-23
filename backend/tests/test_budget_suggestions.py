"""A monthly budget per category from its last 6 full months."""
from datetime import date

from app.dashboard.calculations import _tidy_up, budget_suggestions
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

TODAY = date(2026, 12, 23)  # the last 6 full months: June to November


def add(session, day, amount, category, kind=TransactionType.expense):
    TransactionRepository(session).create(
        date=day, description=category, amount=amount, transaction_type=kind,
        category=CategoryRepository(session).add(category), account=AccountRepository(session).resolve(None))


def test_tidy_figures():
    assert [_tidy_up(v) for v in (37, 612, 4120, 23100, 4000)] == [40, 650, 4200, 23500, 4000]


def test_the_median_month_rounded_up(session):
    for month, amount in zip(range(6, 12), (3800, 4100, 3900, 9000, 4000, 4150)):  # one big month
        add(session, date(2026, month, 10), amount, "Food-Order")
    add(session, date(2026, 12, 2), 50000, "Food-Order")  # this month isn't over: left out
    add(session, date(2026, 5, 2), 50000, "Food-Order")  # before the 6 months: left out
    BudgetRepository(session).set_goal(CategoryRepository(session).get_by_name("Food-Order"), 3000)
    session.commit()
    [s] = budget_suggestions(session, today=TODAY)
    assert s["category"] == "Food-Order" and s["typical"] == 4050 and s["suggested"] == 4100
    assert s["months_with_spending"] == 6 and s["current_goal"] == 3000


def test_a_month_without_counts_as_zero_and_rare_ones_are_left_out(session):
    for month in (6, 7, 9, 10):  # 4 of 6 months: 0, 0, 500, 700, 900, 900 -> 600
        add(session, date(2026, month, 5), {6: 500, 7: 700, 9: 900, 10: 900}[month], "Shopping")
    for month in (6, 8, 10):  # only 3 months: no suggestion
        add(session, date(2026, month, 5), 2000, "Travel")
    for month in range(6, 12):  # income and set-aside money are not budgets
        add(session, date(2026, month, 1), 50000, "Income", TransactionType.income)
        add(session, date(2026, month, 2), 5000, "SIP")
    session.commit()
    assert [(s["category"], s["typical"], s["suggested"]) for s in budget_suggestions(session, today=TODAY)] \
        == [("Shopping", 600, 600)]
