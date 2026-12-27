"""Speed and errors on the Admin page (app/core/timings.py): requests per
route, syncs per profile, AI answers per feature and model, for 7 days."""
import asyncio
import json
from pathlib import Path
from datetime import date, timedelta

import pytest
from fastapi import FastAPI, HTTPException

from app.core import timings


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    # conftest gives each test its own file; this one also saves at once.
    monkeypatch.setattr(timings, "_saved_at", 0.0)


def test_tests_never_write_the_real_file():
    assert Path(__file__).resolve().parents[1] not in timings.PATH.resolve().parents  # not this checkout's data/


def get(app, path):
    """One GET, as a server hands it to the app."""
    scope = {"type": "http", "method": "GET", "path": path, "raw_path": path.encode(), "query_string": b"",
             "headers": [], "scheme": "http", "server": ("test", 80), "client": ("127.0.0.1", 1),
             "root_path": "", "http_version": "1.1"}

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        pass

    try:
        asyncio.run(app(scope, receive, send))
    except RuntimeError:
        pass  # the route that breaks on purpose


def row(kind, key, days=timings.DAYS):
    return next(r for r in timings.summary(days)[kind] if r["key"] == key)


def test_typical_and_slowest_come_from_the_buckets():
    for ms in [20] * 90 + [400] * 9 + [7000]:
        timings.record("request", "GET /api/x", ms)
    r = row("request", "GET /api/x")
    assert (r["count"], r["errors"], r["max_ms"]) == (100, 0, 7000)
    assert r["typical_ms"] == 25   # half are within the first bucket
    assert r["slow_ms"] == 500     # 95% are within 500 ms
    assert r["average_ms"] == round((20 * 90 + 400 * 9 + 7000) / 100)
    timings.record("request", "GET /api/one", 140)
    assert row("request", "GET /api/one")["slow_ms"] == 140  # never more than the slowest seen


def test_failures_and_refusals_are_counted_apart():
    timings.record("request", "POST /api/a", 10, refused=True)
    timings.record("request", "POST /api/a", 10, error="answered 500")
    timings.record("request", "POST /api/a", 10)
    r = row("request", "POST /api/a")
    assert (r["count"], r["errors"], r["refused"]) == (3, 1, 1)
    assert r["last_error"]["what"] == "answered 500"


def test_timed_counts_an_exception_or_a_failure_and_lets_it_go_on():
    with pytest.raises(ValueError):
        with timings.timed("ai", "categorize · qwen"):
            raise ValueError("model gone")
    with timings.timed("sync", "Asha") as watch:
        watch.fail("Sheets said 429")
    with timings.timed("sync", "Asha"):
        pass
    assert row("ai", "categorize · qwen")["last_error"]["what"] == "ValueError: model gone"
    assert (row("sync", "Asha")["count"], row("sync", "Asha")["errors"]) == (2, 1)


def test_only_seven_days_are_kept_and_the_file_has_no_limitless_keys(monkeypatch):
    old = {(date.today() - timedelta(days=n)).isoformat(): {"request": {}} for n in range(1, 10)}
    monkeypatch.setattr(timings, "_days", old)
    timings.record("request", "GET /api/x", 5)
    assert len(timings._days) == timings.DAYS and date.today().isoformat() in timings._days
    monkeypatch.setattr(timings, "MAX_KEYS", 2)
    for n in range(5):
        timings.record("request", f"GET /api/{n}", 5)
    assert set(timings._days[date.today().isoformat()]["request"]) == {"GET /api/x", "GET /api/0", "(others)"}


def test_it_is_saved_and_read_back_and_a_damaged_file_starts_again(monkeypatch):
    timings.record("sync", "Asha", 1200)
    timings.flush()
    monkeypatch.setattr(timings, "_days", None)
    assert row("sync", "Asha")["count"] == 1
    timings.PATH.write_text("not json")
    monkeypatch.setattr(timings, "_days", None)
    assert timings.summary()["sync"] == []
    assert "Asha" not in json.dumps(timings.summary())


def test_requests_are_kept_by_route_never_by_address():
    app = FastAPI()
    app.add_middleware(timings.TimedRequests)

    @app.get("/api/things/{name}")
    def thing(name: str):
        if name == "missing":
            raise HTTPException(404)
        if name == "broken":
            raise RuntimeError("database locked")
        return {"name": name}

    for name in ("Asha-HDFC", "Ravi", "missing", "broken"):
        get(app, f"/api/things/{name}")
    get(app, "/api/nowhere")
    get(app, "/not-api")
    r = row("request", "GET /api/things/{name}")
    assert (r["count"], r["refused"], r["errors"]) == (4, 1, 1)
    assert "database locked" in r["last_error"]["what"]
    assert row("request", "GET (no such address)")["refused"] == 1
    text = json.dumps(timings.summary())
    assert "Asha-HDFC" not in text and "Ravi" not in text and "not-api" not in text


def test_only_the_admin_on_this_computer_sees_them(monkeypatch):
    from app.api import timings as timings_api
    from app.security import auth, one_login
    monkeypatch.setattr(one_login, "other_device", lambda: False)
    monkeypatch.setattr(auth, "is_admin_profile_active", lambda: False)
    with pytest.raises(HTTPException) as e:
        timings_api.speed_and_errors(7)
    assert e.value.status_code == 403
    monkeypatch.setattr(auth, "is_admin_profile_active", lambda: True)
    assert timings_api.speed_and_errors(1)["days"] == 1
    monkeypatch.setattr(one_login, "other_device", lambda: True)
    with pytest.raises(HTTPException):
        timings_api.speed_and_errors(7)
