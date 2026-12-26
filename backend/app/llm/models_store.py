"""The local AI's model files: which are here, and getting the others, by
downloading them from Hugging Face or uploading a copy you already have
(another computer's, or a copy of the app run from the code). App-wide, like
the backup: the admin profile manages it, on this computer only (api/llm.py).

Only the files in config.MODEL_SOURCES are taken, checked by their SHA-256,
whichever way they come: a model file is run by native code, so an unknown
one never is. A file is written as <name>.part and only renamed once it is
whole and checked, so a half-done one is never loaded."""
import hashlib
import json
import logging
import shutil
import threading
import urllib.request
from typing import Iterator, Optional
from urllib.parse import urlsplit

from app.core.config import BASE_DIR
from app.llm.config import MODEL_DISPLAY_NAMES, MODEL_FILES, MODEL_SOURCES, RECOMMENDED, model_path

logger = logging.getLogger("budget_tracker.models")

CHUNK = 1024 * 1024
SPARE = 1024 ** 3  # kept free on the drive besides the model, for its caches and the rest


# Which model does which task: only what the admin set. A task with none is off.
CHOICES = BASE_DIR / "data" / "ai_tasks.json"
TASK_NAMES = {
    "autocomplete": "Suggestions while you type",
    "categorize": "Choosing categories",
    "query_parse": "Ask, AI search, Quick add and AI training",
    "summarize": "Ask's answers and AI Explain",
}


class ModelError(ValueError):
    """What to tell the person."""


_lock = threading.Lock()
_busy: dict[str, dict] = {}  # key -> {"how": download|upload, "done": bytes, "error": str|None}


def _source(key: str) -> dict:
    if key not in MODEL_SOURCES:
        raise ModelError("The app doesn't know that model.")
    return MODEL_SOURCES[key]


def download_url(key: str) -> str:
    s = _source(key)
    return f"https://huggingface.co/{s['repo']}/resolve/{s['revision']}/{MODEL_FILES[key]}"


def _accepted(key: str) -> set[str]:
    s = _source(key)
    return {s["sha256"], *s["also"]}


def listing() -> list[dict]:
    out = []
    for key, s in MODEL_SOURCES.items():
        path = model_path(key)
        busy = _busy.get(key) or {}
        out.append({
            "key": key, "name": MODEL_DISPLAY_NAMES.get(key, key), "for": s["for"],
            "tasks": sorted(t for t, k in _chosen().items() if k == key),  # what it is set for
            "size": s["size"], "here": path.exists(), "file": MODEL_FILES[key],
            "busy": busy.get("how"), "done": busy.get("done", 0), "error": busy.get("error"),
        })
    return out


def _room_for(key: str) -> None:
    folder = model_path(key).parent
    folder.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(folder).free
    need = _source(key)["size"] + SPARE
    if free < need:
        raise ModelError(f"Not enough free space: it needs {need / 1024 ** 3:.1f} GB, the drive has {free / 1024 ** 3:.1f} GB.")


def _start(key: str, how: str) -> None:
    with _lock:
        if any(b.get("how") for b in _busy.values()):
            raise ModelError("Another model is being added. Wait until it's done.")
        _busy[key] = {"how": how, "done": 0, "error": None}


class Writer:
    """Takes the file piece by piece, then checks it and puts it in place."""

    def __init__(self, key: str):
        self.key, self.path = key, model_path(key)
        self.part = self.path.with_name(self.path.name + ".part")
        self.limit = _source(key)["size"] * 2
        self.digest, self.done = hashlib.sha256(), 0
        self.out = open(self.part, "wb")

    def write(self, chunk: bytes) -> None:
        self.done += len(chunk)
        if self.done > self.limit:
            raise ModelError("That file is much bigger than this model.")
        self.digest.update(chunk)
        self.out.write(chunk)
        _busy[self.key]["done"] = self.done

    def finish(self) -> None:
        self.out.close()
        if self.digest.hexdigest() not in _accepted(self.key):
            raise ModelError(f"That isn't the {MODEL_DISPLAY_NAMES.get(self.key, self.key)} file the app knows "
                             f"({MODEL_FILES[self.key]}), or it didn't arrive whole.")
        self.part.replace(self.path)

    def drop(self) -> None:
        self.out.close()
        self.part.unlink(missing_ok=True)


