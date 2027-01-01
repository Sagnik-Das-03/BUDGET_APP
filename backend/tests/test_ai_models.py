"""The local AI's models from the Admin page: any .litertlm file, uploaded or
downloaded from a Hugging Face link, named after its file, with no built-in
list and nothing suggested; removed again, and which does what."""
import hashlib
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.llm import config, models_store, router as router_module
from app.llm.router import LLMRouter

FILE = b"LITERTLM\x01\x00\x00\x00" + b"a made-up model file " * 5000
SHA = hashlib.sha256(FILE).hexdigest()


@pytest.fixture
def store(tmp_path, monkeypatch):
    """A models folder of its own."""
    monkeypatch.setattr(config.settings, "lite_llm_models_dir", str(tmp_path / "models"))
    monkeypatch.setattr(models_store, "CHOICES", tmp_path / "ai_tasks.json")
    monkeypatch.setattr(models_store, "_busy", {})
    return tmp_path


@pytest.fixture
def hugging_face():
    sent = {"body": FILE}

    class Files(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(sent["body"])))
            self.end_headers()
            self.wfile.write(sent["body"])

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Files)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    sent["url"] = f"http://127.0.0.1:{server.server_port}/resolve/main/Some-Model_1B.litertlm"
    yield sent
    server.shutdown()
    server.server_close()


def wait_done():
    end = time.time() + 5
    while any(b.get("how") for b in models_store._busy.values()) and time.time() < end:
        time.sleep(0.01)


def upload(name, data=FILE):
    writer = models_store.begin_upload(name, len(data))
    for i in range(0, len(data), 4096):
        writer.write(data[i:i + 4096])
    models_store.end_upload(writer, whole=True)


def put(key, file_name, data=FILE):
    """A model put in the folder by hand, as older copies of the app did."""
    folder = config.settings.lite_llm_dir / key
    folder.mkdir(parents=True)
    (folder / file_name).write_bytes(data)


def models():
    return {m["key"]: m for m in models_store.listing()}


def test_no_models_and_no_suggestions_until_one_is_added(store):
    assert models_store.listing() == []
    # same_as names another feature (AI training uses Ask's model), never a model.
    assert all(set(t) <= {"task", "name", "chosen", "same_as"} and t["chosen"] is None for t in models_store.tasks())
    assert not hasattr(config, "RECOMMENDED") and not hasattr(config, "MODEL_FILES")


def test_an_upload_is_named_after_its_file_and_shows_its_sha256(store):
    upload("My Model-2B.litertlm")
    m = models()["my_model_2b"]
    assert (m["name"], m["file"], m["sha256"], m["size"], m["here"]) == ("My Model-2B", "My Model-2B.litertlm", SHA, len(FILE), True)
    assert config.model_path("my_model_2b").read_bytes() == FILE
    with pytest.raises(models_store.ModelError, match="already here"):
        models_store.begin_upload("My Model-2B.litertlm", len(FILE))


def test_only_litertlm_files_are_taken(store):
    with pytest.raises(models_store.ModelError, match=".litertlm"):
        models_store.begin_upload("model.bin", 10)
    with pytest.raises(models_store.ModelError, match=".litertlm"):
        models_store.begin_upload("../../evil.litertlm/../x", 10)
    writer = models_store.begin_upload("fake.litertlm", 100)
    with pytest.raises(models_store.ModelError, match="isn't a LiteRT-LM"):
        writer.write(b"not a model at all")
    with pytest.raises(models_store.ModelError):
        models_store.end_upload(writer, whole=False)
    assert models_store.listing() == [] and not list(config.settings.lite_llm_dir.iterdir())


def test_an_upload_cut_short_leaves_nothing(store):
    writer = models_store.begin_upload("half.litertlm", len(FILE))
    writer.write(FILE[:100])
    with pytest.raises(models_store.ModelError, match="stopped"):
        models_store.end_upload(writer, whole=False)
    assert not list(config.settings.lite_llm_dir.iterdir())


def test_files_already_in_the_folder_are_picked_up_with_their_choices(store):
    put("qwen_old", "Old-Model.litertlm")
    (config.settings.lite_llm_dir / "qwen_old" / "Old-Model.litertlm_1_2.xnnpack_cache").write_bytes(b"cache")
    models_store.CHOICES.write_text('{"summarize": "qwen_old", "categorize": "gone"}', encoding="utf-8")
    m = models()["qwen_old"]
    assert m["name"] == "Old-Model" and m["tasks"] == ["summarize"]
    end = time.time() + 5  # its SHA-256 is worked out once, in the background
    while models()["qwen_old"]["sha256"] is None and time.time() < end:
        time.sleep(0.01)
    assert models()["qwen_old"]["sha256"] == SHA
    assert models_store.task_model("summarize") == "qwen_old" and models_store.task_model("categorize") is None


