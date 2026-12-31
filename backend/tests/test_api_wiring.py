"""The dashboard, sync and AI routes as the page calls them: through FastAPI,
so query parameters are parsed, bodies checked and answers serialised, on a
real profile file filled with the made-up demo data. Every GET route of the
dashboard is called, read from the router itself: a new one is covered the
day it's added, or this fails until it's given what it needs. The AI routes
get a fake model, so what reaches it and what comes back can be checked."""
import asyncio
import json
from datetime import date, timedelta

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute

from app.api import balances as balances_api, dashboard as dashboard_api, llm as llm_api, sync as sync_api
from app.core import db
from app.dashboard import calculations as calc
from app.imports.demo_data import seed_demo_data
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.security.user_registry import UserRegistry
from app.sync import scheduler

PROFILE = "Home"


@pytest.fixture()
def home(tmp_path, monkeypatch):
    """One profile, open, with a year of demo data."""
    reg = UserRegistry(tmp_path / "registry.yaml")
    reg.add_user(PROFILE, f"{PROFILE}.db")
    reg.set_active(PROFILE)
    for module in (db, scheduler, sync_api):
        monkeypatch.setattr(module, "registry", reg)
    monkeypatch.setattr("app.security.user_registry.registry", reg)
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    db.create_empty_db(f"{PROFILE}.db")
    with db.session_for(f"{PROFILE}.db") as s:
        CategoryRepository(s).ensure_defaults()
        AccountRepository(s).ensure_default()
        seed_demo_data(s, months_back=12)
        s.commit()
    token = db.request_db.set(f"{PROFILE}.db")  # what the login gate sets for each request
    yield reg
    db.request_db.reset(token)


def call(router, method, path, body=None, overrides=None):
    """(status, JSON answer) of one request to an app made of `router` alone;
    `overrides`: FastAPI dependency overrides, such as who is logged in."""
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides.update(overrides or {})
    sent = []
    path, _, query = path.partition("?")
    raw = json.dumps(body).encode() if body is not None else b""
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method, "scheme": "http",
             "path": path, "raw_path": path.encode(), "query_string": query.encode(), "root_path": "",
             "client": ("127.0.0.1", 5000), "server": ("test", 80), "headers": [(b"content-type", b"application/json")]}

    async def receive():
        return {"type": "http.request", "body": raw, "more_body": False}

    async def send(message):
        sent.append(message)
    asyncio.run(app(scope, receive, send))
    content = b"".join(m.get("body", b"") for m in sent[1:])
    return sent[0]["status"], json.loads(content) if content else None


# ---------- the dashboard ----------

# What a route needs that has no default, as the page sends it.
NEEDS = {
    "/api/dashboard/category_drilldown": "category=Food-Order",
    "/api/dashboard/budget_vs_actual": "",
}
RANGES = ["", "range=this_month", "range=all_time",
          f"range=custom&date_from={date.today() - timedelta(days=90)}&date_to={date.today()}"]


def dashboard_gets():
    return sorted(r.path for r in dashboard_api.router.routes if isinstance(r, APIRoute) and "GET" in r.methods)


@pytest.mark.parametrize("path", dashboard_gets())
def test_every_dashboard_route_answers_for_every_range(home, path):
    for query in RANGES:
        status, answer = call(dashboard_api.router, "GET", f"{path}?{'&'.join(q for q in (NEEDS.get(path, ''), query) if q)}")
        assert status == 200, (path, query, answer)
        assert answer is not None


def test_the_summary_is_what_the_numbers_are(home):
    since, until = date.today() - timedelta(days=60), date.today()
    status, answer = call(dashboard_api.router, "GET", f"/api/dashboard/summary?range=custom&date_from={since}&date_to={until}")
    with db.session_for(f"{PROFILE}.db") as s:
        assert answer == json.loads(json.dumps(calc.totals(s, since, until)))
    assert status == 200 and answer["expenses"] > 0


@pytest.mark.parametrize("query", ["granularity=hourly", "range=custom&date_from=not-a-date", "limit=lots"])
def test_a_wrong_parameter_is_turned_away_not_guessed(home, query):
    path = "/api/dashboard/trend" if "granularity" in query or "limit" in query else "/api/dashboard/summary"
    assert call(dashboard_api.router, "GET", f"{path}?{query}")[0] == 422


