"""What repeats every month, or every three or twelve (app/dashboard/recurring.py), and the user's say in it."""
import re
from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.dashboard import recurring
from app.money import renames
from app.core.db import get_session
from app.models import Transaction

router = APIRouter(prefix="/api/recurring", tags=["recurring"])

# "Rent (09/12/26)" or "Rent (09-12-2026)": the date at the end of a description.
_DATED = re.compile(r"\((\d{1,2})([/.-])(\d{1,2})\2(\d{2}|\d{4})\)\s*$")


def dated_today(description: str, today: date_type) -> str:
    """The description with the date at its end, if it has one, made today's,
    written the same way (day first, same separator, same year length)."""
    m = _DATED.search(description)
    if not m:
        return description
    sep, year = m.group(2), str(today.year) if len(m.group(4)) == 4 else f"{today.year % 100:02d}"
    return f"{description[:m.start()]}({today.day:02d}{sep}{today.month:02d}{sep}{year})"


class AddIn(BaseModel):
    key: str = Field(min_length=1, max_length=600)


class IgnoreIn(BaseModel):
    key: str = Field(min_length=1, max_length=600)
    ignored: bool = True


def _out(s: recurring.Series) -> dict:
    return {
        "key": s.key, "kind": s.last.kind, "name": s.name, "category": s.last.category,
        "amount": round(s.amount, 2), "was": s.was, "day": s.day, "status": s.status,
        "last_date": s.last.date, "months": len({e.month for e in s.entries}),
    }


def _occasional_out(o: recurring.Occasional) -> dict:
    return {
        "key": o.key, "kind": o.last.kind, "name": o.name, "category": o.last.category, "amount": o.amount,
        "every": o.every, "next_date": o.next_date, "status": o.status, "last_date": o.last.date, "times": len(o.entries),
    }


def _all(session: Session) -> tuple[list[dict], list[dict]]:
    today = date_type.today()
    monthly = [_out(s) for s in recurring.find(recurring.load(session), today)]
    occasional = [_occasional_out(o) for o in recurring.find_occasional(
        recurring.load(session, recurring.OCCASIONAL_MONTHS), today)]
    return monthly, occasional


@router.get("")
def list_recurring(session: Session = Depends(get_session)):
    skip = set(recurring.ignored(session))
    monthly, occasional = _all(session)
    return {"items": [s for s in monthly if s["key"] not in skip],
            "occasional": [o for o in occasional if o["key"] not in skip],
            "ignored": [s for s in monthly + occasional if s["key"] in skip]}


@router.post("/add")
def add_payment(payload: AddIn, session: Session = Depends(get_session)):
    """One tap for an expected bill: a copy of its last payment (same
    description, type, category and account), dated today, for its usual amount."""
    from app.repositories.transactions import TransactionRepository
    from app.api.transactions import _to_out

    today = date_type.today()
    found = [s for s in recurring.find(recurring.load(session), today) if s.key == payload.key] \
        or [o for o in recurring.find_occasional(recurring.load(session, recurring.OCCASIONAL_MONTHS), today)
            if o.key == payload.key]
    if not found or payload.key in set(recurring.ignored(session)):
        raise HTTPException(404, "That payment is no longer in the list.")
    item = found[0]
    if item.status == "paid":
        raise HTTPException(409, f"{item.name} is already paid for this time.")
    last = session.get(Transaction, item.last.id)
    if last is None or last.deleted_at is not None:
        raise HTTPException(404, "Its last payment is gone, so add this one by hand.")
    txn = TransactionRepository(session).create(
        date=today, description=renames.apply(session, dated_today(last.description, today)), amount=round(item.amount, 2), transaction_type=last.transaction_type,
        category=last.category, account=last.account, notes=None,
    )
    session.commit()
    return _to_out(txn)


@router.post("/ignore")
def ignore(payload: IgnoreIn, session: Session = Depends(get_session)):
    """"This doesn't repeat", or taking that back."""
    keys = set(recurring.ignored(session))
    if payload.ignored:
        if payload.key not in {s["key"] for group in _all(session) for s in group}:
            raise HTTPException(404, "That payment is no longer in the list.")
        keys.add(payload.key)
    else:
        keys.discard(payload.key)
    recurring.set_ignored(session, keys)
    session.commit()
    return list_recurring(session)
