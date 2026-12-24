"""Which pages of the app you open most (Settings > Most used pages). This
computer's, all profiles together: a count and the last time per page, in one
small file next to the profiles. Never synced, never sent anywhere."""
import json
import os
import re
import threading
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core.config import BASE_DIR

router = APIRouter(prefix="/api/usage", tags=["usage"])

PATH = BASE_DIR / "data" / "page_visits.json"
MAX_PAGES = 50  # pages are a few dozen; a stray address mustn't grow the file
_PAGE = re.compile(r"/[a-z_-]{0,30}")  # the app's own pages: "/", "/transactions"...
_lock = threading.Lock()


def _read() -> dict:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _write(data: dict) -> None:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = PATH.with_suffix(".tmp")
    temporary.write_text(json.dumps(data), encoding="utf-8")
    os.replace(temporary, PATH)


class PageIn(BaseModel):
    path: str


@router.post("/page")
def visited(payload: PageIn):
    if not _PAGE.fullmatch(payload.path):
        raise HTTPException(422, "Not a page of this app.")
    with _lock:
        data = _read()
        page = data.get(payload.path)
        if page is None:
            if len(data) >= MAX_PAGES:
                raise HTTPException(422, "Too many pages already.")
            page = data[payload.path] = {"count": 0, "first": time.time()}
        page["count"] += 1
        page["last"] = time.time()
        _write(data)
    return {"path": payload.path, "count": page["count"]}


@router.get("")
def most_used():
    """Most opened first."""
    pages = [{"path": path, "count": p.get("count", 0), "last": p.get("last"), "first": p.get("first")}
             for path, p in _read().items() if isinstance(p, dict)]
    return sorted(pages, key=lambda p: (-p["count"], p["path"]))


@router.delete("")
def reset():
    with _lock:
        _write({})
    return {"reset": True}
