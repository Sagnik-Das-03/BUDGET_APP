"""A change to a transaction asked for on the phone: an edit (category,
description, amount, date) or a delete. It travels in the queue like a quick
add entry, the same three ways (Wi-Fi, a file, the inbox Sheet), and the
desktop always asks before it applies one.

It rides as the entry's `transaction`, holding only {"change": {...}}. A
desktop from before changes existed reads that as a transaction with nothing
in it and declines it, so it can never be added as a new one.

    {"kind": "edit", "transaction_id": "TXN-2026-000123",
     "before": {date, description, amount, category},   what the phone saw
     "after":  {date, description, amount, category}}   what it should be
    {"kind": "delete", "transaction_id": ..., "before": {...}}

`before` lets the desktop tell when the row was changed there since the
phone's last refresh: it then shows both, and the person chooses. Splits and
transfers are left to the desktop."""
from datetime import date as date_type
from typing import Optional

from sqlalchemy.orm import Session

from app.models import Transaction
from app.money import splits, transfers
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

FIELDS = ("date", "description", "amount", "category")
KINDS = ("edit", "delete")


class ChangeError(Exception):
    """Why a change can't be made, in words for the person."""


def of(transaction) -> Optional[dict]:
    """The change in a queued entry's transaction, if it is one."""
    return transaction.get("change") if isinstance(transaction, dict) and isinstance(transaction.get("change"), dict) else None


def fields(txn: Transaction) -> dict:
    """What a change can touch, as it is now."""
    return {"date": txn.date.isoformat(), "description": txn.description, "amount": round(txn.amount, 2),
            "category": txn.category.name}


def _clean_fields(raw) -> Optional[dict]:
    if not isinstance(raw, dict):
        return None
    try:
        day = date_type.fromisoformat(str(raw["date"]))
        description = str(raw["description"]).strip()
        amount = round(float(raw["amount"]), 2)
        category = str(raw["category"]).strip()
    except (KeyError, TypeError, ValueError):
        return None
    if not (0 < len(description) <= 255 and 0 < amount < 1e12 and 0 < len(category) <= 64):
        return None
    return {"date": day.isoformat(), "description": description, "amount": amount, "category": category}


def checked(raw) -> Optional[dict]:
    """What the phone sent, held to the rules, or None (it is then declined)."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        return None
    tid = raw.get("transaction_id")
    before = _clean_fields(raw.get("before"))
    if not isinstance(tid, str) or not 0 < len(tid) <= 64 or before is None:
        return None
    out = {"kind": raw["kind"], "transaction_id": tid, "before": before}
    if raw["kind"] == "edit":
        after = _clean_fields(raw.get("after"))
        if after is None or after == before:
            return None
        out["after"] = after
    return out


def row(session: Session, transaction_id: str) -> Transaction:
    """The row a change is for, or ChangeError when it can't be changed."""
    txn = TransactionRepository(session).get_by_transaction_id(transaction_id)
    if txn is None or txn.deleted_at is not None:
        raise ChangeError("It isn't there any more.")
    if transfers.link_of(session, txn.transaction_id) is not None:
        raise ChangeError("It's a transfer: change it on the desktop.")
    if splits.info(session, [txn.transaction_id]):
        raise ChangeError("It's part of a split: change it on the desktop.")
    return txn


def now(session: Session, change: dict) -> tuple[Optional[dict], str]:
    """The row as it is here, when it differs from what the phone saw, and why
    it can't be changed ("" when it can)."""
    try:
        current = fields(row(session, change["transaction_id"]))
    except ChangeError as e:
        return None, str(e)
    return (current if current != change["before"] else None), ""


def apply(session: Session, change: dict) -> None:
    """Makes the change and commits. ChangeError when it can't be made."""
    txn = row(session, change["transaction_id"])
    repo = TransactionRepository(session)
    if change["kind"] == "delete":
        repo.soft_delete(txn.transaction_id)
    else:
        after = change["after"]
        existing = CategoryRepository(session).get_by_name(after["category"])
        if existing is not None and existing.is_transfer:
            raise ChangeError("A transfer is made on the desktop (Mark as transfer), not by its category.")
        repo.update(txn.transaction_id, date=date_type.fromisoformat(after["date"]), description=after["description"],
                    amount=after["amount"], category=CategoryRepository(session).add(after["category"]))
    session.commit()


def landed(session: Session, change: dict) -> bool:
    """Whether the profile already shows the change (the phone's copy, after a refresh)."""
    txn = TransactionRepository(session).get_by_transaction_id(change["transaction_id"])
    if change["kind"] == "delete":
        return txn is None or txn.deleted_at is not None
    return txn is not None and txn.deleted_at is None and fields(txn) == change["after"]