def test_a_dismissed_unusual_one_stays_dismissed(home):
    from app.models import TransactionType
    from app.repositories.transactions import TransactionRepository
    with db.session_for(f"{PROFILE}.db") as s:  # ten times what Blinkit usually costs, today
        big = TransactionRepository(s).create(
            date=date.today(), description="Blinkit", amount=25000, transaction_type=TransactionType.expense,
            category=CategoryRepository(s).get_by_name("Quick-Commerce"), account=AccountRepository(s).default())
        s.commit()
        big_id = big.transaction_id
    ids = lambda: [i["transaction_id"] for i in call(dashboard_api.router, "GET", "/api/dashboard/unusual")[1]["items"]]  # noqa: E731
    assert big_id in ids()
    assert call(dashboard_api.router, "POST", "/api/dashboard/unusual/dismiss", {"transaction_id": big_id}) == (200, {"dismissed": True})
    assert big_id not in ids()
    assert call(dashboard_api.router, "POST", "/api/dashboard/unusual/dismiss", {"transaction_id": ""})[0] == 422


# ---------- balances ----------

def test_a_balance_typed_in_shows_and_can_be_taken_back(home):
    status, before = call(balances_api.router, "GET", "/api/balances")
    assert status == 200
    status, _ = call(balances_api.router, "POST", "/api/balances", {"account": "Primary", "balance": 12345.5, "date": str(date.today())})
    assert status == 200, _
    _, after = call(balances_api.router, "GET", "/api/balances")
    assert "12345.5" in json.dumps(after)
    assert call(balances_api.router, "DELETE", "/api/balances/Primary")[0] == 200
    _, gone = call(balances_api.router, "GET", "/api/balances")
    assert "12345.5" not in json.dumps(gone)


# ---------- the sync, with no Google set up ----------

def test_with_no_google_the_sync_says_so_and_shows_no_secret(home):
    status, state = call(sync_api.router, "GET", "/api/sync/status")
    assert status == 200 and state["state"] == "not_configured" and state["waiting"] > 0
    status, config = call(sync_api.router, "GET", "/api/sync/config")
    assert status == 200 and config["credentials_configured"] is False and config["google_spreadsheet_id"] in ("", None)
    assert "private_key" not in json.dumps(config)
    status, logs = call(sync_api.router, "GET", "/api/sync/logs?limit=5")
    assert status == 200 and isinstance(logs, list)


def test_sync_settings_go_through_and_are_kept_within_limits(home):
    status, out = call(sync_api.router, "POST", "/api/sync/interval", {"seconds": 1})
    assert status == 200 and out["sync_interval_seconds"] == scheduler.MIN_INTERVAL_SECONDS  # never faster than allowed
    assert call(sync_api.router, "GET", "/api/sync/config")[1]["sync_interval_seconds"] == scheduler.MIN_INTERVAL_SECONDS
    assert call(sync_api.router, "POST", "/api/sync/sort_direction", {"descending": False})[1] == {"sheet_sort_descending": False}
    assert call(sync_api.router, "POST", "/api/sync/off", {"off": True})[1] == {"off": True}
    assert call(sync_api.router, "POST", "/api/sync/now")[0] == 409  # off means off
    assert call(sync_api.router, "GET", "/api/sync/status")[1]["off"] is True
    call(sync_api.router, "POST", "/api/sync/off", {"off": False})


def test_a_key_that_isnt_a_service_account_key_is_refused(home):
    status, out = call(sync_api.router, "POST", "/api/sync/credentials", {"credentials_json": json.dumps({"hello": "world"})})
    assert status in (400, 422) and call(sync_api.router, "GET", "/api/sync/config")[1]["credentials_configured"] is False


# ---------- the AI, with a fake model ----------

class FakeModel:
    """Stands in for app/llm/router.py's llm_router: ready or not, and what it answers."""
    def __init__(self, ready=True, answer="", json_answer=None, fails=False):
        self.is_ready, self.answer, self.json_answer, self.fails, self.prompts = ready, answer, json_answer or {}, fails, []

    def ready(self, task):
        return self.is_ready

    def reason(self, task):
        return "No model is set for this."

    def is_loaded(self, task):
        return False

    def warm_up_task(self, task):
        if self.fails:
            raise RuntimeError("out of memory")

    def complete(self, task, prompt, **_):
        self.prompts.append(prompt)
        if self.fails:
            raise RuntimeError("model crashed")
        return self.answer

    def complete_json(self, task, prompt, **_):
        self.prompts.append(prompt)
        if self.fails:
            raise RuntimeError("model crashed")
        return self.json_answer


