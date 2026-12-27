"""How long the app takes and what fails, for Speed and errors on the Admin
page: requests to the app (per route), Google Sheets syncs (per profile) and
AI answers (per feature and model). The last DAYS days, one record per day,
in one small file next to the profiles. Never synced, never sent anywhere.

Times are counted in buckets (BOUNDS_MS) rather than kept one by one, so the
file stays small however busy the app is; "typical" and "slowest 5%" are read
from the buckets, so they are an upper bound: 140 ms shows as "up to 250 ms"."""
import json
import os
import threading
import time
from contextlib import contextmanager
from datetime import date
from typing import Optional

from app.core.config import BASE_DIR

PATH = BASE_DIR / "data" / "timings.json"
KINDS = ("request", "sync", "ai")
BOUNDS_MS = (25, 50, 100, 250, 500, 1000, 2500, 5000, 10_000, 30_000, 60_000)  # and one for slower
DAYS = 7
MAX_KEYS = 300  # per kind and day: routes are a fixed list, but a stray one mustn't grow the file
SAVE_EVERY = 60  # seconds: not a write per request
MAX_ERROR = 300  # characters of the last error kept

_lock = threading.Lock()
_days: Optional[dict] = None  # {"2026-12-27": {"request": {key: record}}}
_saved_at = 0.0


def _load() -> dict:
    global _days
    if _days is None:
        try:
            data = json.loads(PATH.read_text(encoding="utf-8"))
            _days = data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            _days = {}
    return _days


def _save(force: bool = False) -> None:
    global _saved_at
    if _days is None or (not force and time.monotonic() - _saved_at < SAVE_EVERY):
        return
    _saved_at = time.monotonic()
    try:
        PATH.parent.mkdir(parents=True, exist_ok=True)
        part = PATH.with_suffix(".part")
        part.write_text(json.dumps(_days), encoding="utf-8")
        os.replace(part, PATH)  # a crash midway leaves the old file, never half of one
    except OSError:
        pass  # numbers about speed aren't worth breaking a request for


def record(kind: str, key: str, ms: float, *, error: Optional[str] = None, refused: bool = False) -> None:
    """One request, sync or AI answer. `error`: it failed (what went wrong);
    `refused`: the app said no on purpose (not logged in, not found)."""
    today = date.today().isoformat()
    with _lock:
        days = _load()
        records = days.setdefault(today, {}).setdefault(kind, {})
        for old in sorted(days)[:-DAYS]:  # only the last DAYS days are kept
            del days[old]
        if key not in records and len(records) >= MAX_KEYS:
            key = "(others)"
        r = records.setdefault(key, {"n": 0, "errors": 0, "refused": 0, "ms": 0.0, "max": 0.0,
                                     "buckets": [0] * (len(BOUNDS_MS) + 1)})
        r["n"] += 1
        r["ms"] += ms
        r["max"] = max(r["max"], ms)
        r["buckets"][next((i for i, bound in enumerate(BOUNDS_MS) if ms <= bound), len(BOUNDS_MS))] += 1
        if error is not None:
            r["errors"] += 1
            r["last_error"] = {"at": round(time.time()), "what": error[:MAX_ERROR]}
        elif refused:
            r["refused"] += 1
        _save()


class _Watch:
    error: Optional[str] = None

    def fail(self, what: str) -> None:
        self.error = what or "failed"


@contextmanager
def timed(kind: str, key: str):
    """with timed("sync", profile) as t: ...; t.fail(why) if it went wrong.
    An exception counts as a failure, and goes on."""
    watch, start = _Watch(), time.perf_counter()
    try:
        yield watch
    except BaseException as e:
        watch.fail(f"{type(e).__name__}: {e}")
        raise
    finally:
        record(kind, key, (time.perf_counter() - start) * 1000, error=watch.error)


def _percentile(buckets: list[int], share: float, slowest: float) -> float:
    """The bucket's upper bound where `share` of them are reached; never more
    than the slowest one seen."""
    wanted, seen = share * sum(buckets), 0
    for i, count in enumerate(buckets):
        seen += count
        if count and seen >= wanted:
            return min(BOUNDS_MS[i], slowest) if i < len(BOUNDS_MS) else slowest
    return slowest


def summary(days: int = DAYS) -> dict:
    """Per kind, one row per key over the last `days` days, slowest first."""
    with _lock:
        recent = sorted(_load())[-days:]
        merged: dict[str, dict[str, dict]] = {kind: {} for kind in KINDS}
        for day in recent:
            for kind, records in _days[day].items():
                for key, r in records.items():
                    m = merged.setdefault(kind, {}).setdefault(key, {"n": 0, "errors": 0, "refused": 0, "ms": 0.0, "max": 0.0,
                                                                     "buckets": [0] * (len(BOUNDS_MS) + 1)})
                    for field in ("n", "errors", "refused", "ms"):
                        m[field] += r[field]
                    m["max"] = max(m["max"], r["max"])
                    m["buckets"] = [a + b for a, b in zip(m["buckets"], r["buckets"])]
                    if r.get("last_error") and r["last_error"]["at"] >= m.get("last_error", {}).get("at", 0):
                        m["last_error"] = r["last_error"]
    out = {}
    for kind, records in merged.items():
        rows = [{"key": key, "count": r["n"], "errors": r["errors"], "refused": r["refused"],
                 "average_ms": round(r["ms"] / r["n"]), "typical_ms": round(_percentile(r["buckets"], 0.5, r["max"])),
                 "slow_ms": round(_percentile(r["buckets"], 0.95, r["max"])), "max_ms": round(r["max"]),
                 "last_error": r.get("last_error")} for key, r in records.items() if r["n"]]
        out[kind] = sorted(rows, key=lambda row: (-row["slow_ms"], row["key"]))
    return {"days": days, "since": recent[0] if recent else None, **out}


def flush() -> None:
    """At shutdown: what came since the last save."""
    with _lock:
        _save(force=True)


class TimedRequests:
    """Times each /api/ request, under its route ("GET /api/transactions/{id}"),
    never the address itself, so no id or name ends up in the file. Plain ASGI,
    added first so it sits next to the routes: it sees which route answered."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            return await self.inner(scope, receive, send)
        status, start = {}, time.perf_counter()

        async def watch(message):
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
            await send(message)

        error = None
        try:
            await self.inner(scope, receive, watch)
        except BaseException as e:
            error = f"{type(e).__name__}: {e}"
            raise
        finally:
            route = scope.get("route")
            key = f"{scope['method']} {route.path if route is not None and hasattr(route, 'path') else '(no such address)'}"
            code = status.get("code", 500)
            if error is None and code >= 500:
                error = f"answered {code}"
            record("request", key, (time.perf_counter() - start) * 1000, error=error, refused=400 <= code < 500)
