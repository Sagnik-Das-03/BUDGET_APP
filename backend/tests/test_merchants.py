"""Spending per merchant: one merchant whatever the reference number."""
from datetime import date

from app.dashboard.merchants import merchants
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

D1, D2 = date(2026, 12, 1), date(2026, 12, 31)


def add(session, day, description, amount, category="Food-Order", kind=TransactionType.expense):
    TransactionRepository(session).create(
        date=day, description=description, amount=amount, transaction_type=kind,
        category=CategoryRepository(session).add(category), account=AccountRepository(session).resolve(None))


def seed(session):
    for i, amount in enumerate((300, 450, 250)):
        add(session, date(2026, 12, 2 + i), f"UPI/{4000 + i}/ZOMATO LTD/zomato@hdfc", amount)
    add(session, date(2026, 12, 9), "Croma", 5000, "Shopping")
    add(session, date(2026, 12, 10), "Salary", 50000, "Income", TransactionType.income)
    add(session, date(2026, 12, 11), "SIP", 3000, "SIP")
    add(session, date(2026, 11, 30), "Croma", 9000, "Shopping")  # before the range
    session.commit()


def test_by_money_and_by_visits(session):
    seed(session)
    out = merchants(session, D1, D2)
    assert out["spent"] == 6000 and out["merchants"] == 2
    croma, zomato = out["items"]
    assert (croma["merchant"], croma["total"], croma["visits"], croma["share"]) == ("Croma", 5000, 1, 0.8333)
    assert (zomato["total"], zomato["visits"], zomato["average"], zomato["category"], zomato["last"]) \
        == (1000, 3, 333.33, "Food-Order", "2026-12-04")
    assert [i["visits"] for i in merchants(session, D1, D2, by="visits")["items"]] == [3, 1]


def test_a_long_description_is_shown_by_its_words(session):
    seed(session)
    zomato = next(i for i in merchants(session, D1, D2)["items"] if i["visits"] == 3)
    assert zomato["merchant"] == "Zomato Ltd Hdfc"  # no reference, channel or repeats


def test_upi_and_card_payments_to_one_place_are_one_merchant(session):
    add(session, date(2026, 12, 2), "UPI/4471/ZOMATO", 300)
    add(session, date(2026, 12, 3), "ZOMATO", 200)  # by card: no channel words
    session.commit()
    [zomato] = merchants(session, D1, D2)["items"]
    assert (zomato["merchant"], zomato["visits"], zomato["total"]) == ("Zomato", 2, 500)

