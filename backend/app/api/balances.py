"""What each account holds, from a balance you typed in (app/money/balances.py)."""
from datetime import date as date_type

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.money import balances

router = APIRouter(prefix="/api/balances", tags=["balances"])


class BalanceIn(BaseModel):
    account: str = Field(min_length=1, max_length=64)
    date: date_type
    balance: float = Field(ge=-1e12, le=1e12)  # a credit card or overdraft can be below zero


@router.get("")
def overview(session: Session = Depends(get_session)):
    """Each tracked account now and at each month's end; none until a balance is typed in."""
    return balances.overview(session)


@router.post("")
def record(payload: BalanceIn, session: Session = Depends(get_session)):
    """What the bank says on a day, and how far the app's own figure was from it."""
    try:
        out = balances.record(session, payload.account, payload.date, payload.balance)
    except balances.BalanceError as e:
        raise HTTPException(e.status, str(e))
    session.commit()
    return out


@router.delete("/{account}")
def clear(account: str, session: Session = Depends(get_session)):
    """Stops tracking this account's balance."""
    try:
        removed = balances.clear(session, account)
    except balances.BalanceError as e:
        raise HTTPException(e.status, str(e))
    session.commit()
    return {"removed": removed}
