"""The words of an answer as the model writes them (Ask): only the answer,
without the empty thinking block a Qwen3 model starts with, and a model that
refuses a system message gets it in the question, as with the whole answer."""
from types import SimpleNamespace

import pytest

from app.llm import router as router_module
from app.llm.router import LLMRouter

REFUSED = "litert_lm_conversation_send_message failed: INTERNAL: Failed to apply template: invalid operation"


class Engine:
    def __init__(self, pieces, takes_system=True):
        self.pieces, self.takes_system, self.sent, self.closed = pieces, takes_system, [], 0

    def create_conversation(self, system_message=None, **_):
        engine = self

        class Conversation:
            def send_message_stream(self, prompt):
                engine.sent.append((system_message, prompt))
                if system_message and not engine.takes_system:
                    raise RuntimeError(REFUSED)
                for piece in engine.pieces:
                    yield {"content": [{"type": "text", "text": piece}]}

            def close(self):
                engine.closed += 1
        return Conversation()


@pytest.fixture
def router(monkeypatch):
    monkeypatch.setattr(router_module, "litert_lm", SimpleNamespace(ThinkingConfig=lambda **_: None))
    r = LLMRouter()
    monkeypatch.setattr(r, "model_for", lambda task: "m")
    monkeypatch.setattr(r, "ready", lambda task: True)
    return r


def use(router, monkeypatch, engine):
    monkeypatch.setattr(router, "_engine_for_model", lambda key, backend=None: engine)
    return engine


def test_the_words_come_a_piece_at_a_time_without_the_thinking_block(router, monkeypatch):
    engine = use(router, monkeypatch, Engine(["<think>", "\n\n", "</think>", "\n\n", "You spent", " \u20b9450", " on food\ufffd"]))
    pieces = list(router.complete_stream("summarize", "zomato?", system_message="Be brief."))
    assert pieces == ["You spent", " \u20b9450", " on food-"]
    assert engine.sent == [("Be brief.\n/no_think", "zomato?")] and engine.closed == 1


def test_a_model_without_a_thinking_block_starts_at_once(router, monkeypatch):
    use(router, monkeypatch, Engine(["Hi", " there"]))
    assert list(router.complete_stream("summarize", "q")) == ["Hi", " there"]


def test_a_model_that_refuses_the_system_message_gets_it_in_the_question(router, monkeypatch):
    engine = use(router, monkeypatch, Engine(["Food"], takes_system=False))
    assert list(router.complete_stream("summarize", "Swiggy", system_message="Pick one.")) == ["Food"]
    assert engine.sent == [("Pick one.\n/no_think", "Swiggy"), (None, "Pick one.\n/no_think\n\nSwiggy")]
    assert "m" in router._no_system and engine.closed == 2  # remembered; both conversations closed


def test_a_failure_after_words_were_sent_is_not_tried_again(router, monkeypatch):
    class Breaks(Engine):
        def create_conversation(self, system_message=None, **_):
            conversation = super().create_conversation(system_message)

            def stream(prompt):
                yield {"content": [{"type": "text", "text": "Half"}]}
                raise RuntimeError(REFUSED)
            conversation.send_message_stream = stream
            return conversation
    engine = use(router, monkeypatch, Breaks([]))
    got = []
    with pytest.raises(RuntimeError):
        for piece in router.complete_stream("summarize", "q", system_message="s"):
            got.append(piece)
    assert got == ["Half"] and engine.closed == 1 and "m" not in router._no_system
