"""Ask: what becomes of the model's reading of a question. The model is made up."""
import pytest

from app.api import llm
from app.imports.demo_data import seed_demo_data
from app.llm import ask as asking
from app.llm.router import LLMRouter
from app.repositories.chat import ChatRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import AskIn, ChatFeedbackIn

NOTHING = dict(categories=[], exclude_categories=[], transaction_type="ANY", range_type="all_time", range_n=1, aggregation="sum", keyword="")


@pytest.fixture
def ask(session, monkeypatch):
    seed_demo_data(session)
    monkeypatch.setattr(LLMRouter, "ready", lambda self, task: True)
    prompts = []

    def run(question="q", says="", thread=None, **parsed):
        def complete_json(task, prompt, **_):
            prompts.append(prompt)
            return {**NOTHING, **parsed}

        def complete(task, prompt, **_):
            prompts.append(prompt)
            return says
        monkeypatch.setattr(asking.llm_router, "complete_json", complete_json)
        monkeypatch.setattr(asking.llm_router, "complete", complete)
        return llm.ask(AskIn(question=question, thread_id=thread), session)
    run.session, run.prompts = session, prompts
    return run


def test_the_figure_comes_from_the_transactions(ask):
    rows = TransactionRepository(ask.session).filter(search="zomato")
    total = sum(t.amount for t in rows)
    out = ask("zomato", keyword="zomato")
    assert out.amount == round(total, 2) and out.count == len(out.rows) == len(rows) and out.confidence == "high"
    assert out.answer == f'You spent Rs {total:,.0f} matching "zomato" all time.'
    assert ask("zomato", keyword="zomato", aggregation="count").count == len(rows)
    assert ask("zomato", keyword="zomato", aggregation="avg").amount == round(total / len(rows), 2)


def test_the_models_words_count_only_with_the_right_figure(ask):
    n = len(TransactionRepository(ask.session).filter(search="zomato"))
    assert ask("zomato orders", says=f"That was {n} orders!", keyword="zomato", aggregation="count").answer == f"That was {n} orders!"
    assert ask("zomato orders", says="About 9999999.", keyword="zomato", aggregation="count").answer == f'You had {n} transactions matching "zomato" all time.'


def test_categories_and_breakdown(ask):
    assert {r.category for r in ask(categories=["RENT", "Not real"]).rows} == {"RENT"}
    top = ask(aggregation="breakdown", transaction_type="Expense")
    without = ask(aggregation="breakdown", transaction_type="Expense", exclude_categories=[top.category])
    assert top.category != without.category and top.category not in {r.category for r in without.rows}


def test_says_why_it_is_unsure(ask):
    nothing = ask("never bought", keyword="never bought")
    assert (nothing.confidence, len(nothing.confidence_reasons)) == ("low", 1)
    odd = ask(range_type="someday", aggregation="guess", keyword="")
    assert (odd.range, odd.confidence, len(odd.confidence_reasons)) == ("this_month", "medium" if odd.rows else "low", 2 if odd.rows else 3)


def test_learns_from_a_thumbs_down_and_follows_the_chat(ask):
    first = ask("money for cabs")
    llm.chat_feedback(first.message_id, ChatFeedbackIn(helpful=False, note="cabs are Transport"), ask.session)
    again = ask("money for cabs", thread=first.thread_id)
    assert again.confidence == "low" and "cabs are Transport" in again.confidence_reasons[0]
    assert "cabs are Transport" in ask.prompts[-2] and "Conversation so far" in ask.prompts[-2]
    assert again.thread_id == first.thread_id and len(ChatRepository(ask.session).list_messages(first.thread_id)) == 2


def test_without_a_model_it_still_answers(ask, monkeypatch):
    def broken(*_, **__):
        raise ValueError("cut off")
    ask()
    monkeypatch.setattr(asking.llm_router, "complete_json", broken)
    assert "Couldn't understand" in llm.ask(AskIn(question="q"), ask.session).answer
    monkeypatch.setattr(LLMRouter, "ready", lambda self, task: False)
    assert llm.ask(AskIn(question="q"), ask.session).answer == asking.llm_router.reason("query_parse")
