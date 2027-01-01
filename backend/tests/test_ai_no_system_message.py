"""A model whose own chat template can't take a system message (a Qwen3 4B
build failed every call with "Failed to apply template"): the instructions go
at the start of the question instead, found out once and remembered."""
from types import SimpleNamespace

import pytest

from app.llm import router as router_module
from app.llm.router import LLMRouter

REFUSED = ("litert_lm_conversation_send_message failed with status INTERNAL (13): INTERNAL: Failed to apply "
           "template: invalid operation: tried to use + operator on unsupported types string and sequence")


class Engine:
    def __init__(self, takes_system: bool):
        self.takes_system, self.sent = takes_system, []

    def create_conversation(self, system_message=None, **_):
        engine = self

        class Conversation:
            def send_message(self, prompt, response_format=None):
                engine.sent.append((system_message, prompt))
                if system_message and not engine.takes_system:
                    raise RuntimeError(REFUSED)
                return {"content": [{"type": "text", "text": "Food"}]}

            def close(self):
                pass
        return Conversation()


@pytest.fixture
def router(monkeypatch):
    fake = SimpleNamespace(ThinkingConfig=lambda **_: None, ConstrainedDecodingConfig=lambda **_: None,
                           LiteRtLmConstraintProviderType=SimpleNamespace(LL_GUIDANCE=None))
    monkeypatch.setattr(router_module, "litert_lm", fake)
    r = LLMRouter()
    monkeypatch.setattr(r, "model_for", lambda task: "m")
    return r


def use(router, monkeypatch, engine):
    monkeypatch.setattr(router, "_engine_for_model", lambda key, backend=None: engine)
    return engine


def test_a_model_that_refuses_the_system_message_gets_it_in_the_question(router, monkeypatch):
    engine = use(router, monkeypatch, Engine(takes_system=False))
    assert router.complete("categorize", "Swiggy order", system_message="Pick a category.") == "Food"
    # One refused try, then the same words at the start of the question.
    assert engine.sent[0] == ("Pick a category.\n/no_think", "Swiggy order")
    assert engine.sent[1] == (None, "Pick a category.\n/no_think\n\nSwiggy order")
    # Remembered: the next call doesn't pay the failed try again.
    router.complete("categorize", "Uber", system_message="Pick a category.")
    assert engine.sent[2] == (None, "Pick a category.\n/no_think\n\nUber") and len(engine.sent) == 3


def test_a_model_that_takes_it_is_sent_it_as_before(router, monkeypatch):
    engine = use(router, monkeypatch, Engine(takes_system=True))
    router.complete("categorize", "Swiggy order", system_message="Pick a category.")
    assert engine.sent == [("Pick a category.\n/no_think", "Swiggy order")]


def test_other_errors_are_not_retried(router, monkeypatch):
    class Broken(Engine):
        def create_conversation(self, system_message=None, **_):
            raise RuntimeError("out of memory")
    use(router, monkeypatch, Broken(takes_system=True))
    with pytest.raises(RuntimeError, match="out of memory"):
        router.complete("categorize", "Swiggy order", system_message="Pick a category.")
    assert not router._no_system


def test_a_replaced_model_file_is_tried_with_one_again(router, monkeypatch):
    use(router, monkeypatch, Engine(takes_system=False))
    router.complete("categorize", "Swiggy order", system_message="Pick a category.")
    assert "m" in router._no_system
    router.unload("m")
    assert "m" not in router._no_system
