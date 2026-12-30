"""Yearly set-aside funds (app/money/yearly.py), on the Recurring page."""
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
