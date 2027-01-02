"""While Ask waits on the model (seconds, and for good if the answer is left
unfinished) it holds no write on the database: the Sheets sync and deleting a
chat failed with "database is locked" when a streamed Ask had created its chat
first. On a real database file, with a second connection as the other writer."""
import sqlite3

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.llm import ask as asking
from app.llm.router import LLMRouter
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.chat import ChatRepository

ANY = dict(categories=[], exclude_categories=[], transaction_type="ANY", range_type="all_time", range_n=1, aggregation="sum", keyword="")


@pytest.fixture
def db_file(tmp_path, monkeypatch):
    path = tmp_path / "profile.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    session = sessionmaker(bind=engine, expire_on_commit=False)()
    CategoryRepository(session).ensure_defaults()
    AccountRepository(session).ensure_default()
    session.commit()
    monkeypatch.setattr(LLMRouter, "ready", lambda self, task: True)
    monkeypatch.setattr(asking.llm_router, "complete_json", lambda task, prompt, **_: dict(ANY))
    yield path, session
    session.close()
    engine.dispose()


def other_writer_can_write(path):
    other = sqlite3.connect(path, timeout=0.3)
    try:
        other.execute("UPDATE categories SET name = name")
        other.commit()
        return True
    except sqlite3.OperationalError as e:
        assert "locked" in str(e)
        return False
    finally:
        other.close()


@pytest.mark.parametrize("thread", ["new chat", "existing chat"])
def test_nothing_is_held_while_the_model_writes(db_file, monkeypatch, thread):
    path, session = db_file
    thread_id = None
    if thread == "existing chat":
        thread_id = ChatRepository(session).create_thread().id
        session.commit()
    checked = []

    def model_writes(task, prompt, **_):
        checked.append(other_writer_can_write(path))  # the model is busy for seconds here
        yield "You spent nothing."
    monkeypatch.setattr(asking.llm_router, "complete_stream", model_writes)

    events = list(asking.steps(session, "total spent", thread_id, stream=True))
    assert checked == [True]
    assert events[-1]["step"] == "done" and events[-1]["message_id"]
    assert (thread_id is None) or events[-1]["thread_id"] == thread_id


def test_an_answer_left_unfinished_holds_nothing(db_file, monkeypatch):
    path, session = db_file
    monkeypatch.setattr(asking.llm_router, "complete_stream", lambda *a, **k: iter(["Hi"]))
    steps = asking.steps(session, "total spent", None, stream=True)
    for event in steps:
        if event["step"] == "writing":
            break  # the drawer was closed: the rest never asked for
    assert other_writer_can_write(path)
    assert ChatRepository(session).list_threads() == []  # and no empty chat left behind


def test_the_question_reader_has_room_for_a_reply_spread_over_lines(db_file, monkeypatch):
    # A reply listing every other category to leave out, written over lines,
    # passes the 120 tokens it used to have for someone with many categories.
    path, session = db_file
    room = []
    monkeypatch.setattr(asking.llm_router, "complete_json",
                        lambda task, prompt, max_output_tokens, **_: room.append(max_output_tokens) or dict(ANY))
    monkeypatch.setattr(asking.llm_router, "complete_stream", lambda *a, **k: iter([]))
    list(asking.steps(session, "total income this year", None, stream=True))
    names = CategoryRepository(session).list()
    assert room[0] >= 40 + 12 * len(names)  # each category on its own line: up to ~12 tokens with its quotes and spaces
