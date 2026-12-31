"""Yearly set-aside funds (app/money/yearly.py), on the Recurring page, and
save-up targets, on the Dashboard."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.money import yearly

router = APIRouter(prefix="/api/yearly", tags=["yearly"])


class AddIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    amount: float = Field(gt=0, le=1e9, allow_inf_nan=False)
    month: int = Field(ge=1, le=12)
    day: int = Field(default=1, ge=1, le=31)


class TargetIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    amount: float = Field(gt=0, le=1e9, allow_inf_nan=False)
    due: date  # the month it's needed by (its day is not used)


@router.get("/targets")
def list_targets(session: Session = Depends(get_session)):
    """Save-up targets: each one's month share and how far along it should be by now."""
    found = yearly.targets(session)
    return {"targets": [f.out() for f in found], "monthly": round(sum(f.monthly for f in found), 2)}


@router.post("/targets")
def add_target(payload: TargetIn, session: Session = Depends(get_session)):
    """Something to save up for by a month: a laptop by June."""
    try:
        yearly.add_target(session, payload.name.strip(), payload.amount, payload.due)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    session.commit()
    return list_targets(session)


@router.delete("/targets/{item_id}")
def remove_target(item_id: str, session: Session = Depends(get_session)):
    """Removes a save-up target."""
    if not yearly.remove_target(session, item_id):
        raise HTTPException(404, "That target is already gone.")
    session.commit()
    return list_targets(session)


@router.get("")
def list_funds(session: Session = Depends(get_session)):
    """Each yearly payment as a fund: what to set aside a month, and the total a month."""
    funds = yearly.funds(session)
    return {"funds": [f.out() for f in funds], "monthly": round(sum(f.monthly for f in funds), 2)}


@router.post("")
def add_cost(payload: AddIn, session: Session = Depends(get_session)):
    """Adds a yearly payment by hand: its name, amount and the day it is due."""
    yearly.add(session, payload.name.strip(), payload.amount, payload.month, payload.day)
    session.commit()
    return list_funds(session)


@router.delete("/{item_id}")
def remove_cost(item_id: str, session: Session = Depends(get_session)):
    """Removes a yearly payment added by hand."""
    if not yearly.remove(session, item_id):
        raise HTTPException(404, "That yearly cost is already gone.")
    session.commit()
    return list_funds(session)
