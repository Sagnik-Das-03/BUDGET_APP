"""Quick add reads a sentence without any model."""
from datetime import date

import pytest

from app.api import llm
from app.imports.demo_data import seed_demo_data
from app.llm import quick_add
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import CategorizeIn, QuickAddIn

TODAY = date(2026, 12, 19)


@pytest.fixture
def profile(session):
    seed_demo_data(session, today=TODAY)
    return session


@pytest.mark.parametrize("text, day, description, amount, kind, category", [
    ("Zomato 250 today", "2026-12-19", "Zomato", 250, "Expense", "Food-Order"),
    ("swiggy lunch 350 yesterday", "2026-12-18", "swiggy lunch", 350, "Expense", "Food-Order"),
    ("got salary 87000 yesterday", "2026-12-18", "salary", 87000, "Income", "Income"),
    ("got groceries 500", "2026-12-19", "groceries", 500, "Expense", "Quick-Commerce"),
    ("zomato refund 200", "2026-12-19", "zomato refund", 200, "Income", "Food-Order"),
    ("birthday gift for mom 1.5k", "2026-12-19", "birthday gift for mom", 1500, "Expense", "Gift"),
    ("cab 300 on the 31st", "2026-10-31", "cab", 300, "Expense", "Transport"),
    ("auto 60 18/12", "2026-12-18", "auto", 60, "Expense", "Transport"),
    ("jan rent 12000", "2026-12-19", "jan rent", 12000, "Expense", "RENT"),
    ("chai 20", "2026-12-19", "chai", 20, "Expense", None),
    ("iphone 15 for 80000", "2026-12-19", "iphone 15", 80000, "Expense", None),
    ("milk 2 l 120", "2026-12-19", "milk 2 l", 120, "Expense", None),
    ("cars 900", "2026-12-19", "cars", 900, "Expense", None),  # not "Metro card"
    ("spent 1.2k on petrol 2 days ago", "2026-12-17", "petrol", 1200, "Expense", None),
])
def test_reads(profile, text, day, description, amount, kind, category):
    d = quick_add.read(profile, text, TODAY)
    assert (str(d.date), d.description, d.amount, d.transaction_type, d.category) == (
        day, f"{description} ({d.date:%d/%m/%y})", amount, kind, category)


def test_no_amount_and_odd_days(profile):
    assert quick_add.read(profile, "zomato", TODAY).amount is None
    assert quick_add.read(profile, "zomato 250 tomorrow", TODAY).date == date(2026, 12, 20)
    assert quick_add.read(profile, "zomato 250 on 45th", TODAY).date == TODAY


def test_the_last_one_with_the_same_name_wins(profile):
    repo, categories = TransactionRepository(profile), CategoryRepository(profile)
    for day, category in ((1, "Shopping"), (2, "Gift")):
        repo.create(date=date(2026, 12, day), description=f"Corner shop (0{day}/12/26)", amount=10, transaction_type=TransactionType.expense,
                    category=categories.get_by_name(category), account=AccountRepository(profile).default())
    assert quick_add.from_history(profile, "corner shop") == ("Gift", "Expense")


def test_only_new_words_ask_the_model_and_only_once(profile, monkeypatch):
    asked = []
    monkeypatch.setattr(llm, "category_for", lambda s, words: asked.append(words) or "Transport")
    assert llm.quick_add(QuickAddIn(text="zomato 250"), profile).category == "Food-Order" and not asked
    draft = llm.quick_add(QuickAddIn(text="petrol 900"), profile)
    assert draft.category == "" and not asked
    assert llm.quick_add_category(CategorizeIn(description=draft.description), profile).category == "Transport"
    assert asked == ["petrol"]
    assert llm.quick_add(QuickAddIn(text="petrol 700"), profile).category == "Transport"
