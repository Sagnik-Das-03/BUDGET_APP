"""Marking money moved between two of an account's profiles (app/money/transfers.py)."""
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.core.pydantic_compat import list_field
from sqlalchemy.orm import Session

from app.core.db import get_session
from app.money import transfers
from app.security.user_registry import registry

router = APIRouter(prefix="/api/transfers", tags=["transfers"])


class MarkIn(BaseModel):
    transaction_id: str = Field(min_length=1, max_length=32)
    other_profile: str = Field(min_length=1, max_length=64)
    other_transaction_id: Optional[str] = Field(default=None, max_length=32)
    create: bool = False  # make the other side in other_profile


class DismissIn(BaseModel):
    transaction_id: str = Field(min_length=1, max_length=32)
    other_profile: str = Field(min_length=1, max_length=64)
    other_transaction_id: str = Field(min_length=1, max_length=32)


def _profile() -> str:
    profile = registry.get_active()
    if not profile:
        raise HTTPException(403, "Open one of your profiles first.")
    return profile


def _run(fn, *args, **kwargs):
    try:
        return fn(*args, **kwargs)
    except transfers.TransferError as e:
        raise HTTPException(e.status, e.message)


@router.get("/suggestions")
def suggestions(session: Session = Depends(get_session)):
    return {"items": transfers.suggestions(session, _profile())}


class AmongIn(BaseModel):
    transaction_ids: list[str] = list_field(max_len=transfers.MAX_IMPORTED)


@router.post("/suggestions")
def suggestions_among(payload: AmongIn, session: Session = Depends(get_session)):
    """Transfers among the rows an import just added, whatever their dates."""
    return {"items": transfers.suggestions(session, _profile(), among=payload.transaction_ids)}


@router.get("/candidates/{transaction_id}")
def candidates(transaction_id: str, session: Session = Depends(get_session)):
    return _run(transfers.candidates, session, _profile(), transaction_id)


@router.post("")
def mark(payload: MarkIn, session: Session = Depends(get_session)):
    if not payload.create and not payload.other_transaction_id:
        raise HTTPException(400, "Pick the other side, or ask for it to be created.")
    return _run(transfers.mark, session, _profile(), payload.transaction_id, payload.other_profile,
                payload.other_transaction_id, payload.create)


@router.delete("/{transaction_id}")
def unmark(transaction_id: str, session: Session = Depends(get_session)):
    # What the other side was, so that the app can offer to undo it.
    return _run(transfers.unmark, session, _profile(), transaction_id)


@router.post("/dismiss")
def dismiss(payload: DismissIn, session: Session = Depends(get_session)):
    _run(transfers.dismiss, session, _profile(), payload.transaction_id, payload.other_profile, payload.other_transaction_id)
    return {"ok": True}
