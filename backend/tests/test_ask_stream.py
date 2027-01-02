"""Ask as it comes: the figures as soon as they're found, the words as the
model writes them, and at the end the answer kept (the model's words only if
they kept the figure, as with the whole answer at once). The model is made up."""
import contextvars
import json

import pytest

from app.api import llm
from app.imports.demo_data import seed_demo_data
from app.llm import ask as asking
from app.llm.router import LLMRouter
from app.repositories.transactions import TransactionRepository
from app.schemas import AskIn

NOTHING = dict(categories=[], exclude_categories=[], transaction_type="ANY", range_type="all_time", range_n=1, aggregation="sum", keyword="")


@pytest.fixture
def stream(session, monkeypatch):
    seed_demo_data(session)
    monkeypatch.setattr(LLMRouter, "ready", lambda self, task: True)

    def run(pieces, **parsed):
        monkeypatch.setattr(asking.llm_router, "complete_json", lambda task, prompt, **_: {**NOTHING, **parsed})

        def complete_stream(task, prompt, **_):
            assert task == "summarize"
            yield from pieces
        monkeypatch.setattr(asking.llm_router, "complete_stream", complete_stream)
        return list(asking.steps(session, "how many zomato orders?", None, stream=True))
    run.session = session
    return run


def test_the_figures_come_before_the_words_and_the_words_in_pieces(stream):
    n = len(TransactionRepository(stream.session).filter(search="zomato"))
    events = stream(["That was ", f"{n} ", "orders!"], keyword="zomato", aggregation="count")
    assert [e["step"] for e in events] == ["understanding", "understood", "found", "writing", "text", "text", "text", "done"]
    found = events[2]
    assert found["count"] == n and len(found["rows"]) == n
    assert found["plain"] == f'You had {n} transactions matching "zomato" all time.'
    assert "".join(e["text"] for e in events if e["step"] == "text") == f"That was {n} orders!"
    done = events[-1]
    assert done["answer"] == f"That was {n} orders!" and done["message_id"] and done["thread_id"]


def test_words_that_change_the_figure_give_way_to_the_plain_sentence(stream):
    n = len(TransactionRepository(stream.session).filter(search="zomato"))
    done = stream(["About ", "9999999."], keyword="zomato", aggregation="count")[-1]
    assert done["answer"] == f'You had {n} transactions matching "zomato" all time.'


def test_a_model_that_fails_while_writing_leaves_the_plain_sentence(stream, monkeypatch):
    def broken(task, prompt, **_):
        yield "Half an ans"
        raise RuntimeError("the model stopped")
    events = stream([], keyword="zomato", aggregation="count")
    monkeypatch.setattr(asking.llm_router, "complete_stream", broken)
    events = list(asking.steps(stream.session, "how many zomato orders?", None, stream=True))
    assert events[-1]["step"] == "done" and events[-1]["answer"] == events[2]["plain"]


def test_the_endpoint_sends_one_json_object_a_line(stream):
    stream(["Hi"], keyword="zomato")  # sets the made-up model up
    assert llm.ask_stream(AskIn(question="zomato total"), stream.session).media_type == "application/x-ndjson"
    steps = asking.steps(stream.session, "zomato total", None, stream=True)
    lines = [json.loads(line) for line in llm.ndjson(steps, contextvars.copy_context())]
    assert lines[0] == {"step": "understanding"} and lines[-1]["step"] == "done"
    assert isinstance(lines[2]["rows"][0]["amount"], float)  # rows made plain JSON


def test_a_failure_ends_the_stream_with_a_done_line(stream):
    def steps():
        yield {"step": "understanding"}
        raise RuntimeError("disk full")
    lines = [json.loads(line) for line in llm.ndjson(steps(), contextvars.copy_context())]
    assert lines[-1]["step"] == "done" and "disk full" in lines[-1]["answer"]


def test_the_whole_answer_at_once_is_unchanged(stream):
    stream(["unused"], keyword="zomato")
    out = llm.ask(AskIn(question="zomato total"), stream.session)
    assert out.answer.startswith("You spent") and out.rows
