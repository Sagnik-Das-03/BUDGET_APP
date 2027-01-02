"""Ask answers from the app's own figures: a month's budgets, the savings goal
and the bills due, as the dashboard works them out. Read from the words by
plain code; the model is never offered them. The model is made up."""
from datetime import date, timedelta

import pytest

from app.llm import ask as asking
from app.llm.router import LLMRouter
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.savings_goal import SavingsGoalRepository
from tests.test_ask_compare import spends  # noqa: F401 (a fixture)
from tests.test_ask_wider import NOTHING, read


@pytest.mark.parametrize("question, figure", [
    ("how am I doing on my budgets", "budget"),
    ("am I over budget on food", "budget"),
    ("how much is left to spend this month", "budget"),
    ("am I on track for my savings goal", "goal"),
    ("will I hit my goal this month", "goal"),
    ("what bills are due this week", "bills"),
    ("any payments coming up", "bills"),
    ("what's due", "bills"),
    ("how much did I spend on bills last month", "sum"),  # a category, not what is due
])
def test_the_figure_is_read_from_the_words(question, figure):
    assert read(question).aggregation == figure


def test_a_budget_is_a_whole_month_and_bills_the_days_ahead():
    today = date.today()
    q = read("my budgets last month")
    assert q.date_from.day == 1 and q.date_to.month == q.date_from.month and q.date_to < today.replace(day=1)
    q = read("am I on track for my savings goal")
    assert (q.date_from, q.date_to) == (today.replace(day=1), asking._month_end(today))
    q = read("what bills are due")
    assert (q.date_from, q.date_to) == (today, today + timedelta(days=7))
    assert asking._period(q)[2] == "in the next 7 days"
    q.date_to = today + timedelta(days=20)
    assert asking._period(q)[2] == f"by {q.date_to.day} {q.date_to.strftime('%b')}"


@pytest.fixture
def budgets(spends):  # noqa: F811
    food, rent = (CategoryRepository(spends).get_by_name(n) for n in ("Food", "Rent"))
    BudgetRepository(spends).set_goal(food, 800, "2025-12")
    BudgetRepository(spends).set_goal(rent, 10000, "2025-12", fixed=True)
    SavingsGoalRepository(spends).set_goal(5000, "2025-12")
    spends.commit()
    return spends


def test_all_budgets_for_a_month(budgets):
    q = read("how am I doing on my budgets in December 2025", session=budgets)
    result = asking.compute(budgets, q)
    assert sorted((g["name"], g["total"], g["goal"]) for g in result.breakdown) == [("Food", 950, 800), ("Rent", 9000, 10000)]
    assert (result.value, result.whole) == (9950, 10800)
    assert asking._lead(q, result) == "92% of your budgets in December 2025, 1 over"
    assert asking._plain_sentence(q, result, "Rs ") == \
        "You spent Rs 9,950 of Rs 10,800 budgeted in December 2025: Rs 850 left. Over: Food by Rs 150."
    assert len(result.rows) == 3 and asking._search(q, result) is not None  # the rows behind it
    assert asking._chips(q)[-2:] == ["in December 2025", "budget"]


def test_one_categorys_budget(budgets):
    q = read("am I over budget on food in December 2025", session=budgets)
    result = asking.compute(budgets, q)
    assert asking._lead(q, result) == "119% of the Food budget in December 2025"
    assert asking._plain_sentence(q, result, "Rs ") == \
        "You spent Rs 950 of your Rs 800 Food budget in December 2025: Rs 150 over."


def test_no_budget_set_is_said_plainly(budgets):
    q = read("my budgets in November 2025", session=budgets)
    result = asking.compute(budgets, q)
    assert asking._lead(q, result) is None
    assert asking._plain_sentence(q, result, "Rs ") == "No budgets are set in November 2025."


def test_the_savings_goal(budgets):
    q = read("am I on track for my savings goal in December 2025", session=budgets)
    result = asking.compute(budgets, q)
    assert (result.value, result.whole) == (10050, 5000)  # 20,000 in, 9,950 out
    assert asking._lead(q, result) == "201% of your savings goal in December 2025"
    assert asking._plain_sentence(q, result, "Rs ") == "You saved Rs 10,050 of your Rs 5,000 goal in December 2025 (201%)."
    assert asking._search(q, result) is None and asking._chips(q) == ["in December 2025", "savings goal"]
    assert asking.judge("q", q, result, [])[0] == "high"  # no rows, but found


def test_the_bills_due(budgets, monkeypatch):
    calls = []

    def due(session, today, days):
        calls.append((today, days))
        return [{"name": "Netflix", "amount": 649, "due": "2027-01-01", "late": True},
                {"name": "Airtel", "amount": 399, "due": "2027-01-05", "late": False}]
    monkeypatch.setattr(asking, "bills_due", due)
    q = read("what bills are due", session=budgets)
    result = asking.compute(budgets, q)
    assert calls == [(date.today(), 7)]
    assert asking._lead(q, result) == "Netflix next, 1 Jan (late)"
    assert asking._plain_sentence(q, result, "Rs ") == \
        "2 bills due in the next 7 days, Rs 1,048 in all: Netflix was due 1 Jan (Rs 649), Airtel on 5 Jan (Rs 399)."
    assert asking._chart(q, result)["points"] == [{"key": "Netflix", "value": 649}, {"key": "Airtel", "value": 399}]
    monkeypatch.setattr(asking, "bills_due", lambda session, today, days: [])
    result = asking.compute(budgets, q)
    assert asking._plain_sentence(q, result, "Rs ") == "No bills are due in the next 7 days."
    assert asking.judge("q", q, result, [])[0] == "low"


def test_the_whole_answer_gives_the_budget(budgets, monkeypatch):
    monkeypatch.setattr(LLMRouter, "ready", lambda self, task: True)
    monkeypatch.setattr(asking.llm_router, "complete_json", lambda task, prompt, **_: dict(NOTHING, categories=["Rent"]))
    monkeypatch.setattr(asking.llm_router, "complete", lambda task, prompt, **_: "")
    done = list(asking.steps(budgets, "how am I doing on my budgets in December 2025", None, stream=False))[-1]
    assert (done["aggregation"], done["amount"]) == ("budget", 9950)  # every budget: the model's Rent came from nowhere
    assert done["lead"] == "92% of your budgets in December 2025, 1 over"