def test_a_download_from_a_link_is_named_after_its_file(store, hugging_face):
    models_store.download(hugging_face["url"])
    wait_done()
    m = models()["some_model_1b"]
    assert m["name"] == "Some-Model_1B" and m["sha256"] == SHA
    assert not list(config.model_path("some_model_1b").parent.glob("*.part"))


def test_a_download_that_isnt_a_model_is_never_kept(store, hugging_face):
    hugging_face["body"] = b"<html>not found</html>" * 100
    models_store.download(hugging_face["url"])
    wait_done()
    m = models()["some_model_1b"]
    assert not m["here"] and "isn't a LiteRT-LM" in m["error"]
    assert not list(config.settings.lite_llm_dir.iterdir())
    models_store.remove("some_model_1b", lambda key: None)  # the failed try goes away
    assert models_store.listing() == []


@pytest.mark.parametrize("url", [
    "http://huggingface.co/a/b/resolve/main/m.litertlm",  # not https
    "https://example.com/a/b/resolve/main/m.litertlm",
    "https://huggingface.co/a/b/blob/main/m.litertlm",  # the page, not the file
    "https://huggingface.co/a/b/resolve/main/m.gguf",
])
def test_only_hugging_face_download_links_are_taken(store, url):
    with pytest.raises(models_store.ModelError):
        models_store.download(url)


def test_one_at_a_time_and_only_with_room_on_the_drive(store, monkeypatch):
    writer = models_store.begin_upload("a.litertlm", 10)
    with pytest.raises(models_store.ModelError, match="Another model"):
        models_store.begin_upload("b.litertlm", 10)
    writer.drop()
    models_store._busy.clear()
    monkeypatch.setattr(models_store.shutil, "disk_usage", lambda p: type("U", (), {"free": 10})())
    with pytest.raises(models_store.ModelError, match="free space"):
        models_store.begin_upload("b.litertlm", 10)


def test_removing_unloads_it_first_and_takes_its_caches(store):
    upload("m.litertlm")
    path = config.model_path("m")
    path.with_name(path.name + "_123.xnnpack_cache").write_bytes(b"cache")
    unloaded = []
    models_store.remove("m", unloaded.append)
    assert unloaded == ["m"] and not list(config.settings.lite_llm_dir.iterdir())


def test_a_model_does_nothing_until_it_is_set_for_a_task(store, monkeypatch):
    monkeypatch.setattr(router_module, "litert_lm", object())  # the runtime, as if installed
    r = LLMRouter()
    upload("one.litertlm")
    upload("two.litertlm")
    assert not r.available and all(not r.ready(t) for t in config.TASKS)
    assert "Admin page" in r.reason("summarize")
    models_store.choose("categorize", "two")
    assert r.ready("categorize") and r.model_for("categorize") == "two"
    assert r.available and not r.ready("summarize")


def test_choosing_needs_the_model_here_and_off_turns_the_feature_off(store, monkeypatch):
    monkeypatch.setattr(router_module, "litert_lm", object())
    with pytest.raises(models_store.ModelError, match="Add that model first"):
        models_store.choose("summarize", "big")
    upload("big.litertlm")
    models_store.choose("summarize", "big")
    assert next(t for t in models_store.tasks() if t["task"] == "summarize") == {
        "task": "summarize", "name": models_store.TASK_NAMES["summarize"], "chosen": "big"}
    models_store.choose("summarize", None)
    assert not LLMRouter().ready("summarize")
    with pytest.raises(models_store.ModelError):
        models_store.choose("no_such_task", "big")


def test_removing_a_model_turns_off_the_features_it_was_set_for(store, monkeypatch):
    monkeypatch.setattr(router_module, "litert_lm", object())
    upload("one.litertlm")
    upload("two.litertlm")
    models_store.choose("categorize", "one")
    models_store.choose("query_parse", "one")
    models_store.choose("autocomplete", "two")
    models_store.remove("one", lambda key: None)
    assert models_store._chosen() == {"autocomplete": "two"}
    assert not LLMRouter().ready("categorize") and LLMRouter().ready("autocomplete")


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
        llm_api.download_model(llm_api.DownloadIn(url="https://huggingface.co/a/b/resolve/main/m.litertlm"))
    assert not_admin.value.status_code == 403
    monkeypatch.setattr(auth, "is_admin_profile_active", lambda: True)
    upload("mine.litertlm")
    assert [m["key"] for m in llm_api.list_models()["models"]] == ["mine"]
