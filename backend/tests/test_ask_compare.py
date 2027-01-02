"""Ask compares two periods and gives a part of the whole, both read from the
words by plain code: the model is never offered either (it would need a
second period, or the whole to divide by). The model is made up."""
from datetime import date, timedelta

import pytest

from app.llm import ask as asking
from app.llm.router import LLMRouter
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from tests.test_ask_wider import NOTHING, read

TODAY = date(2027, 1, 2)
JAN, DEC, NOV = (date(2027, 1, 1), date(2027, 1, 31)), (date(2026, 12, 1), date(2026, 12, 31)), (date(2026, 11, 1), date(2026, 11, 30))


@pytest.mark.parametrize("question, periods", [
    ("did I spend more this month than last month", (JAN, DEC)),
    ("this month vs last month", (JAN, DEC)),
    ("spent more this month than last", (JAN, DEC)),
    ("this month vs the month before", (JAN, DEC)),
    ("how does my spending compare to last month", (JAN, DEC)),  # about the month after it
    ("compare November 2026 and December 2026", (NOV, DEC)),
    ("November 2025 vs November 2026", ((date(2025, 11, 1), date(2025, 11, 30)), NOV)),
    ("the last 30 days vs the 30 before", ((date(2026, 12, 4), TODAY), (date(2026, 11, 4), date(2026, 12, 3)))),
    ("spent more than 500 last month", None),  # an amount, not a period
    ("more on food than on rent this month", None),  # two categories: not this
    ("how much did I spend last month", None),
])
def test_the_two_periods_come_from_the_words(question, periods):
    rest = asking.read_amounts(question)[0]
    assert asking._two_periods(rest, TODAY, None) == periods


def test_whole_months_step_back_as_whole_months():
    assert asking._shift(date(2026, 3, 1), date(2026, 3, 31), back=True) == (date(2026, 2, 1), date(2026, 2, 28))
    assert asking._shift(date(2026, 1, 1), date(2026, 12, 31), back=True) == (date(2025, 1, 1), date(2025, 12, 31))
    assert asking._shift(date(2026, 11, 1), date(2026, 12, 31), back=False) == (date(2027, 1, 1), date(2027, 2, 28))


def test_a_follow_up_compares_with_the_period_before():
    q = read("compared with the period before", earlier=["food in December 2026"])
    assert q.aggregation == "compare"
    assert ((q.date_from, q.date_to), (q.compare_from, q.compare_to)) == (DEC, NOV)


@pytest.mark.parametrize("question, aggregation", [
    ("what % of my spending was food", "share"),
    ("what percentage went on food", "share"),
    ("how much of my income goes to rent", "share"),
    ("what share of spending is food", "share"),
    ("what % of my spending goes where", "breakdown"),  # nothing named: how it all splits
])
def test_a_share_is_read_from_the_words(spends, question, aggregation):
    assert read(question, session=spends).aggregation == aggregation


@pytest.fixture
def spends(session):
    food = CategoryRepository(session).add("Food")
    rent = CategoryRepository(session).add("Rent")
    salary = CategoryRepository(session).add("Salary")
    salary.is_income = True
    account = AccountRepository(session).ensure_default()
    for day, words, amount, category, kind in [
        (date(2025, 11, 3), "UPI/4471/ZOMATO LTD", 300, food, TransactionType.expense),
        (date(2025, 11, 20), "UPI/9921/ZOMATO LTD", 450, food, TransactionType.expense),
        (date(2025, 12, 5), "UPI/1111/SWIGGY", 250, food, TransactionType.expense),
        (date(2025, 12, 9), "UPI/5555/ZOMATO LTD", 700, food, TransactionType.expense),
        (date(2025, 12, 1), "Rent December", 9000, rent, TransactionType.expense),
        (date(2025, 12, 1), "Salary December", 20000, salary, TransactionType.income),
    ]:
        TransactionRepository(session).create(date=day, description=words, amount=amount, category=category,
                                              transaction_type=kind, account=account)
    session.commit()
    return session


