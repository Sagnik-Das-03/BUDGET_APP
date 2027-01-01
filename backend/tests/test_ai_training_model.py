"""AI training can have a model of its own (bigger and slower is fine in the
background), and uses Ask's until it has one; each model runs on the
processor or the graphics chip, as chosen on the Admin page."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api import llm as llm_api
from app.llm import config, models_store, router as router_module
from app.llm.router import LLMRouter
from tests.test_ai_models import store, upload  # noqa: F401 - the fixture, and a model added through the app


def test_training_uses_asks_model_until_it_has_its_own(store):  # noqa: F811
    upload("small.litertlm")
    upload("big.litertlm")
    assert models_store.task_model("train") is None  # nothing for Ask either: off
    models_store.choose("query_parse", "small")
    assert models_store.task_model("train") == "small"
    models_store.choose("train", "big")
    assert models_store.task_model("train") == "big" and models_store.task_model("query_parse") == "small"
    models_store.choose("train", None)
    assert models_store.task_model("train") == "small"
    row = next(t for t in models_store.tasks() if t["task"] == "train")
    assert row == {"task": "train", "name": "AI training", "chosen": None, "same_as": "Ask, AI search and Quick add"}


def test_each_model_runs_where_it_was_told(store, monkeypatch):  # noqa: F811
    upload("web.litertlm")
    monkeypatch.setattr(config.settings, "llm_backend", "cpu")
    assert models_store.runs_on("web") == "cpu"  # the usual, until chosen
    models_store.set_runs_on("web", "gpu")
    assert models_store.runs_on("web") == "gpu"
    assert next(m for m in models_store.listing() if m["key"] == "web")["runs_on"] == "gpu"
    with pytest.raises(models_store.ModelError):
        models_store.set_runs_on("web", "npu")
    models_store.remove("web", lambda key: None)
    assert models_store.runs_on("web") == "cpu"  # went with it


def test_the_router_starts_a_model_where_it_was_told(store, monkeypatch):  # noqa: F811
    upload("web.litertlm")
    models_store.set_runs_on("web", "gpu")
    monkeypatch.setattr(router_module, "litert_lm", SimpleNamespace())
    r = LLMRouter()
    started = []
    monkeypatch.setattr(r, "_create_engine", lambda path, backend: started.append(backend) or object())
    assert r.check_loads("web") is None and started == ["gpu"] and r.backend_for("web") == "gpu"


def test_a_place_it_cant_start_is_refused_and_goes_back(store, monkeypatch):  # noqa: F811
    upload("web.litertlm")
    monkeypatch.setattr(llm_api, "_admin_here", lambda: None)
    monkeypatch.setattr(llm_api.llm_router, "check_loads",
                        lambda key: None if models_store.runs_on(key) == "gpu" else "It can't be started on the processor.")
    monkeypatch.setattr(llm_api.llm_router, "unload", lambda key: None)
    llm_api.model_runs_on("web", llm_api.RunsOnIn(where="gpu"))
    assert models_store.runs_on("web") == "gpu"
    with pytest.raises(HTTPException) as refused:
        llm_api.model_runs_on("web", llm_api.RunsOnIn(where="cpu"))
    assert refused.value.status_code == 400 and "processor" in refused.value.detail
    assert models_store.runs_on("web") == "gpu"  # back to where it starts


def test_two_models_answer_side_by_side_one_model_in_turn(monkeypatch):
    """A training round on its own model doesn't make Ask wait; one model
    still answers one question at a time."""
    import threading
    fake = SimpleNamespace(ThinkingConfig=lambda **_: None)
    monkeypatch.setattr(router_module, "litert_lm", fake)
    r = LLMRouter()
    inside, most, gate = [], [0], threading.Event()

    class Engine:
        def create_conversation(self, **_):
            engine = self

            class Conversation:
                def send_message(self, prompt, response_format=None):
                    inside.append(engine)
                    most[0] = max(most[0], len(inside))
                    gate.wait(2)
                    inside.remove(engine)
                    return {}

                def close(self):
                    pass
            return Conversation()

    def ask(engine):
        r._send_message(engine, "q", system_message=None, max_output_tokens=8, enable_thinking=False,
                        constrained_decoding_config=None, response_format=None)

    big, small = Engine(), Engine()
    threads = [threading.Thread(target=ask, args=(e,)) for e in (big, small)]
    [t.start() for t in threads]
    for _ in range(200):
        if len(inside) == 2:
            break
        threading.Event().wait(0.01)
    assert most[0] == 2  # both were answering at once
    gate.set(); [t.join() for t in threads]

    gate.clear(); most[0] = 0
    threads = [threading.Thread(target=ask, args=(big,)) for _ in range(2)]
    [t.start() for t in threads]
    threading.Event().wait(0.2)
    assert most[0] == 1  # the same model waits its turn
    gate.set(); [t.join() for t in threads]
