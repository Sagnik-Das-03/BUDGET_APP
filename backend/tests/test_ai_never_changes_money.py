"""The AI never changes your money data (app/core/ai_writes.py): once a model
has answered, that request writes only the AI's own tables. Each "request"
here runs in a context of its own, as the app runs them."""
import contextvars
from datetime import date
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.core import ai_writes
from app.core.ai_writes import AiWriteRefused, written_table
from app.llm import router as router_module
from app.llm.router import LLMRouter
from app.llm.rules import Rules
from app.models import ChatThread, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository


@pytest.fixture
def router(monkeypatch):
    """The real router down to the model itself, which answers "Food"."""
    class Conversation:
        def send_message(self, prompt, **_):
            return {"content": [{"type": "text", "text": "Food"}]}

        def close(self):
            pass
    monkeypatch.setattr(router_module, "litert_lm", SimpleNamespace(ThinkingConfig=lambda **_: None))
    r = LLMRouter()
    monkeypatch.setattr(r, "model_for", lambda task: "m")
    monkeypatch.setattr(r, "ready", lambda task: True)
    monkeypatch.setattr(r, "_engine_for_model", lambda key, backend=None: SimpleNamespace(
        create_conversation=lambda **_: Conversation()))
    return r


@pytest.fixture
def session(session):
    CategoryRepository(session).get_by_name("Food") or CategoryRepository(session).add("Food")
    session.commit()
    return session


def request(work):
    return contextvars.copy_context().run(work)


def add_spend(session, words="Lunch"):
    TransactionRepository(session).create(
        date=date(2027, 1, 1), description=words, amount=120, transaction_type=TransactionType.expense,
        category=CategoryRepository(session).get_by_name("Food"),
        account=AccountRepository(session).ensure_default())
    session.commit()


def test_after_the_model_answers_a_transaction_is_refused(session, router):
    def ai_request():
        router.complete("categorize", "Lunch at the canteen")
        with pytest.raises(AiWriteRefused, match="may not change"):
            add_spend(session)
        session.rollback()
    request(ai_request)
    assert TransactionRepository(session).filter() == []


def test_raw_sql_and_bulk_changes_are_refused_too(session, router):
    add_spend(session)

    def ai_request():
        router.complete("categorize", "Lunch")
        for sql in ("UPDATE transactions SET amount = 1", "DELETE FROM transactions",
                    "UPDATE categories SET name = 'x'", "INSERT OR REPLACE INTO budgets (id) VALUES (1)"):
            with pytest.raises(AiWriteRefused):
                session.execute(text(sql))
            session.rollback()
    request(ai_request)
    assert [t.amount for t in TransactionRepository(session).filter()] == [120]


def test_its_own_tables_are_written_as_usual(session, router):
    def ai_request():
        router.complete("categorize", "Lunch")
        session.add(ChatThread(title="What did I spend?"))
        Rules(session).learn("canteen lunch", CategoryRepository(session).get_by_name("Food"), right=1)
        session.commit()
    request(ai_request)
    assert session.query(ChatThread).count() == 1
    assert Rules(session).all()


def test_your_next_request_saves_what_it_suggested(session, router):
    """You approve the guess in a request of your own: it never asked the model."""
    guess = request(lambda: router.complete("categorize", "Lunch"))
    request(lambda: add_spend(session, f"Lunch ({guess})"))
    assert [t.description for t in TransactionRepository(session).filter()] == ["Lunch (Food)"]


def test_reading_is_never_refused(session, router):
    add_spend(session)

    def ai_request():
        router.complete("categorize", "Lunch")
        return len(TransactionRepository(session).filter())
    assert request(ai_request) == 1


def test_a_made_up_model_in_a_test_counts_as_the_model(session, monkeypatch):
    """tests/conftest.py: so every AI feature's own tests run under this rule."""
    monkeypatch.setattr(LLMRouter, "complete", lambda self, task, prompt, **_: "Food")

    def ai_request():
        LLMRouter().complete("categorize", "Lunch")
        with pytest.raises(AiWriteRefused):
            add_spend(session)
        session.rollback()
    request(ai_request)


@pytest.mark.parametrize("sql, table", [
    ("INSERT INTO transactions (id) VALUES (1)", "transactions"),
    ('INSERT OR REPLACE INTO "budgets" (id) VALUES (1)', "budgets"),
    ("REPLACE INTO app_settings VALUES (1)", "app_settings"),
    ("  update   Categories set name='x'", "categories"),
    ("UPDATE OR IGNORE transactions SET amount=1", "transactions"),
    ("DELETE FROM [accounts]", "accounts"),
    ("SELECT * FROM transactions", None),
    ("PRAGMA journal_mode", None),
])
def test_which_table_a_statement_writes(sql, table):
    assert written_table(sql) == table


def test_nothing_the_ai_keeps_is_money_data():
    """Adding a table to AI_TABLES is a choice to make here, on purpose."""
    assert ai_writes.AI_TABLES == {"chat_threads", "chat_messages", "ask_corrections", "ai_rules", "ai_rounds",
                                   "import_drafts"}
