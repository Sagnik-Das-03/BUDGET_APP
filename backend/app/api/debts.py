"""Money owed: loans and cards, for net worth (app/money/networth.py)."""
from datetime import date as date_type
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.money import networth

router = APIRouter(prefix="/api/debts", tags=["debts"])


class DebtIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    date: date_type
    owed: float = Field(ge=0, le=1e12)
    category: Optional[str] = Field(default=None, max_length=64)  # its EMI or bill payments


@router.get("")
def list_debts(session: Session = Depends(get_session)):
    return networth.debts(session)


@router.post("")
def save(payload: DebtIn, session: Session = Depends(get_session)):
    """A loan or card with what was owed on a day; a new name adds one."""
    try:
        out = networth.save(session, payload.name.strip(), payload.date, payload.owed, payload.category)
    except networth.DebtError as e:
        raise HTTPException(e.status, str(e)) from None
    session.commit()
    return out


@router.delete("/{name}")
def remove(name: str, session: Session = Depends(get_session)):
    try:
        networth.remove(session, name)
    except networth.DebtError as e:
        raise HTTPException(e.status, str(e)) from None
    session.commit()
    return {"removed": name}