def _from_url(url: str) -> Iterator[bytes]:
    if urlsplit(url).scheme != "https" and urlsplit(url).hostname != "127.0.0.1":  # the latter: tests
        raise ModelError("Models come over https only.")
    request = urllib.request.Request(url, headers={"User-Agent": "BudgetTracker"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        while chunk := answer.read(CHUNK):
            yield chunk


def _download(key: str, url: str) -> None:
    writer = None
    try:
        writer = Writer(key)
        for chunk in _from_url(url):
            writer.write(chunk)
        writer.finish()
        _busy.pop(key, None)
        logger.info("Model %s downloaded", key)
    except ModelError as e:
        _busy[key].update(how=None, error=str(e))
    except Exception as e:  # the network, mostly
        logger.warning("Model %s download failed: %s", key, e)
        _busy[key].update(how=None, error="The download stopped. Check the internet connection and try again.")
    finally:
        if writer:
            writer.drop()  # nothing left behind once it's in place, or if it failed


def download(key: str, url: Optional[str] = None) -> None:
    """Starts it in the background; listing() shows how far it is."""
    if model_path(key).exists():
        raise ModelError("That model is already here.")
    _room_for(key)
    _start(key, "download")
    threading.Thread(target=_download, args=(key, url or download_url(key)), daemon=True).start()


def begin_upload(key: str) -> Writer:
    """The file sent from the browser: write() each piece as it arrives, then
    end_upload(). In a worker thread, as the file is gigabytes."""
    if model_path(key).exists():
        raise ModelError("That model is already here.")
    _room_for(key)
    _start(key, "upload")
    try:
        return Writer(key)
    except Exception:
        _busy.pop(key, None)
        raise


def end_upload(writer: Writer, whole: bool) -> None:
    """`whole`: the browser sent all of it. Raises ModelError if it isn't right."""
    try:
        if not whole:
            raise ModelError("The upload stopped before the whole file arrived. Try again.")
        writer.finish()
    finally:
        writer.drop()
        _busy.pop(writer.key, None)


def remove(key: str, unload) -> None:
    """The model and its caches (the files named after it, beside it)."""
    _source(key)
    if (_busy.get(key) or {}).get("how"):
        raise ModelError("That model is being added right now.")
    path = model_path(key)
    unload(key)
    for file in path.parent.glob(f"{path.name}*"):
        file.unlink()
    _busy.pop(key, None)
    _save({task: k for task, k in _chosen().items() if k != key})  # its features go off


def _chosen() -> dict[str, str]:
    try:
        saved = json.loads(CHOICES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {task: key for task, key in saved.items() if task in RECOMMENDED and key in MODEL_FILES} \
        if isinstance(saved, dict) else {}


def task_model(task: str) -> Optional[str]:
    """The model set for this task on the Admin page; None: its features are off."""
    return _chosen().get(task)


def tasks() -> list[dict]:
    chosen = _chosen()
    return [{"task": task, "name": TASK_NAMES.get(task, task), "recommended": RECOMMENDED[task],
             "chosen": chosen.get(task)} for task in RECOMMENDED]


def choose(task: str, key: Optional[str]) -> None:
    """`key` None: no model, so the task's features are off."""
    if task not in RECOMMENDED:
        raise ModelError("The app has no such task.")
    if key is not None and key not in MODEL_FILES:
        raise ModelError("The app doesn't know that model.")
    if key is not None and not model_path(key).exists():
        raise ModelError("Add that model first: download or upload it.")
    chosen = _chosen()
    if key is None:
        chosen.pop(task, None)
    else:
        chosen[task] = key
    _save(chosen)


def _save(chosen: dict[str, str]) -> None:
    CHOICES.parent.mkdir(parents=True, exist_ok=True)
    tmp = CHOICES.with_suffix(".tmp")
    tmp.write_text(json.dumps(chosen, indent=1), encoding="utf-8")
    tmp.replace(CHOICES)
