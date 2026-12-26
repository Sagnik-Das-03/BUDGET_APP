"""What repeats every month, or every three or twelve (app/dashboard/recurring.py), and the user's say in it."""
from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.dashboard import recurring
from app.core.db import get_session

router = APIRouter(prefix="/api/recurring", tags=["recurring"])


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
