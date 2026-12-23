"""Spending far above what that merchant, or else that category, usually costs."""
from datetime import date

from app.dashboard import unusual
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

START, END = date(2026, 12, 1), date(2026, 12, 31)


def add(session, day, description, amount, category="Food-Order", kind=TransactionType.expense):
    t = TransactionRepository(session).create(
        date=day, description=description, amount=amount, transaction_type=kind,
        category=CategoryRepository(session).add(category), account=AccountRepository(session).resolve(None))
    session.commit()
    return t


def history(session):
    for i, amount in enumerate((400, 450, 500, 420)):  # Zomato usually costs about 435
        add(session, date(2026, 8 + i, 10), f"UPI/{1000 + i}/ZOMATO LTD", amount)


def test_a_merchant_far_above_its_usual_is_flagged(session):
    history(session)
    big = add(session, date(2026, 12, 12), "UPI/9999/ZOMATO LTD", 2400)
    add(session, date(2026, 12, 14), "UPI/9998/ZOMATO LTD", 600)  # a bit more: not news
    found = unusual.unusual(session, START, END)
    assert [f["transaction_id"] for f in found] == [big.transaction_id]
    assert found[0]["compared_with"] == "merchant" and found[0]["usual"] == 435 and found[0]["multiple"] == 5.5


def test_without_merchant_history_its_category_is_used_more_strictly(session):
    for i, amount in enumerate((1000, 1200, 900)):
        add(session, date(2026, 9 + i, 3), f"Shop {i}", amount, "Shopping")
    add(session, date(2026, 12, 3), "Croma", 2900, "Shopping")  # 2.9x: under the category's 3x
    laptop = add(session, date(2026, 12, 4), "Laptop store", 62000, "Shopping")
    found = unusual.unusual(session, START, END)
    assert [(f["transaction_id"], f["compared_with"]) for f in found] == [(laptop.transaction_id, "category")]


def test_small_gaps_income_and_set_aside_money_are_left_out(session):
    for i in range(3):
        add(session, date(2026, 9 + i, 3), "Rent", 20000, "RENT")  # a typical month of about 20,000
        add(session, date(2026, 9 + i, 1), "Tea stall", 20, "Snacks")
        add(session, date(2026, 9 + i, 2), "Salary", 50000, "Income", TransactionType.income)
        add(session, date(2026, 9 + i, 5), "SIP", 1000, "SIP")
    add(session, date(2026, 12, 1), "Tea stall", 200, "Snacks")  # 10x, but only 180 more: under 1% of a month
    add(session, date(2026, 12, 2), "Salary", 200000, "Income", TransactionType.income)
    add(session, date(2026, 12, 5), "SIP", 10000, "SIP")
    assert unusual.unusual(session, START, END) == []


def test_fine_hides_it(session):
    history(session)
    big = add(session, date(2026, 12, 12), "UPI/9999/ZOMATO LTD", 2400)
    unusual.dismiss(session, big.transaction_id)
    session.commit()
    assert unusual.unusual(session, START, END) == []
    assert unusual.dismissed(session) == [big.transaction_id]


def test_the_floor_follows_the_profiles_own_money(session):
    for i in range(4):  # a profile in dollars: about $1,000 a month
        add(session, date(2026, 8 + i, 1), "Rent", 990, "RENT")
        add(session, date(2026, 8 + i, 5), "Coffee shop", 5, "Snacks")
    big = add(session, date(2026, 12, 6), "Coffee shop", 250, "Snacks")  # 245 more: far below 300
    assert [f["transaction_id"] for f in unusual.unusual(session, START, END)] == [big.transaction_id]

