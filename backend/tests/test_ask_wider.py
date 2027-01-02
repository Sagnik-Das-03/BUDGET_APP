"""Ask answers more kinds of question: exact days and amounts read from the
words by plain code (a small model read "last 3 months" as one), month by
month, shop by shop, and the biggest few. The model is made up."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from app.llm import ask as asking
from app.llm.router import LLMRouter
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

NOTHING = dict(categories=[], exclude_categories=[], transaction_type="ANY", range_type="this_month", range_n=1,
               aggregation="sum", keyword="")


def read(question, earlier=(), session=None, **model_says):
    """The model reads it as "this month, total" unless told otherwise."""
    parsed = {**NOTHING, **model_says}
    q = asking.Query(categories=parsed["categories"], exclude_categories=parsed["exclude_categories"],
                     transaction_type=None, range_type=parsed["range_type"], range_n=parsed["range_n"],
                     aggregation=parsed["aggregation"], keyword=parsed["keyword"], range_defaulted=False,
                     aggregation_defaulted=False)
    return asking._read_words(session or _empty(), question, [SimpleNamespace(question=e) for e in earlier], q)


def _empty():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    from app.core.db import Base
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_the_days_come_from_the_words_not_the_model():
    today = date.today()
    q = read("How much did I spend in the last 3 months?")  # the model said this month
    assert q.date_to == today and q.date_from.day == (today + timedelta(days=1)).day
    assert 88 <= (q.date_to - q.date_from).days <= 92
    q = read("food in November 2026")
    assert (q.date_from, q.date_to) == (date(2026, 11, 1), date(2026, 11, 30))
    assert asking._period(q)[2] == "in November 2026"
    assert asking._period(read("since November 2026"))[2].startswith("from 1 Nov 2026 to ")
    assert asking._period(read("before March 2026"))[2] == "until 28 Feb 2026"
    assert read("everything ever").range_type == "all_time"
    q = read("how much on food")  # no days said: the model's reading stands
    assert (q.date_from, q.date_to, q.range_type) == (None, None, "this_month")


def test_a_follow_up_keeps_the_days_and_amounts_said_before():
    q = read("by category", earlier=["spending over 500 in December 2026"])
    assert (q.date_from, q.date_to, q.amount_min) == (date(2026, 12, 1), date(2026, 12, 31), 500)
    q = read("and in November 2026?", earlier=["spending over 500 in December 2026"])
    assert (q.date_from, q.amount_min) == (date(2026, 11, 1), 500)


@pytest.mark.parametrize("question, aggregation, top_n", [
    ("spending per month this year", "by_month", None),
    ("which month did I spend the most", "by_month", None),
    ("my highest spending month", "by_month", None),
    ("which shops did I spend most at", "by_shop", None),
    ("where did I spend the most last month", "by_shop", None),
    ("top 5 shops", "by_shop", 5),
    ("my 3 biggest purchases", "biggest", 3),
    ("most expensive thing I bought", "biggest", None),
    ("top 10 transactions in 2026", "biggest", 10),
    ("biggest expense category", "breakdown", None),  # the model's "breakdown" stands
    ("how much on food", "sum", None),
])
def test_how_to_group_comes_from_the_words(question, aggregation, top_n):
    q = read(question, aggregation="breakdown" if "category" in question else "sum")
    assert (q.aggregation, q.top_n) == (aggregation, top_n)
    assert q.amount_min is None and q.amount_max is None  # "top 5" is no amount


def test_amounts_narrow_the_rows_and_show_as_a_chip():
    q = read("food over 500 last month")
    assert (q.amount_min, q.amount_max) == (500, None)
    assert "over Rs 500" in asking._chips(q, "Rs ")
    assert read("under 1k").amount_max == 1000


@pytest.fixture
def spends(session):
    food = CategoryRepository(session).add("Food")
    rent = CategoryRepository(session).add("Rent")
    account = AccountRepository(session).ensure_default()
    for day, words, amount, category in [
        (date(2026, 11, 3), "UPI/4471/ZOMATO LTD", 300, food), (date(2026, 11, 20), "UPI/9921/ZOMATO LTD", 450, food),
        (date(2026, 12, 5), "UPI/1111/SWIGGY", 250, food), (date(2026, 12, 1), "Rent December", 9000, rent),
        (date(2026, 12, 9), "UPI/5555/ZOMATO LTD", 700, food),
    ]:
        TransactionRepository(session).create(date=day, description=words, amount=amount, category=category,
                                              transaction_type=TransactionType.expense, account=account)
    session.commit()
    return session


def autumn(**changes):
    q = read("x")
    q.date_from, q.date_to = date(2026, 11, 1), date(2026, 12, 31)
    for k, v in changes.items():
        setattr(q, k, v)
    return q


def test_shop_by_shop_is_one_shop_whatever_the_reference(spends):
    q = autumn(aggregation="by_shop", categories=["Food"])
    result = asking.compute(spends, q)
    assert [(g["name"], g["total"], g["count"]) for g in result.breakdown] == [("Zomato Ltd", 1450, 3), ("UPI/1111/SWIGGY", 250, 1)]
    assert asking._lead(q, result) == "Zomato Ltd, the top shop"
    assert asking._plain_sentence(q, result, "Rs ") == "Your top shop on Food from November 2026 to December 2026 was Zomato Ltd at Rs 1,450."
    assert asking._chart(q, result) == {"by": "shop", "points": [{"key": "Zomato Ltd", "value": 1450}, {"key": "UPI/1111/SWIGGY", "value": 250}]}


def test_month_by_month_in_order_with_the_highest_as_the_headline(spends):
    q = autumn(aggregation="by_month")
    result = asking.compute(spends, q)
    assert [(g["name"], g["total"]) for g in result.breakdown] == [("November 2026", 750), ("December 2026", 9950)]
    assert asking._lead(q, result) == "December 2026, the highest month"
    assert asking._keeps_the_figure("December 2026 was the most, at Rs 9,950.", q, result)
    assert asking._chart(q, result)["by"] == "month"


def test_the_biggest_few_are_the_rows(spends):
    q = autumn(aggregation="biggest", top_n=2)
    result = asking.compute(spends, q)
    assert [r.amount for r in result.rows] == [9000, 700] and result.value == 9000
    assert asking._chart(q, result) is None
    assert asking._plain_sentence(q, result, "Rs ").startswith("Your biggest transaction overall from November 2026")


def test_an_amount_range_keeps_only_those_rows(spends):
    q = autumn(amount_min=400, amount_max=1000)
    result = asking.compute(spends, q)
    assert sorted(r.amount for r in result.rows) == [450, 700]
    assert asking._plain_sentence(q, result, "Rs ") == \
        "You spent Rs 1,150 overall of Rs 400 to Rs 1,000 from November 2026 to December 2026."
    assert asking._search(q, result)["amount_min"] == 400


def test_the_whole_answer_reads_the_days_itself(spends, monkeypatch):
    """End to end: the model says "this month"; the words say November."""
    monkeypatch.setattr(LLMRouter, "ready", lambda self, task: True)
    monkeypatch.setattr(asking.llm_router, "complete_json", lambda task, prompt, **_: dict(NOTHING))
    monkeypatch.setattr(asking.llm_router, "complete", lambda task, prompt, **_: "")
    done = list(asking.steps(spends, "which shop did I spend most at in November 2026?", None, stream=False))[-1]
    assert done["lead"] == "Zomato Ltd, the top shop" and done["amount"] == 750
    assert "in November 2026" in done["chips"] and "by shop" in done["chips"]


def test_categories_and_words_from_nowhere_are_left_out(spends):
    """The small model's real reading of this question: Income and Savings, for "any"."""
    CategoryRepository(spends).add("Savings")
    income = CategoryRepository(spends).add("Salary")
    income.is_income = True
    spends.commit()
    q = read("How much did I spend in the last 3 months?", session=spends, categories=["Salary", "Savings"], keyword="any")
    assert (q.categories, q.keyword, q.transaction_type) == ([], "", "Expense")
    assert asking._chips(q)[:2] == ["Spending", "All categories"]


def test_the_words_name_the_category_and_the_shop(spends):
    q = read("food last month", session=spends, categories=["Rent"])
    assert q.categories == ["Food"]
    q = read("everything except rent", session=spends, categories=["Rent"])
    assert q.categories == [] and [c.lower() for c in q.exclude_categories] == ["rent"]
    q = read("how much at zomato", session=spends, keyword="zomato", categories=["Food"])
    assert (q.keyword, q.categories) == ("zomato", ["Food"])  # a shop named: the model's category can stay
    q = read("by category", earlier=["zomato last month"], session=spends, keyword="zomato", aggregation="breakdown")
    assert q.keyword == "zomato"  # a follow-up keeps what the question before named


def test_income_words_read_as_income(spends):
    assert read("how much income this year", session=spends).transaction_type == "Income"
    assert read("what I earned in 2026", session=spends).transaction_type == "Income"
