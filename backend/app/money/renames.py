"""Bulk rename: rows ticked on the Transactions page get one new name, and
with `remember`, so do later rows with any of their old names - typed in,
imported, accepted from the phone or added from Recurring. Rows coming in
from the Google Sheet keep what was typed there."""
import re
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dashboard.recurring import _MONTHS
from app.models import RenameRule
from app.repositories.transactions import TransactionRepository

# Fewer letters than this left once numbers are taken out ("UPI/1234/5678"
# leaves "upi"): too little to tell one payment from another, so no rule is
# made from it.
MIN_MATCH = 4


_WORDS = re.compile(r"[a-z0-9&+]+")
_MONTH = re.compile(rf"^(?:{_MONTHS})$")


def match_of(description: str) -> Optional[str]:
    """Its words, without the ones that change each time: any with a digit
    (reference numbers, dates) and month names. Split at every dash and
    slash first: banks write "UPI-SWIGGY-12345-PAYMENT" as one word."""
    words = [w for w in _WORDS.findall((description or "").lower()) if not any(c.isdigit() for c in w) and not _MONTH.match(w)]
    key = " ".join(words)
    return key if len(key.replace(" ", "")) >= MIN_MATCH else None


def rules(session: Session) -> dict[str, str]:
    """match -> new name, to rename many rows with one lookup."""
    return dict(session.execute(select(RenameRule.match, RenameRule.description)).all())


def apply(session: Session, description: str, known: Optional[dict[str, str]] = None) -> str:
    """The name a new row gets: its rule's, or the one it came with."""
    key = match_of(description)
    if key is None:
        return description
    return (known if known is not None else rules(session)).get(key, description)


def rename(session: Session, transaction_ids: Iterable[str], description: str, remember: bool) -> dict:
    """Gives these rows `description`; with `remember`, rules for their old
    names. `rules`: the ones made now, for Undo. Commits nothing: the caller does."""
    repo = TransactionRepository(session)
    renamed, remembered, olds, made = 0, 0, {}, []
    for tid in dict.fromkeys(transaction_ids):
        txn = repo.get_by_transaction_id(tid)
        if txn is None or txn.deleted_at is not None:
            continue
        olds.setdefault(match_of(txn.description), txn.description)
        if txn.description != description:
            repo.update(tid, description=description)
            renamed += 1
    if remember:
        new_key = match_of(description)
        for key, example in olds.items():
            if key is None or key == new_key:
                continue
            rule = session.scalar(select(RenameRule).where(RenameRule.match == key))
            if rule is None:
                rule = RenameRule(match=key, example=example, description=description)
                session.add(rule)
                made.append(rule)
            else:
                rule.description = description
            remembered += 1
        # A rule that gave one of the old names now gives the new one.
        for rule in session.scalars(select(RenameRule)):
            if rule.description != description and match_of(rule.description) in olds:
                rule.description = description
        session.flush()
    return {"renamed": renamed, "remembered": remembered, "rules": [r.id for r in made]}


def listed(session: Session) -> list[dict]:
    return [{"id": r.id, "example": r.example, "description": r.description}
            for r in session.scalars(select(RenameRule).order_by(RenameRule.description, RenameRule.example))]


def forget(session: Session, rule_id: int) -> bool:
    rule = session.get(RenameRule, rule_id)
    if rule is None:
        return False
    session.delete(rule)
    session.flush()
    return True