def test_food_this_period_against_the_one_before(spends):
    q = read("food in December 2025 vs November 2025", session=spends)
    assert (q.aggregation, q.categories) == ("compare", ["Food"])
    result = asking.compute(spends, q)
    assert [(g["name"], g["total"], g["count"]) for g in result.breakdown] == \
        [("in December 2025", 950, 2), ("in November 2025", 750, 2)]
    assert result.value == 950 and len(result.rows) == 4  # both periods' rows are the evidence
    assert asking._lead(q, result) == "December 2025, up 27% on November 2025"
    assert asking._plain_sentence(q, result, "Rs ") == \
        "You spent Rs 950 on Food in December 2025, Rs 200 more than in November 2025 (Rs 750)."
    assert asking._chart(q, result) == {"by": "period", "points": [
        {"key": "November 2025", "value": 750}, {"key": "December 2025", "value": 950}]}
    assert asking._search(q, result)["from"] == "2025-11-01" and asking._search(q, result)["to"] == "2025-12-31"
    assert "December 2025 vs November 2025" in asking._chips(q)
    assert asking._keeps_the_figure("Rs 950 against Rs 750 before.", q, result)
    assert not asking._keeps_the_figure("Rs 950, a little more than before.", q, result)


def test_nothing_before_is_said_plainly(spends):
    q = read("food in November 2025 vs October 2025", session=spends)
    result = asking.compute(spends, q)
    assert asking._lead(q, result) == "November 2025: nothing in October 2025 to compare"


def test_a_share_of_spending(spends):
    q = read("what % of my spending was food in December 2025", session=spends)
    result = asking.compute(spends, q)
    assert (result.value, result.whole) == (950, 9950)
    assert asking._lead(q, result) == "9.5% of your spending in December 2025"
    assert asking._plain_sentence(q, result, "Rs ") == \
        "Rs 950 on Food (expense) in December 2025 was 9.5% of your spending (Rs 9,950)."
    assert asking._chart(q, result) is None
    assert "share of spending" in asking._chips(q)
    assert asking._keeps_the_figure("Food took 9.5% of it.", q, result)


def test_a_share_of_income_divides_spending_by_income(spends):
    q = read("how much of my income went to rent in December 2025", session=spends)
    assert (q.share_of, q.transaction_type, q.categories) == ("Income", "Expense", ["Rent"])
    result = asking.compute(spends, q)
    assert (result.value, result.whole, result.share) == (9000, 20000, 45)
    assert asking._plain_sentence(q, result, "Rs ") == \
        "Rs 9,000 on Rent (expense) in December 2025 was 45% of your income (Rs 20,000)."


def test_the_whole_answer_compares(spends, monkeypatch):
    """End to end: the model says "this month, total"; the words say two months."""
    monkeypatch.setattr(LLMRouter, "ready", lambda self, task: True)
    monkeypatch.setattr(asking.llm_router, "complete_json", lambda task, prompt, **_: dict(NOTHING, categories=["Food"]))
    monkeypatch.setattr(asking.llm_router, "complete", lambda task, prompt, **_: "")
    done = list(asking.steps(spends, "food in December 2025 vs November 2025", None, stream=False))[-1]
    assert (done["aggregation"], done["amount"]) == ("compare", 950)
    assert done["lead"] == "December 2025, up 27% on November 2025"
    assert done["answer"].startswith("You spent Rs") or "950" in done["answer"]


def test_a_category_the_words_name_is_not_also_a_word_to_find(spends):
    """The real model added "food" as a word to find in descriptions: only a
    few rows say food, so the share came out far too small."""
    q = read("what % of my spending went on food in December 2025", session=spends, categories=["Food"], keyword="food")
    assert (q.categories, q.keyword) == (["Food"], "")
    q = read("food at zomato", session=spends, keyword="zomato")
    assert q.keyword == "zomato"  # a shop the words found stays


def test_more_compares_even_with_a_shop_called_more(spends):
    TransactionRepository(spends).create(date=date(2025, 12, 20), description="MORE SUPERMARKET", amount=400,
                                         category=CategoryRepository(spends).list()[0], transaction_type=TransactionType.expense,
                                         account=AccountRepository(spends).ensure_default())
    spends.commit()
    q = read("did I spend more this month than last month", session=spends, categories=["Food"])
    assert (q.aggregation, q.categories, q.keyword) == ("compare", [], "")  # the model's Food came from nowhere


def test_a_period_not_over_yet_says_so(spends):
    q = read("food in December 2025 vs November 2025", session=spends)
    q.date_from, q.date_to = date.today().replace(day=1), date.today() + timedelta(days=1)
    q.compare_from, q.compare_to = asking._shift(q.date_from, q.date_to, back=True)
    assert " so far" in asking._lead(q, asking.compute(spends, q))