@pytest.fixture()
def model(monkeypatch):
    def use(**kw):
        fake = FakeModel(**kw)
        monkeypatch.setattr(llm_api, "llm_router", fake)
        return fake
    return use


def test_autocomplete_prefers_what_was_typed_before_and_checks_the_model(home, model):
    fake = model(answer="Zomato dinner with friends")
    out = call(llm_api.router, "POST", "/api/llm/autocomplete", {"text": "Blin"})[1]
    assert out["suggestion"].startswith("Blinkit") and fake.prompts == []  # past descriptions first, no model
    assert call(llm_api.router, "POST", "/api/llm/autocomplete", {"text": "Zomato din"})[1]["suggestion"] == "Zomato dinner with friends"
    model(answer="Something else entirely")
    assert call(llm_api.router, "POST", "/api/llm/autocomplete", {"text": "Zomato din"})[1]["suggestion"] == ""  # must continue the text
    model(fails=True)
    assert call(llm_api.router, "POST", "/api/llm/autocomplete", {"text": "Zomato din"})[1]["suggestion"] == ""
    model(ready=False)
    assert call(llm_api.router, "POST", "/api/llm/autocomplete", {"text": "Zomato din"})[1]["suggestion"] == ""


def test_categorize_uses_history_first_and_only_a_real_category_from_the_model(home, model):
    fake = model(json_answer={"category": "Transport"})
    with db.session_for(f"{PROFILE}.db") as s:
        from app.models import Transaction
        known = s.query(Transaction).first()
        description, category = known.description, known.category.name
    out = call(llm_api.router, "POST", "/api/llm/categorize", {"description": description})[1]
    assert out["category"] == category and fake.prompts == []
    assert call(llm_api.router, "POST", "/api/llm/categorize", {"description": "qwzx unheard of"})[1]["category"] == "Transport"
    model(json_answer={"category": "Made Up Category"})
    assert call(llm_api.router, "POST", "/api/llm/categorize", {"description": "qwzx unheard of"})[1]["category"] == ""
    model(fails=True)
    assert call(llm_api.router, "POST", "/api/llm/categorize", {"description": "qwzx unheard of"})[1]["category"] == ""


def test_the_explanation_gets_the_real_numbers_and_says_when_it_cant(home, model):
    model(ready=False)
    status, out = call(llm_api.router, "GET", "/api/llm/insight?range=all_time")
    assert status == 503 and "No model" in out["detail"]
    fake = model(answer="You spent wisely.")
    status, out = call(llm_api.router, "GET", "/api/llm/insight?range=all_time")
    assert status == 200 and out == {"insight": "You spent wisely.", "range": "all_time"}
    with db.session_for(f"{PROFILE}.db") as s:
        totals = calc.totals(s, None, None)
    assert f"{totals['expenses']:,.0f}" in fake.prompts[0]  # the numbers given, not invented
    model(fails=True)
    assert call(llm_api.router, "GET", "/api/llm/insight?range=all_time")[0] == 503
    far = "range=custom&date_from=1990-01-01&date_to=1990-01-31"
    model(answer="never asked")
    assert "Not enough data" in call(llm_api.router, "GET", f"/api/llm/insight?{far}")[1]["insight"]


def test_model_status_and_warm_up(home, model):
    assert call(llm_api.router, "GET", "/api/llm/model_status/nonsense")[0] == 404
    model(ready=False)
    assert call(llm_api.router, "POST", "/api/llm/warmup/summarize")[0] == 503
    model(fails=True)
    assert call(llm_api.router, "POST", "/api/llm/warmup/summarize")[0] == 503
    model()
    assert call(llm_api.router, "POST", "/api/llm/warmup/summarize")[1] == {"task": "summarize", "loaded": True}
    assert call(llm_api.router, "GET", "/api/llm/model_status/summarize")[1] == {"task": "summarize", "available": True, "loaded": False}
