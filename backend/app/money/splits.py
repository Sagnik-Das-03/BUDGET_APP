"""Split one transaction into parts, each with its own category: one bill of
₹1,200 as ₹900 Groceries and ₹300 Household, say.

The original row becomes the first part and the other parts are new rows with
the same date, description, account and type, so every total, the Sheet and
the phone count them like any other rows. A SplitLink per part remembers the
original amount and category, which Unsplit puts back.

A part that is deleted keeps its link, so Undo or the Trash brings it back
into the split; it just isn't counted while it is deleted."""
from typing import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SplitLink, Transaction
from app.money import transfers
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

MAX_PARTS = 10


class SplitError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def link_of(session: Session, transaction_id: str) -> SplitLink | None:
    return session.scalar(select(SplitLink).where(SplitLink.transaction_id == transaction_id))


def _group(session: Session, split_of: str) -> list[SplitLink]:
    return list(session.scalars(select(SplitLink).where(SplitLink.split_of == split_of).order_by(SplitLink.id)))


def _active(session: Session, links: list[SplitLink]) -> list[Transaction]:
    repo = TransactionRepository(session)
    rows = [repo.get_by_transaction_id(l.transaction_id) for l in links]
    return [t for t in rows if t is not None and t.deleted_at is None]


def split(session: Session, transaction_id: str, parts: list[tuple[str, float]]) -> list[Transaction]:
    """`parts`: (category, amount) in order; they must add up to the amount."""
    repo, cats = TransactionRepository(session), CategoryRepository(session)
    txn = repo.get_by_transaction_id(transaction_id)
    if txn is None or txn.deleted_at is not None:
        raise SplitError(404, "Transaction not found.")
    if link_of(session, transaction_id) is not None:
        raise SplitError(409, "This is already part of a split: choose Unsplit first.")
    if transfers.link_of(session, transaction_id) is not None:
        raise SplitError(409, "This is a transfer: choose Not a transfer first to split it.")
    parts = [(c, round(float(a), 2)) for c, a in parts]  # to the paisa, as they are kept
    if not 2 <= len(parts) <= MAX_PARTS:
        raise SplitError(400, f"Split it into 2 to {MAX_PARTS} parts.")
    if any(amount <= 0 for _c, amount in parts) or any(not c.strip() for c, _a in parts):
        raise SplitError(400, "Each part needs a category and an amount above zero.")
    total = round(sum(a for _c, a in parts), 2)
    if abs(total - txn.amount) >= 0.005:
        raise SplitError(400, f"The parts add up to {total:.2f}, not {txn.amount:.2f}.")
    if any((c := cats.get_by_name(name.strip())) is not None and c.is_transfer for name, _a in parts):
        raise SplitError(400, "A part can't be a Transfer: mark the whole row as a transfer instead.")

    original_amount, original_category = txn.amount, txn.category.name
    (first_cat, first_amount), rest = parts[0], parts[1:]
    repo.update(transaction_id, amount=first_amount, category=cats.add(first_cat.strip()))
    made = [txn]
    for name, amount in rest:
        made.append(repo.create(
            date=txn.date, description=txn.description, amount=amount, transaction_type=txn.transaction_type,
            category=cats.add(name.strip()), account=txn.account, notes=txn.notes,
        ))
    session.flush()
    for t in made:
        session.add(SplitLink(transaction_id=t.transaction_id, split_of=transaction_id,
                              original_amount=original_amount, original_category=original_category))
    session.flush()
    return made


def unsplit(session: Session, transaction_id: str) -> dict:
    """Puts the original row back as it was and sends the other parts to the
    Trash. Returns the parts it had, so Undo can split it again."""
    link = link_of(session, transaction_id)
    if link is None:
        raise SplitError(404, "This isn't part of a split.")
    repo, cats = TransactionRepository(session), CategoryRepository(session)
    links = _group(session, link.split_of)
    parts = _active(session, links)
    original = repo.get_by_transaction_id(link.split_of)
    if original is None:  # deleted for good from the Trash: the parts left just stop being a split
        had = [{"category": t.category.name, "amount": t.amount} for t in parts]
        for l in links:
            session.delete(l)
        session.flush()
        return {"transaction_id": parts[0].transaction_id if parts else transaction_id, "parts": had}
    if original.deleted_at is not None:
        repo.restore(original.transaction_id)
    had = [{"category": t.category.name, "amount": t.amount} for t in parts]
    # The parts still here, so an edited or deleted part counts as it is now.
    amount = round(sum(t.amount for t in parts), 2) if parts else link.original_amount
    repo.update(original.transaction_id, amount=amount, category=cats.add(link.original_category))
    others = [t.transaction_id for t in parts if t.transaction_id != original.transaction_id]
    if others:
        repo.bulk_soft_delete(others)
    for l in links:
        session.delete(l)
    session.flush()
    return {"transaction_id": original.transaction_id, "parts": had}


def info(session: Session, transaction_ids: Iterable[str]) -> dict[str, dict]:
    """transaction id -> {split_of, part, parts, total} for rows that are part of a split."""
    ids = list(transaction_ids)
    if not ids:
        return {}
    mine = list(session.scalars(select(SplitLink).where(SplitLink.transaction_id.in_(ids))))
    out: dict[str, dict] = {}
    for split_of in {l.split_of for l in mine}:
        alive = _active(session, _group(session, split_of))
        for i, t in enumerate(alive):
            out[t.transaction_id] = {"split_of": split_of, "part": i + 1, "parts": len(alive),
                                     "total": round(sum(p.amount for p in alive), 2)}
    return out


def original_amounts(session: Session, transaction_ids: Iterable[str]) -> dict[str, float]:
    """For the import's duplicate check: original row id -> the amount before it was split."""
    ids = list(transaction_ids)
    if not ids:
        return {}
    return {l.transaction_id: l.original_amount for l in session.scalars(
        select(SplitLink).where(SplitLink.transaction_id.in_(ids), SplitLink.split_of == SplitLink.transaction_id))}
