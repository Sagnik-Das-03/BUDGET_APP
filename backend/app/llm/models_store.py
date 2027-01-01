"""The local AI's model files: whatever the admin adds, by uploading a
.litertlm file or downloading one from a Hugging Face link. App-wide, like the
backup: the admin profile manages it, on this computer only (api/llm.py).

There is no built-in list of models and nothing is suggested: a model is any
.litertlm file in its own folder under the models folder, named after its
file (the files carry no name of their own). Its key is that folder's name.
A file has to start like a LiteRT-LM model; it's written as <name>.part and
only renamed once it is whole, so a half-done one is never loaded, and its
SHA-256 is kept beside it (<name>.sha256) to show on the Admin page."""
import hashlib
import json
import logging
import re
import shutil
import threading
import urllib.request
from pathlib import Path
from typing import Iterator, Optional
from urllib.parse import unquote, urlsplit

from app.core import paths
from app.core.config import settings
from app.llm.config import SAME_AS, TASKS, WHERE, model_path

logger = logging.getLogger("budget_tracker.models")

CHUNK = 1024 * 1024
SPARE = 1024 ** 3  # kept free on the drive besides the model, for its caches and the rest
MAX_BYTES = 16 * 1024 ** 3  # far above any model this app can run
MAGIC = b"LITERTLM"  # how every .litertlm file starts
KEY = re.compile(r"[a-z0-9_]{1,60}")
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._ ()+-]{0,118}\.litertlm")

# Which model does which task: only what the admin set. A task with none is off.
CHOICES = paths.AI_TASKS
RUNS_ON = "runs-on.txt"  # in the model's folder: cpu or gpu (runs_on)
TASK_NAMES = {
    "autocomplete": "Suggestions while you type",
    "categorize": "Choosing categories",
    "query_parse": "Ask, AI search and Quick add",
    "summarize": "Ask's answers and AI Explain",
    "train": "AI training",
}


class ModelError(ValueError):
    """What to tell the person."""


_lock = threading.Lock()
_busy: dict[str, dict] = {}  # key -> {"how": download|upload, "file", "done": bytes, "error": str|None}
_hashing: set[str] = set()


def key_for(file_name: str) -> str:
    """Qwen3-0.6B.litertlm -> qwen3_0_6b: the model's folder and key."""
    return re.sub(r"[^a-z0-9]+", "_", Path(file_name).stem.lower()).strip("_")[:60] or "model"


def name_for(file_name: str) -> str:
    return Path(file_name).stem


def _checked_file(file_name: str) -> str:
    name = Path(file_name.replace("\\", "/")).name.strip()
    if not FILE.fullmatch(name):
        raise ModelError("Choose a .litertlm model file (letters, digits, spaces, dots and dashes in its name).")
    return name


def added_keys() -> list[str]:
    """The models here: each folder with a whole .litertlm file in it."""
    folder = settings.lite_llm_dir
    if not folder.is_dir():
        return []
    return sorted(d.name for d in folder.iterdir() if d.is_dir() and KEY.fullmatch(d.name) and model_path(d.name).exists())


def display_name(key: str) -> str:
    path = model_path(key)
    return name_for(path.name) if path.exists() else key


def _fingerprint(key: str) -> Optional[str]:
    """Its SHA-256, kept beside it; worked out once (in the background) for a
    file put in the folder by hand."""
    path = model_path(key)
    kept = path.with_name(path.name + ".sha256")
    if kept.exists():
        return kept.read_text(encoding="utf-8").strip() or None
    with _lock:
        if key in _hashing:
            return None
        _hashing.add(key)

    def work():
        try:
            digest = hashlib.sha256()
            with open(path, "rb") as f:
                while chunk := f.read(CHUNK):
                    digest.update(chunk)
            kept.write_text(digest.hexdigest(), encoding="utf-8")
        except OSError:
            logger.warning("Couldn't work out the SHA-256 of %s", path, exc_info=True)
        finally:
            _hashing.discard(key)

    threading.Thread(target=work, name="model-sha256", daemon=True).start()
    return None


