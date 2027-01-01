"""A model this computer can't start is refused when it is chosen for a task,
with why, instead of every use of it failing later (a build for web browsers
set for training failed each category with "couldn't be read")."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.api import llm as llm_api
from app.llm import models_store, router as router_module
from app.llm.config import ModelCantLoad
from app.llm.router import LLMRouter

NOT_FOUND = RuntimeError("litert_lm_engine_create failed with status NOT_FOUND (5)")


@pytest.fixture
def runtime(monkeypatch, tmp_path):
    monkeypatch.setattr(router_module, "litert_lm", SimpleNamespace())
    monkeypatch.setattr(router_module, "model_path", lambda key: tmp_path)  # a path that exists
    return tmp_path


def starts_only(monkeypatch, router, backends):
    def create(path, backend):
        if backend not in backends:
            raise NOT_FOUND
        return object()
    monkeypatch.setattr(router, "_create_engine", create)


def test_a_model_that_cant_start_is_found_out_with_words_for_the_screen(runtime, monkeypatch):
    r = LLMRouter()
    starts_only(monkeypatch, r, {"gpu"})
    why = r.check_loads("web_build")
    assert why and "can't be started on this computer's processor (CPU)" in why and "web browsers" in why and "Admin page" in why
    assert "web_build" not in r._engines


def test_one_that_starts_stays_loaded(runtime, monkeypatch):
    r = LLMRouter()
    starts_only(monkeypatch, r, {"cpu"})
    assert r.check_loads("fine") is None and "fine" in r._engines


def test_in_use_it_fails_with_the_same_words(runtime, monkeypatch):
    r = LLMRouter()
    starts_only(monkeypatch, r, set())
    with pytest.raises(ModelCantLoad, match="Admin page"):
        r._engine_for_model("broken")


def test_gpu_falls_back_to_cpu_and_says_so_only_if_neither_starts(runtime, monkeypatch):
    monkeypatch.setattr(router_module.settings, "llm_backend", "gpu")
    r = LLMRouter()
    starts_only(monkeypatch, r, {"cpu"})
    assert r.check_loads("cpu_only") is None and r.backend_for("cpu_only") == "cpu"
    starts_only(monkeypatch, r, set())
    assert "graphics chip (GPU)" in r.check_loads("neither")


def test_choosing_it_for_a_task_is_refused(monkeypatch):
    monkeypatch.setattr(llm_api, "_admin_here", lambda: None)
    monkeypatch.setattr(models_store, "added_keys", lambda: ["web_build"])
    monkeypatch.setattr(llm_api.llm_router, "check_loads", lambda key: "It can't be started on this computer.")
    chosen = []
    monkeypatch.setattr(models_store, "choose", lambda task, key: chosen.append(key))
    with pytest.raises(HTTPException) as refused:
        llm_api.choose_task_model("query_parse", llm_api.TaskModelIn(model="web_build"))
    assert refused.value.status_code == 400 and "can't be started" in refused.value.detail and chosen == []
    # Turning a task off needs no check.
    monkeypatch.setattr(llm_api, "_models_out", lambda: {})
    llm_api.choose_task_model("query_parse", llm_api.TaskModelIn(model=None))
    assert chosen == [None]
