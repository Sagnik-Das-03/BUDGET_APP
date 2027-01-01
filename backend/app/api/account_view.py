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

from app.money import balances, currency, networth, transfers
from app.security.account_session import verify_token
from app.dashboard import account_check, calculations as calc, ranges
from app.core import profile_cache
from app.core.db import session_for
from app.models import Category
from app.sync import profiles
from app.security.user_registry import registry
from app.security import keys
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
    k = calc.kept(f["income"], f["expenses"], f["moved_in"], f["moved_out"])
    return {**f, "net": k["net"], "savings_rate": k["savings_rate"] if f["income"] + f["moved_in"] else None}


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
        out.append(period_key_for(ranges.period_end(out[-1]) + timedelta(days=1)))
    return out


def _trend(by_profile: dict[str, dict[str, dict]], range_: str, today: date_type) -> dict:
    """Month by month whatever the range: with one salary a month, the share
    saved in a single day or week says nothing. A profile has no value (None)
    before its first transaction, nor a share saved when nothing came in."""
    now = period_key_for(today)
    started = {name: min(rows) for name, rows in by_profile.items() if rows}
    first = min([now, *started.values()])
    if range_ != "all_time":
        year_start = {"this_year": ranges.range_this_year, "this_fy": ranges.range_this_fy}.get(range_)
        since = period_key_for(year_start(today)[0]) if year_start else f"{today.year - 1}-{today.month:02d}"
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
    start, end = ranges.resolve_range(range, None, None)
    before = ranges.same_days_before(range, start, today) if start else None
    rows, by_month, moved = [], {}, []
    own = {u["username"] for u in _own(account)}

    def work_out(user: dict) -> dict:
        with session_for(user["db_file"]) as session:
            shown = currency.get(session).shown
            return {
                "row": {
                    "currency": shown,
                    **_figures(session, start, end),
                    "top_category": _top_category(session, start, end),
                    "before": _figures(session, *before) if before else None,
                    # What its tracked accounts hold now; None when none is (it records only some of its money).
                    "balance": balances.total_now(session),
                    # Bank plus what was put into investments, less what's owed; None without a tracked bank account.
                    "net_worth": networth.worth_on(session, today),
                },
                "by_month": _by_month(session),
                "moved": [{**f, "currency": shown} for f in transfers.flows(session, user["username"], start, end) if f["to"] in own],
            }

    for user in _own(account):
        # Kept until the profile's file changes (app/core/profile_cache.py); names, colours and tags are read fresh.
        part = profile_cache.kept(user["db_file"], ("view", user["username"], range, tuple(sorted(own))), lambda: work_out(user))
        rows.append({"name": user["username"], "tags": user.get("tags", []), "color_slot": user.get("color_slot"),
                     "color": user.get("color"), **part["row"]})
        by_month[user["username"]] = part["by_month"]
        moved += part["moved"]
    trend = _trend(by_month, range, today)
    # Net worth at each month's end, in the same months as the chart; a second
    # look at each profile, since the months are known only once all are read.
    worth = {}
    for user in _own(account):
        def months_worth(db_file: str = user["db_file"]) -> list:
            with session_for(db_file) as session:
                return networth.on_months(session, trend["months"], today)
        worth[user["username"]] = profile_cache.kept(user["db_file"], ("worth", tuple(trend["months"])), months_worth)
    for s in trend["series"]:
        s["net_worth"] = worth.get(s["profile"], [None] * len(trend["months"]))
    return {"account": account, "profiles": rows, "trend": trend,
            "transfers": sorted(moved, key=lambda f: -f["total"])}


class ColorIn(BaseModel):
    profile: str
    color: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")  # None: automatic


@router.put("/color")
def set_color(payload: ColorIn, account: str = fastapi.Depends(logged_in_account)):
    """One of the account's own profiles takes its colour (Settings > My
    profiles). Kept in the profile list, and in its backup on Sheets."""
    if payload.profile not in {u["username"] for u in _own(account)}:
        raise HTTPException(404, "Not one of this account's profiles.")
    registry.set_color(payload.profile, payload.color)
    return {"profile": payload.profile, "color": payload.color.upper() if payload.color else None}


@router.get("/sync")
def sync_status(account: str = fastapi.Depends(logged_in_account)):
    return profiles.status(_own(account))


@router.get("/attention")
def attention(account: str = fastapi.Depends(logged_in_account)):
    """What needs a look, profile by profile (dashboard/account_check.py), with
    each one's sync and the phone entries waiting for the whole account."""
    from app.phone_link import inbox
    today = date_type.today()
    synced = {s["name"]: s for s in profiles.status(_own(account))}
    rows = []
    for user in _own(account):
        def check(db_file: str = user["db_file"]) -> dict:
            with session_for(db_file) as session:
                return account_check.for_profile(session, today)
        found = profile_cache.kept(user["db_file"], ("attention",), check)
        sync = synced.get(user["username"], {})
        rows.append({"name": user["username"], **found, "waiting": sync.get("waiting", 0), "sync_state": sync.get("state"),
                     "sync_error": sync.get("error") or "", "synced_at": sync.get("synced_at")})
    return {"profiles": rows, "phone_waiting": inbox.waiting_count(account),
            "soon_days": account_check.SOON_DAYS, "stale_days": account_check.STALE_DAYS}


class ProfileIn(BaseModel):
    profile: str


@router.get("/trash")
def trashed_profiles(account: str = fastapi.Depends(logged_in_account)):
    """The account's profiles in the trash, newest first (Account settings)."""
    out = [{"name": u["username"], "trashed_at": u["trashed_at"]}
           for u in registry.tenants_for_account(account, include_trashed=True) if u.get("trashed_at")]
    return sorted(out, key=lambda r: r["trashed_at"], reverse=True)


@router.post("/trash")
def trash_profile(payload: ProfileIn, account: str = fastapi.Depends(logged_in_account)):
    """Hides one of the account's profiles everywhere, keeping its file. Not
    the one open in this tab, nor the one open on this computer."""
    if payload.profile not in {u["username"] for u in _own(account)}:
        raise HTTPException(404, "Not one of this account's profiles.")
    if payload.profile in (registry.get_active(), registry.stored_active()):
        raise HTTPException(409, f"{payload.profile} is open: switch to another profile first.")
    registry.trash_user(payload.profile)
    return trashed_profiles(account)


@router.post("/restore")
def restore_profile(payload: ProfileIn, account: str = fastapi.Depends(logged_in_account)):
    if payload.profile not in {r["name"] for r in trashed_profiles(account)}:
        raise HTTPException(404, "Not in this account's trash.")
    registry.restore_user(payload.profile)
    keys.apply_account_keys(account)  # a key set or changed while it was away
    return trashed_profiles(account)


@router.post("/sync")
def sync_now(account: str = fastapi.Depends(logged_in_account)):
    """Every profile of this account, the open one included."""
    profiles.sync_all(_own(account))
    return profiles.status(_own(account))