def listing() -> list[dict]:
    chosen = _chosen()
    out = []
    for key in added_keys():
        if (_busy.get(key) or {}).get("how"):
            continue  # shown below, while it is still coming
        path = model_path(key)
        out.append({"key": key, "name": name_for(path.name), "file": path.name, "size": path.stat().st_size,
                    "sha256": _fingerprint(key), "tasks": sorted(t for t, k in chosen.items() if k == key),
                    "runs_on": runs_on(key), "here": True, "busy": None, "done": 0, "error": None})
    for key, b in list(_busy.items()):  # being added, or adding it failed
        if b.get("how") or key not in added_keys():
            out.append({"key": key, "name": name_for(b["file"]), "file": b["file"], "size": b.get("size") or 0,
                        "sha256": None, "tasks": [], "runs_on": None, "here": False, "busy": b.get("how"), "done": b.get("done", 0),
                        "error": b.get("error")})
    return out


def _room_for(size: int) -> None:
    folder = settings.lite_llm_dir
    folder.mkdir(parents=True, exist_ok=True)
    free = shutil.disk_usage(folder).free
    need = size + SPARE
    if free < need:
        raise ModelError(f"Not enough free space: it needs {need / 1024 ** 3:.1f} GB, the drive has {free / 1024 ** 3:.1f} GB.")


def _start(key: str, file_name: str, how: str, size: int = 0) -> None:
    with _lock:
        if any(b.get("how") for b in _busy.values()):
            raise ModelError("Another model is being added. Wait until it's done.")
        if key in added_keys():
            raise ModelError(f"{name_for(file_name)} is already here.")
        for old in [k for k, b in _busy.items() if not b.get("how")]:  # earlier failures: this is a new try
            _busy.pop(old)
        _busy[key] = {"how": how, "file": file_name, "size": size, "done": 0, "error": None}


class Writer:
    """Takes the file piece by piece, then checks it and puts it in place."""

    def __init__(self, key: str, file_name: str):
        self.key = key
        folder = settings.lite_llm_dir / key
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / file_name
        self.part = self.path.with_name(self.path.name + ".part")
        self.digest, self.done, self.start = hashlib.sha256(), 0, b""
        self.out = open(self.part, "wb")

    def write(self, chunk: bytes) -> None:
        self.done += len(chunk)
        if self.done > MAX_BYTES:
            raise ModelError("That file is far bigger than any model this app can run.")
        if len(self.start) < len(MAGIC):
            self.start += chunk[:len(MAGIC) - len(self.start)]
            if not MAGIC.startswith(self.start[:len(MAGIC)]):
                raise ModelError("That isn't a LiteRT-LM model file (.litertlm).")
        self.digest.update(chunk)
        self.out.write(chunk)
        _busy[self.key]["done"] = self.done

    def finish(self) -> None:
        self.out.close()
        if self.start != MAGIC:
            raise ModelError("That isn't a LiteRT-LM model file (.litertlm).")
        self.path.with_name(self.path.name + ".sha256").write_text(self.digest.hexdigest(), encoding="utf-8")
        self.part.replace(self.path)

    def drop(self) -> None:
        """Whatever isn't in place: the .part, and the folder if nothing else is in it."""
        self.out.close()
        self.part.unlink(missing_ok=True)
        if not self.path.exists():
            self.path.with_name(self.path.name + ".sha256").unlink(missing_ok=True)
            try:
                self.path.parent.rmdir()
            except OSError:
                pass


def _hugging_face_file(url: str) -> str:
    """https://huggingface.co/<owner>/<repo>/resolve/<version>/<file>.litertlm -> its file name."""
    parts = urlsplit(url.strip())
    local = parts.hostname == "127.0.0.1" and parts.scheme == "http"  # tests
    if not local and (parts.scheme != "https" or parts.hostname != "huggingface.co" or "/resolve/" not in parts.path):
        raise ModelError("Paste a Hugging Face download link: https://huggingface.co/…/resolve/…/<model>.litertlm")
    return _checked_file(unquote(parts.path.rsplit("/", 1)[-1]))


