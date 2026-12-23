"""An account's profiles next to each other: each one's own figures and trend,
never added together. Reads each profile's own database; nothing is stored
twice, and the open profile isn't touched."""
from datetime import date as date_type, timedelta
from typing import Optional

import fastapi
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.money import balances, currency, transfers
from app.security.account_session import verify_token
from app.dashboard import calculations as calc
from app.core.db import session_for
from app.models import Category
from app.sync import profiles
from app.security.user_registry import registry
from app.core.utils import period_key_for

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


def _counted(f: dict) -> dict:
    """Money moved from and to the account's other profiles is neither income
    nor spending, but it did arrive or leave (as "Left" on the Dashboard):
    net is what this profile kept, and the share saved is of all that came in."""
    came_in = f["income"] + f["moved_in"]
    net = round(f["income"] - f["expenses"] + f["moved_in"] - f["moved_out"], 2)
    return {**f, "net": net, "savings_rate": round(net / came_in, 4) if came_in else None}


def _figures(session: Session, start: Optional[date_type], end: Optional[date_type]) -> dict:
    t = calc.totals(session, start, end)
    return {
        **_counted({k: t[k] for k in ("income", "expenses", "moved_in", "moved_out")}),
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
    before its first transaction, nor a share saved when nothing came in."""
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
            **{k: [p[k] if p else None for p in points] for k in ("income", "expenses", "net", "savings_rate")},
        })
    return {"months": months, "series": series}


def _by_month(session: Session) -> dict[str, dict]:
    """Each month with anything in it, moved money included: a month with
    only a transfer in still has a share saved."""
    flows = {m["period_key"]: m for m in calc.monthly_trend(session)}
    moved = calc.moved_by_month(session)
    return {m: _counted({
        "income": flows.get(m, _EMPTY)["income"], "expenses": flows.get(m, _EMPTY)["expenses"],
        **moved.get(m, {"moved_in": 0.0, "moved_out": 0.0}),
    }) for m in sorted({*flows, *moved})}


_EMPTY = _counted({"income": 0.0, "expenses": 0.0, "moved_in": 0.0, "moved_out": 0.0})


@router.get("")
def account_view(range: str = "this_month", account: str = fastapi.Depends(logged_in_account)):
    today = date_type.today()
    start, end = calc.resolve_range(range, None, None)
    before = calc.same_days_before(range, start, today) if start else None
    rows, by_month, moved = [], {}, []
    own = {u["username"] for u in _own(account)}
    for user in _own(account):
        with session_for(user["db_file"]) as session:
            rows.append({
                "name": user["username"], "tags": user.get("tags", []), "color_slot": user.get("color_slot"),
                "currency": currency.get(session).shown,
                **_figures(session, start, end),
                "top_category": _top_category(session, start, end),
                "before": _figures(session, *before) if before else None,
                # What its tracked accounts hold now; None when none is (it records only some of its money).
                "balance": balances.total_now(session),
            })
            by_month[user["username"]] = _by_month(session)
            shown = currency.get(session).shown
            moved += [{**f, "currency": shown} for f in transfers.flows(session, user["username"], start, end) if f["to"] in own]
    return {"account": account, "profiles": rows, "trend": _trend(by_month, range, today),
            "transfers": sorted(moved, key=lambda f: -f["total"])}


COLOR_SLOTS = 8  # frontend/src/lib/profileColors.ts: the checked palette's length


class ColorIn(BaseModel):
    profile: str
    slot: Optional[int] = Field(default=None, ge=0, lt=COLOR_SLOTS)


@router.put("/color")
def set_color(payload: ColorIn, account: str = fastapi.Depends(logged_in_account)):
    """One of the account's own profiles takes a colour. A colour another of
    them wears is swapped, so no two look alike."""
    own = {u["username"]: u for u in _own(account)}
    if payload.profile not in own:
        raise HTTPException(404, "Not one of this account's profiles.")
    changes: dict[str, Optional[int]] = {payload.profile: payload.slot}
    if payload.slot is not None:
        for name, u in own.items():
            if name != payload.profile and u.get("color_slot") == payload.slot:
                changes[name] = own[payload.profile].get("color_slot")
    registry.set_color_slots(changes)
    return {"changed": sorted(changes)}


@router.get("/sync")
def sync_status(account: str = fastapi.Depends(logged_in_account)):
    return profiles.status(_own(account))


@router.post("/sync")
def sync_now(account: str = fastapi.Depends(logged_in_account)):
    """Every profile of this account, the open one included."""
    profiles.sync_all(_own(account))
    return profiles.status(_own(account))
