"""The local AI's models from the Admin page: downloaded or uploaded, only
the files the app knows (by SHA-256), removed again, and which does what."""
import hashlib
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.llm import config, models_store, router as router_module
from app.llm.router import LLMRouter

FILE = b"a made-up model file " * 5000
SHA = hashlib.sha256(FILE).hexdigest()


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A models folder of its own, and small made-up models the app 'knows'."""
    monkeypatch.setattr(config.settings, "lite_llm_models_dir", str(tmp_path / "models"))
    monkeypatch.setattr(models_store, "CHOICES", tmp_path / "ai_tasks.json")
    monkeypatch.setattr(models_store, "_busy", {})
    for key in config.MODEL_SOURCES:
        monkeypatch.setitem(config.MODEL_SOURCES, key, {**config.MODEL_SOURCES[key], "size": len(FILE), "sha256": SHA, "also": []})
    return tmp_path


@pytest.fixture
def hugging_face():
    sent = {"body": FILE}

    class Files(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(sent["body"])

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sent["url"] = f"http://127.0.0.1:{server.server_port}/model"
    yield sent
    server.shutdown()
    server.server_close()


def wait_done(key):
    end = time.time() + 5
    while (models_store._busy.get(key) or {}).get("how") and time.time() < end:
        time.sleep(0.01)


def here(key):
    return next(m for m in models_store.listing() if m["key"] == key)["here"]


def test_the_three_models_the_app_uses_are_offered_and_no_other():
    used = set(config.TASK_MODEL.values())
    assert set(config.MODEL_SOURCES) == set(config.MODEL_FILES) == used
    assert "deepseek_r1" not in config.MODEL_FILES
    for key in used:  # pinned to a fixed version, over https
        url = models_store.download_url(key)
        assert url.startswith("https://huggingface.co/litert-community/") and config.MODEL_SOURCES[key]["revision"] in url


def test_a_download_is_checked_then_put_in_place(store, hugging_face):
    models_store.download("smol_lm2", hugging_face["url"])
    wait_done("smol_lm2")
    assert here("smol_lm2") and config.model_path("smol_lm2").read_bytes() == FILE
    assert not list(config.model_path("smol_lm2").parent.glob("*.part"))


def test_a_file_that_isnt_the_known_one_is_never_kept(store, hugging_face):
    hugging_face["body"] = b"something else " * 5000
    models_store.download("smol_lm2", hugging_face["url"])
    wait_done("smol_lm2")
    m = next(m for m in models_store.listing() if m["key"] == "smol_lm2")
    assert not m["here"] and "isn't the" in m["error"]
    assert not list(config.model_path("smol_lm2").parent.iterdir())  # nothing half-done left


def test_an_upload_is_checked_the_same_way(store):
    writer = models_store.begin_upload("qwen3_0_6b")
    for i in range(0, len(FILE), 4096):
        writer.write(FILE[i:i + 4096])
    models_store.end_upload(writer, whole=True)
    assert here("qwen3_0_6b")
    writer = models_store.begin_upload("qwen3_4b")
    writer.write(b"not a model")
    with pytest.raises(models_store.ModelError):
        models_store.end_upload(writer, whole=True)
    assert not here("qwen3_4b") and not models_store._busy


def test_an_upload_cut_short_leaves_nothing(store):
    writer = models_store.begin_upload("qwen3_4b")
    writer.write(FILE[:100])
    with pytest.raises(models_store.ModelError, match="stopped"):
        models_store.end_upload(writer, whole=False)
    assert not list(config.model_path("qwen3_4b").parent.iterdir())


def test_one_at_a_time_and_only_with_room_on_the_drive(store, monkeypatch):
    writer = models_store.begin_upload("smol_lm2")
    with pytest.raises(models_store.ModelError, match="Another model"):
        models_store.begin_upload("qwen3_4b")
    writer.drop()
    models_store._busy.clear()
    monkeypatch.setattr(models_store.shutil, "disk_usage", lambda p: type("U", (), {"free": 10})())
    with pytest.raises(models_store.ModelError, match="free space"):
        models_store.download("qwen3_4b")


def test_removing_unloads_it_first_and_takes_its_caches(store):
    path = config.model_path("smol_lm2")
    path.parent.mkdir(parents=True)
    path.write_bytes(FILE)
    path.with_name(path.name + "_123.xnnpack_cache").write_bytes(b"cache")
    unloaded = []
    models_store.remove("smol_lm2", unloaded.append)
    assert unloaded == ["smol_lm2"] and not list(path.parent.iterdir())


def test_the_ai_is_on_only_with_a_model_and_tasks_fall_back_to_one_that_is_here(store, monkeypatch):
    monkeypatch.setattr(router_module, "litert_lm", object())  # the runtime, as if installed
    r = LLMRouter()
    assert not r.available and "Admin page" in r.unavailable_reason
    path = config.model_path("qwen3_0_6b")
    path.parent.mkdir(parents=True)
    path.write_bytes(FILE)
    assert r.available
    assert r.model_for("categorize") == "qwen3_0_6b"  # its own
    assert r.model_for("quick_add") == "qwen3_0_6b"  # qwen3_4b isn't here: the next one


def test_the_admin_says_which_model_does_what(store, monkeypatch):
    monkeypatch.setattr(router_module, "litert_lm", object())
    for key in ("qwen3_0_6b", "smol_lm2"):
        config.model_path(key).parent.mkdir(parents=True)
        config.model_path(key).write_bytes(FILE)
    models_store.choose("categorize", "smol_lm2")
    assert LLMRouter().model_for("categorize") == "smol_lm2"
    assert next(t for t in models_store.tasks() if t["task"] == "categorize")["chosen"] == "smol_lm2"
    models_store.choose("categorize", None)  # back to the usual
    assert LLMRouter().model_for("categorize") == "qwen3_0_6b"
    with pytest.raises(models_store.ModelError):
        models_store.choose("categorize", "deepseek_r1")


def test_only_the_admin_profile_on_this_computer_manages_models(store, monkeypatch):
    from fastapi import HTTPException
    from app.api import llm as llm_api
    from app.security import auth, one_login
    monkeypatch.setattr(one_login, "other_device", lambda: True)
    with pytest.raises(HTTPException) as away:
        llm_api.list_models()
    assert away.value.status_code == 403
    monkeypatch.setattr(one_login, "other_device", lambda: False)
    monkeypatch.setattr(auth, "is_admin_profile_active", lambda: False)
    with pytest.raises(HTTPException) as not_admin:
        llm_api.download_model("smol_lm2")
    assert not_admin.value.status_code == 403
    monkeypatch.setattr(auth, "is_admin_profile_active", lambda: True)
    assert [m["key"] for m in llm_api.list_models()["models"]] == list(config.MODEL_SOURCES)