def _from_url(url: str, key: str) -> Iterator[bytes]:
    request = urllib.request.Request(url, headers={"User-Agent": "BudgetTracker"})
    with urllib.request.urlopen(request, timeout=60) as answer:
        size = int(answer.headers.get("Content-Length") or 0)
        if size:
            _room_for(size)
            _busy[key]["size"] = size
        while chunk := answer.read(CHUNK):
            yield chunk


def _download(key: str, file_name: str, url: str) -> None:
    writer = None
    try:
        writer = Writer(key, file_name)
        for chunk in _from_url(url, key):
            writer.write(chunk)
        writer.finish()
        _busy.pop(key, None)
        logger.info("Model %s downloaded", file_name)
    except ModelError as e:
        _busy[key].update(how=None, error=str(e))
    except Exception as e:  # the network, mostly
        logger.warning("Model %s download failed: %s", file_name, e)
        _busy[key].update(how=None, error="The download stopped. Check the link and the internet connection, and try again.")
    finally:
        if writer:
            writer.drop()  # nothing left behind once it's in place, or if it failed


def download(url: str) -> None:
    """Starts it in the background; listing() shows how far it is."""
    file_name = _hugging_face_file(url)
    key = key_for(file_name)
    _room_for(0)
    _start(key, file_name, "download")
    threading.Thread(target=_download, args=(key, file_name, url.strip()), daemon=True).start()


def begin_upload(file_name: str, size: int) -> Writer:
    """The file sent from the browser, named after it: write() each piece as
    it arrives, then end_upload(). In a worker thread, as the file is gigabytes."""
    file_name = _checked_file(file_name)
    key = key_for(file_name)
    _room_for(size)
    _start(key, file_name, "upload", size)
    try:
        return Writer(key, file_name)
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
    """The model, its caches and its folder; or a failed try at adding it."""
    if not KEY.fullmatch(key):
        raise ModelError("The app has no such model.")
    if (_busy.get(key) or {}).get("how"):
        raise ModelError("That model is being added right now.")
    if key not in added_keys():
        if _busy.pop(key, None) is None:
            raise ModelError("The app has no such model.")
        return
    unload(key)
    shutil.rmtree(settings.lite_llm_dir / key)
    _save({task: k for task, k in _chosen().items() if k != key})  # its features go off


def _chosen() -> dict[str, str]:
    try:
        saved = json.loads(CHOICES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    here = set(added_keys())
    return {task: key for task, key in saved.items() if task in TASKS and key in here} if isinstance(saved, dict) else {}


def task_model(task: str) -> Optional[str]:
    """The model set for this task on the Admin page, or the one it's the same
    as (SAME_AS) until it has its own; None: its features are off."""
    chosen = _chosen()
    return chosen.get(task) or (chosen.get(SAME_AS[task]) if task in SAME_AS else None)


def tasks() -> list[dict]:
    chosen = _chosen()
    return [{"task": task, "name": TASK_NAMES.get(task, task), "chosen": chosen.get(task),
             **({"same_as": TASK_NAMES[SAME_AS[task]]} if task in SAME_AS else {})} for task in TASKS]


def runs_on(key: str) -> str:
    """Where this model runs: its own choice on the Admin page, else LLM_BACKEND.
    Kept beside its file, so it goes when the model does."""
    try:
        where = (settings.lite_llm_dir / key / RUNS_ON).read_text(encoding="utf-8").strip()
    except OSError:
        where = ""
    return where if where in WHERE else (settings.llm_backend if settings.llm_backend in WHERE else "cpu")


def set_runs_on(key: str, where: str) -> None:
    if where not in WHERE:
        raise ModelError("A model runs on the processor or the graphics chip.")
    if key not in added_keys():
        raise ModelError("The app has no such model.")
    (settings.lite_llm_dir / key / RUNS_ON).write_text(where, encoding="utf-8")


def choose(task: str, key: Optional[str]) -> None:
    """`key` None: no model, so the task's features are off."""
    if task not in TASKS:
        raise ModelError("The app has no such task.")
    if key is not None and key not in added_keys():
        raise ModelError("Add that model first: upload it, or download it from a link.")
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
