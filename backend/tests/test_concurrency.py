"""Things using a profile's database at once don't block each other: reading
never waits for a write (WAL), and an AI model is never asked while the same
request holds an unsaved write (app/core/concurrency.py)."""
import sqlite3
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from app.core import concurrency
from app.core.db import Base
from app.llm import router as router_module
from app.llm.router import LLMRouter
from app.models import ChatThread


@pytest.fixture
def engine(tmp_path):
    e = create_engine(f"sqlite:///{tmp_path / 'p.db'}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(e)
    yield e
    e.dispose()


def test_every_connection_is_wal_and_waits_for_another_write(engine):
    with engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert c.exec_driver_sql("PRAGMA busy_timeout").scalar() == concurrency.WAIT_FOR_WRITE_MS


def test_a_reader_in_the_middle_of_reading_does_not_stop_a_write(engine, tmp_path):
    with engine.connect() as reader:
        reader.exec_driver_sql("BEGIN")
        assert reader.execute(text("SELECT count(*) FROM chat_threads")).scalar() == 0  # holds a read
        writer = sqlite3.connect(tmp_path / "p.db", timeout=0.3)
        writer.execute("INSERT INTO chat_threads (title, created_at, updated_at) VALUES ('x', '2027-01-01', '2027-01-01')")
        writer.commit()  # without WAL: "database is locked" until the reader finishes
        writer.close()
        assert reader.execute(text("SELECT count(*) FROM chat_threads")).scalar() == 0  # its own snapshot
        reader.exec_driver_sql("ROLLBACK")


@pytest.fixture
def router(monkeypatch):
    class Conversation:
        def send_message(self, prompt, **_):
            return {"content": [{"type": "text", "text": "ok"}]}

        def send_message_stream(self, prompt):
            yield {"content": [{"type": "text", "text": "ok"}]}

        def close(self):
            pass
    monkeypatch.setattr(router_module, "litert_lm", SimpleNamespace(ThinkingConfig=lambda **_: None))
    r = LLMRouter()
    monkeypatch.setattr(r, "model_for", lambda task: "m")
    monkeypatch.setattr(r, "ready", lambda task: True)
    engine = SimpleNamespace(create_conversation=lambda **_: Conversation())
    monkeypatch.setattr(r, "_engine_for_model", lambda key, backend=None: engine)
    return r


@pytest.mark.parametrize("ask", [lambda r: r.complete("summarize", "q"), lambda r: list(r.complete_stream("summarize", "q"))])
def test_a_model_asked_while_a_write_is_held_is_refused(engine, router, ask):
    session = sessionmaker(bind=engine)()
    session.add(ChatThread(title="unsaved"))
    session.flush()  # the write lock is taken here, not at commit
    with pytest.raises(concurrency.HeldDuringModel):
        ask(router)
    session.commit()
    assert ask(router) in ("ok", ["ok"])  # saved first: fine
    session.close()


def test_outside_the_tests_it_is_logged_not_refused(engine, router, monkeypatch, caplog):
    monkeypatch.setattr(concurrency, "STRICT", False)
    session = sessionmaker(bind=engine)()
    session.add(ChatThread(title="unsaved"))
    session.flush()
    assert router.complete("summarize", "q") == "ok"
    assert "unsaved database write" in caplog.text
    session.rollback()
    session.close()
