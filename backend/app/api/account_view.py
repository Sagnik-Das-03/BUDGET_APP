"""An account's profiles next to each other: each one's own figures and trend,
never added together. Reads each profile's own database; nothing is stored
twice, and the open profile isn't touched."""
from datetime import date as date_type, timedelta
from typing import Optional

import fastapi
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import currency
from app.account_session import verify_token
from app.api.dashboard import _resolve_range
from app.dashboard import calculations as calc
from app.db import create_empty_db, session_for
from app.models import Category
from app.sync import profiles
from app.user_registry import registry
from app.utils import period_key_for

router = APIRouter(prefix="/api/account_view", tags=["account view"])

TREND_MONTHS = 12


def logged_in_account(account_session: Optional[str] = fastapi.Cookie(default=None)) -> str:
    """A dependency: the account this browser is logged in to."""
    account = verify_token(account_session)
    if not account or not registry.account_exists(account):
        raise HTTPException(403, "Log in to your account first.")
    return account


def _own(account: str) -> list[dict]:
    return sorted(registry.tenants_for_account(account), key=lambda u: u["username"].casefold())


def _same_days_before(range_: str, start: date_type, today: date_type) -> Optional[tuple[date_type, date_type]]:
    """The previous week, month or year up to the same day, so one that has only
    begun isn't compared with a complete one."""
    if range_ == "this_week":
        return start - timedelta(days=7), today - timedelta(days=7)
    if range_ == "this_month":
        last = start - timedelta(days=1)
        whole = today == calc.period_end(period_key_for(today))
        return last.replace(day=1), last if whole else last.replace(day=min(today.day, last.day))
    if range_ == "this_year":
        day = 28 if (today.month, today.day) == (2, 29) else today.day
        return start.replace(year=start.year - 1), today.replace(year=today.year - 1, day=day)
    return None


def _figures(session: Session, start: Optional[date_type], end: Optional[date_type]) -> dict:
    t = calc.totals(session, start, end)
    return {
        "income": t["income"], "expenses": t["expenses"], "net": t["net"],
        "savings_rate": t["savings_rate"] if t["income"] else None,
        # Money that is still yours: Investments, Savings, and the like.
        "groups": [{k: g[k] for k in ("key", "name", "total")} for g in t["groups"] if not g["counts_as_expense"]],
    }


def _top_category(session: Session, start: Optional[date_type], end: Optional[date_type]) -> Optional[dict]:
    """What most was spent on; an investment isn't spending."""
    spending = {c.name for c in session.scalars(select(Category)) if c.counts_as_expense}
    return next(({"name": c["category"], "total": c["total"]} for c in calc.by_category(session, start, end)
                 if c["category"] in spending), None)


def _months(first: str, last: str) -> list[str]:
    out = [first]
    while out[-1] < last:
        out.append(period_key_for(calc.period_end(out[-1]) + timedelta(days=1)))
    return out


def _trend(by_profile: dict[str, dict[str, dict]], range_: str, today: date_type) -> dict:
    """Month by month whatever the range: with one salary a month, the share
    saved in a single day or week says nothing. A profile has no value (None)
    before its first transaction, nor a share saved without income."""
    now = period_key_for(today)
    started = {name: min(rows) for name, rows in by_profile.items() if rows}
    first = min([now, *started.values()])
    if range_ != "all_time":
        since = f"{today.year}-01" if range_ == "this_year" else f"{today.year - 1}-{today.month:02d}"
        first = max(first, since)
    months = _months(first, now)
    if range_ != "all_time":
        months = months[-TREND_MONTHS:]
    series = []
    for name, rows in by_profile.items():
        points = [rows.get(m) or (_EMPTY if name in started and m > started[name] else None) for m in months]
        series.append({
            "profile": name,
            **{k: [p[k] if p else None for p in points] for k in ("income", "expenses", "net")},
            "savings_rate": [round(p["net"] / p["income"], 4) if p and p["income"] else None for p in points],
        })
    return {"months": months, "series": series}


_EMPTY = {"income": 0.0, "expenses": 0.0, "net": 0.0}


@router.get("")
def account_view(range: str = "this_month", account: str = fastapi.Depends(logged_in_account)):
    today = date_type.today()
    start, end = _resolve_range(range, None, None)
    before = _same_days_before(range, start, today) if start else None
    rows, by_month = [], {}
    for user in _own(account):
        create_empty_db(user["db_file"])  # one saved by an older version may lack newer columns
        with session_for(user["db_file"]) as session:
            rows.append({
                "name": user["username"], "currency": currency.get(session).shown,
                **_figures(session, start, end),
                "top_category": _top_category(session, start, end),
                "before": _figures(session, *before) if before else None,
            })
            by_month[user["username"]] = {m["period_key"]: m for m in calc.monthly_trend(session)}
    return {"account": account, "profiles": rows, "trend": _trend(by_month, range, today)}


@router.get("/sync")
def sync_status(account: str = fastapi.Depends(logged_in_account)):
    return profiles.status(_own(account))


@router.post("/sync")
def sync_now(account: str = fastapi.Depends(logged_in_account)):
    """Every profile of this account, the open one included."""
    profiles.sync_all(_own(account))
    return profiles.status(_own(account))
