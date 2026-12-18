"""Everything an account owns, added up across its profiles, each currency on
its own. Reads each
profile's own database; nothing is stored twice, and the open profile isn't
touched."""
from datetime import date as date_type
from typing import Optional

import fastapi
from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from app import currency
from app.account_session import verify_token
from app.api.dashboard import _resolve_range
from app.dashboard import calculations as calc
from app.db import create_empty_db, session_for
from app.models import Transaction
from app.sync import profiles
from app.user_registry import registry

router = APIRouter(prefix="/api/account_view", tags=["account view"])

RECENT = 15


def logged_in_account(account_session: Optional[str] = fastapi.Cookie(default=None)) -> str:
    """A dependency: the account this browser is logged in to."""
    account = verify_token(account_session)
    if not account or not registry.account_exists(account):
        raise HTTPException(403, "Log in to your account first.")
    return account


def _own(account: str) -> list[dict]:
    return sorted(registry.tenants_for_account(account), key=lambda u: u["username"].casefold())


def _merge_trends(trends: list[dict]) -> dict:
    key = {"daily": "day", "weekly": "week_key", "monthly": "period_key", "yearly": "year"}[trends[0]["granularity"]]
    rows: dict[str, dict] = {}
    for row in (r for t in trends for r in t["rows"]):
        into = rows.setdefault(row[key], {key: row[key], "income": 0.0, "expenses": 0.0, "net": 0.0})
        for name in ("income", "expenses", "net"):
            into[name] = round(into[name] + row[name], 2)
    return {"granularity": trends[0]["granularity"], "rows": [rows[k] for k in sorted(rows)]}


def _merge_groups(totals: list[dict]) -> list[dict]:
    """The same group is the same key everywhere (Investments, Savings, ...)."""
    groups: dict[str, dict] = {}
    for g in (g for t in totals for g in t["groups"]):
        into = groups.setdefault(g["key"], {k: g[k] for k in ("key", "name", "color_hex", "counts_as_expense")} | {"total": 0.0})
        into["total"] = round(into["total"] + g["total"], 2)
    return list(groups.values())


def _merge_categories(trees: list[tuple[str, list[dict]]]) -> list[dict]:
    merged: dict[str, dict] = {}
    for profile, tree in trees:
        for node in tree:
            into = merged.setdefault(node["name"].casefold(), {"name": node["name"], "color": node["color"], "value": 0.0, "children": []})
            into["value"] = round(into["value"] + node["value"], 2)
            into["children"] += [{**c, "name": f"{c['name']} ({profile})"} for c in node["children"]]
    for node in merged.values():
        node["children"].sort(key=lambda c: -c["value"])
    return sorted(merged.values(), key=lambda n: -n["value"])


@router.get("")
def account_view(range: str = "this_month", date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
                 account: str = fastapi.Depends(logged_in_account)):
    d_from, d_to = _resolve_range(range, date_from, date_to)
    rows, recent, by_currency = [], [], {}
    for user in _own(account):
        create_empty_db(user["db_file"])  # one saved by an older version may lack newer columns
        with session_for(user["db_file"]) as session:
            used = currency.get(session)
            totals = calc.totals(session, d_from, d_to)
            rows.append({"name": user["username"], "currency": used.code,
                         **{k: totals[k] for k in ("income", "expenses", "net", "savings_rate")}})
            into = by_currency.setdefault(used, {"totals": [], "trends": [], "trees": []})
            into["totals"].append(totals)
            into["trends"].append(calc.trend_for_range(session, range, d_from, d_to))
            into["trees"].append((user["username"], calc.category_drilldown(session, d_from, d_to)))
            stmt = select(Transaction).where(Transaction.deleted_at.is_(None))
            if d_from:
                stmt = stmt.where(Transaction.date >= d_from)
            if d_to:
                stmt = stmt.where(Transaction.date <= d_to)
            recent += [
                {"profile": user["username"], "currency": used.code, "transaction_id": t.transaction_id, "date": t.date,
                 "description": t.description, "amount": t.amount, "transaction_type": t.transaction_type.value,
                 "category": t.category.name}
                for t in session.scalars(stmt.order_by(Transaction.date.desc(), Transaction.id.desc()).limit(RECENT))
            ]
    return {
        "account": account,
        # The one most profiles use first.
        "currencies": [_one_currency(c, parts) for c, parts in
                       sorted(by_currency.items(), key=lambda kv: (-len(kv[1]["totals"]), kv[0].code))],
        "profiles": rows,
        "recent": sorted(recent, key=lambda t: t["date"], reverse=True)[:RECENT],
    }


def _one_currency(used: currency.Currency, parts: dict) -> dict:
    income, expenses = (round(sum(t[k] for t in parts["totals"]), 2) for k in ("income", "expenses"))
    net = round(income - expenses, 2)
    return {
        "currency": used.shown,
        "total": {"income": income, "expenses": expenses, "net": net,
                  "savings_rate": round(net / income, 4) if income else 0.0, "groups": _merge_groups(parts["totals"])},
        "trend": _merge_trends(parts["trends"]),
        "categories": _merge_categories(parts["trees"]),
    }


@router.get("/sync")
def sync_status(account: str = fastapi.Depends(logged_in_account)):
    return profiles.status(_own(account))


@router.post("/sync")
def sync_now(account: str = fastapi.Depends(logged_in_account)):
    """Every profile of this account, the open one included."""
    profiles.sync_all(_own(account))
    return profiles.status(_own(account))
