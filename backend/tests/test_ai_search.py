"""Ask AI on the Transactions page: what the rules read, without any model."""
from datetime import date

import pytest

from app.api import llm
from app.imports.demo_data import seed_demo_data
from app.llm import search
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import SearchParseIn

TODAY = date(2026, 12, 19)


@pytest.mark.parametrize("text, low, high", [
    ("over 2000", 2000, None), ("between ₹500 and ₹1,000", 500, 1000), ("5-10k", 5000, 10000), ("under 1.5 lakh", None, 150000),
    ("no more than rs 300", None, 300), ("500 or more", 500, None), ("around 500", 450, 550), (">=99.50", 99.5, None),
    ("over the last 3 months", None, None), ("over 3 months", None, None), ("from 2024 to 2025", None, None), ("450", None, None),
    ("zomato txns > 500", 500.01, None), ("< 1k", None, 999.99), ("more then 500", 500, None), ("lte 200", None, 200),
    ("greater than or equal to 500", 500, None), ("not more than 500", None, 500), ("= 450", 450, 450),
])
def test_amounts(text, low, high):
    assert search.read_amounts(text)[1:] == (low, high)


@pytest.mark.parametrize("text, first, last", [
    ("rent in June", "2026-06-01", "2026-06-30"), ("since march", "2026-03-01", "2026-12-19"), ("oct 2025", "2025-10-01", "2025-10-31"),
    ("last 3 months", "2026-09-20", "2026-12-19"), ("last 30 days", "2026-11-20", "2026-12-19"), ("last week", "2026-12-07", "2026-12-13"),
    ("2 months ago", "2026-10-01", "2026-10-31"), ("from nov to feb", "2025-11-01", "2026-02-28"), ("before 2025", None, "2024-12-31"),
    ("on 25 december", "2025-12-25", "2025-12-25"), ("last quarter", "2026-07-01", "2026-09-30"), ("yesterday", "2026-12-18", "2026-12-18"),
    ("maybe", None, None),
])
def test_times(text, first, last):
    assert [str(d) if d else None for d in search.read_time(text, TODAY)[1:]] == [first, last]


@pytest.fixture
def ask(session):
    seed_demo_data(session, today=TODAY)
    AccountRepository(session).get_or_create("Credit Card")
    asked = []

    def run(text, answer=None):
        found = search.parse(session, text, TODAY, lambda words: asked.append(words) or answer)
        return {k: v for k, v in vars(found).items() if v not in (None, "", [], {}, False)}
    run.asked, run.session = asked, session
    return run


def test_words_are_looked_up_in_the_profile(ask):
    assert ask("food orders") == {"category": ["Food-Order"]}
    assert ask("zomato or swiggy") == {"search": "zomato|swiggy"}
    assert ask("show me my cab rides") == {"search": "cab ride"}
    assert ask("groceries from blinkit") == {"search": "blinkit"}
    assert ask("shopping by credit card") == {"category": ["Shopping"], "account": ["Credit Card"]}
    assert ask("expenses excluding rent and sip") == {"type": "Expense", "category": ["RENT", "SIP"], "category_exclude": True}
    assert ask("income excluding salary") == {"type": "Income", "search": "-salary"}
    assert ask.asked == []


def test_only_unknown_words_go_to_the_model(ask):
    assert ask("eating out over 500", "Food-Order") == {"category": ["Food-Order"], "amount_min": 500, "used_model": True}
    assert ask("bookshop") == {"search": "bookshop", "used_model": True}
    assert ask.asked == ["eating", "bookshop"]


def test_slips_and_bare_numbers_need_no_model(ask):
    assert ask("zomto txns > 500") == {"search": "zomato", "amount_min": 500.01, "read_as": {"zomto": "zomato"}}
    assert ask("subscrption") == {"category": ["Subscriptions"], "read_as": {"subscrption": "subscriptions"}}
    assert ask("zomato or swiggy ₹1,200") == {"search": "zomato|swiggy 1200"}
    assert ask("top 5 zomato") == ask("2 zomato") == {"search": "zomato"}
    assert ask("450") == {"search": "450"}
    assert ask.asked == []
    ask("credt")
    ask("credit")  # a word of an account, which alone finds nothing: must not go round for ever


def test_search_leaves_out_and_finds_either(ask):
    repo = TransactionRepository(ask.session)

    def found(**f):
        return {t.description for t in repo.filter(**f)}
    everything = found()
    assert found(search="-zomato") == everything - {"Zomato order"}
    assert found(search='"cab ride"|auto') == {"Cab ride", "Auto"}
    assert found(search="|") == set() and found(search="-") < everything
    assert min(t.amount for t in repo.filter(amount_min=649)) == 649 and max(t.amount for t in repo.filter(amount_max=649)) == 649


def test_without_a_model_it_searches_for_the_words(ask, monkeypatch):
    monkeypatch.setattr(type(llm.llm_router), "available", False)
    out = llm.search_parse(SearchParseIn(text="bookshop"), ask.session)
    assert (out.search, out.category, out.used_model) == ("bookshop", [], True)
