"""Money back from a shop lowers spending, it isn't income; and bills paid
every three or twelve months are found too."""
from datetime import date, timedelta

from app.dashboard import calculations as calc, recurring
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository


def _add(session, category, amount, kind=TransactionType.expense, d=None, description="txn"):
    TransactionRepository(session).create(
        date=d or date.today().replace(day=1), description=description, amount=amount, transaction_type=kind,
        category=CategoryRepository(session).get_or_create(category), account=AccountRepository(session).get_or_create("Primary"))


def test_a_refund_in_a_spending_category_lowers_spending_not_raises_income(session):
    _add(session, "Shopping", 3000.0)
    _add(session, "Shopping", 1000.0)
    _add(session, "Shopping", 500.0, TransactionType.income)
    session.commit()

    today = date.today()
    spent = sum(s.total for s in calc._sums(session, today.replace(day=1), today) if s.spending)
    income = sum(s.total for s in calc._sums(session, today.replace(day=1), today) if s.income)
    assert spent == 3500.0 and income == 0.0


def test_income_in_a_category_that_is_mostly_income_stays_income(session):
    salary = CategoryRepository(session).get_or_create("Salary")
    salary.counts_as_expense = True  # made by hand, without ticking "income"
    _add(session, "Salary", 50000.0, TransactionType.income)
    _add(session, "Salary", 50000.0, TransactionType.income)
    _add(session, "Salary", 200.0)
    session.commit()

    assert salary.id not in calc.refund_categories(session, {salary.id: salary})


def test_the_categories_api_marks_refund_categories(session):
    from app.api.categories import list_categories
    _add(session, "Shopping", 3000.0)
    _add(session, "Shopping", 800.0)
    _add(session, "Shopping", 500.0, TransactionType.income)
    session.commit()
    marked = {c.name: c.refunds for c in list_categories(session=session)}
    assert marked["Shopping"] is True and marked.get("Salary", False) is False


def _entry(i, d, amount, description="Car insurance"):
    return recurring.Entry(i, d, d.strftime("%Y-%m"), amount, "bill", "Insurance", description, recurring._base(description))


def test_a_yearly_bill_is_found_with_its_next_date():
    today = date(2026, 12, 26)
    entries = [_entry(1, date(2024, 3, 10), 12000.0), _entry(2, date(2025, 3, 12), 12500.0), _entry(3, date(2026, 3, 9), 12600.0)]
    [found] = recurring.find_occasional(entries, today)
    assert found.every == 12 and found.next_date == date(2027, 3, 9) and found.status == "upcoming"


def test_a_quarterly_bill_that_is_due_this_month():
    today = date(2026, 12, 26)
    entries = [_entry(i, d, 3000.0, "Water bill") for i, d in
               enumerate([date(2026, 3, 28), date(2026, 6, 27), date(2026, 9, 28)])]
    [found] = recurring.find_occasional(entries, today)
    assert found.every == 3 and found.status == "due"


def test_monthly_payments_are_not_called_quarterly():
    today = date(2026, 12, 26)
    entries = [_entry(i, date(2026, m, 5), 500.0, "Netflix") for i, m in enumerate(range(1, 13))]
    assert recurring.find_occasional(entries, today) == []


def test_a_yearly_bill_that_stopped_is_dropped():
    today = date(2026, 12, 26)
    entries = [_entry(1, date(2023, 1, 10), 12000.0), _entry(2, date(2024, 1, 10), 12000.0)]
    assert recurring.find_occasional(entries, today - timedelta(days=0)) == []
