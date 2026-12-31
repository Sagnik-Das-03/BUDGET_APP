from datetime import date as date_type, timedelta

import logging

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.pydantic_compat import model_to_dict
from app.dashboard import days
from app.money import renames, splits, transfers
from app.security.user_registry import registry
from app.core.db import get_session
from app.core.descriptions import short as short_description
from app.models import SyncStatus, Transaction, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import (
    BulkCreateIn, BulkDeleteIn, BulkRenameIn, DismissRecurringIncomeIn, SplitIn, RecurringIncomeSuggestion, TransactionIn, TransactionOut,
    TransactionTrashOut,
)
from app.sync import scheduler
from app.sync.engine import clear_sheet_rows
from app.core.utils import period_key_for
from typing import List, Optional

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/transactions", tags=["transactions"])


def _clear_synced_rows_from_sheet(transaction_ids: list[str]) -> None:
    """Blanks these transactions' rows in Google Sheets, if sync is
    configured - see clear_sheet_rows' docstring for why a permanent local
    delete needs this too, not just the local DB row. Raises on failure so
    callers can refuse the permanent delete rather than let local and Sheets
    state silently diverge (the transaction would just come back on the next
    sync otherwise). A no-op when sync isn't configured at all."""
    sheets = scheduler._sheets_client()
    if sheets is None:
        return
    spreadsheet_id = scheduler.get_spreadsheet_id()
    if not spreadsheet_id:
        return
    clear_sheet_rows(sheets, spreadsheet_id, set(transaction_ids))


def _profile() -> str:
    return registry.get_active() or ""


def _to_out(txn: Transaction, transfer_profile: Optional[str] = None, split: Optional[dict] = None) -> TransactionOut:
    split = split or {}
    kind = txn.transaction_type.value if hasattr(txn.transaction_type, "value") else txn.transaction_type
    return TransactionOut(
        short_description=short_description(txn.description or "", kind),
        split_of=split.get("split_of"), split_part=split.get("part"), split_parts=split.get("parts"),
        split_total=split.get("total"),
        transaction_id=txn.transaction_id, date=txn.date, description=txn.description, amount=txn.amount,
        transaction_type=txn.transaction_type.value if hasattr(txn.transaction_type, "value") else txn.transaction_type,
        category=txn.category.name, account=txn.account.name, period_key=txn.period_key, notes=txn.notes,
        source=txn.source.value if hasattr(txn.source, "value") else txn.source,
        sync_status=txn.sync_status.value if hasattr(txn.sync_status, "value") else txn.sync_status,
        created_at=txn.created_at, updated_at=txn.updated_at, transfer_profile=transfer_profile,
    )


def _to_trash_out(txn: Transaction) -> TransactionTrashOut:
    can_permanently_delete = txn.last_synced_at is None or txn.sync_status == SyncStatus.synced
    return TransactionTrashOut(
        **model_to_dict(_to_out(txn)),
        deleted_at=txn.deleted_at,
        can_permanently_delete=can_permanently_delete,
    )


def _matching(session: Session, category: Optional[List[str]], account: Optional[List[str]], **filters) -> list[Transaction]:
    cat_repo, acct_repo = CategoryRepository(session), AccountRepository(session)
    category_ids = [c.id for c in (cat_repo.get_by_name(n) for n in category) if c] if category else None
    account_ids = [a.id for a in (acct_repo.get_by_name(n) for n in account) if a] if account else None
    return TransactionRepository(session).filter(category_ids=category_ids, account_ids=account_ids, **filters)


@router.get("", response_model=list[TransactionOut])
def list_transactions(
    year: Optional[int] = None, month: Optional[int] = None,
    category: Optional[List[str]] = Query(None), category_exclude: bool = False,
    account: Optional[List[str]] = Query(None), account_exclude: bool = False,
    type: Optional[str] = None,
    date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
    amount_min: Optional[float] = None, amount_max: Optional[float] = None,
    search: Optional[str] = None, not_synced: bool = False, session: Session = Depends(get_session),
):
    rows = _matching(
        session, category, account, year=year, month=month, category_exclude=category_exclude, account_exclude=account_exclude,
        transaction_type=type, date_from=date_from, date_to=date_to,
        amount_min=amount_min, amount_max=amount_max, search=search, not_synced=not_synced,
    )
    ids = [t.transaction_id for t in rows]
    linked, parts = transfers.linked_profiles(session, ids), splits.info(session, ids)
    return [_to_out(t, linked.get(t.transaction_id), parts.get(t.transaction_id)) for t in rows]


@router.get("/days")
def spending_days(year: int = Query(ge=1900, le=9998), session: Session = Depends(get_session)):
    """Spending per day for the Dashboard's calendar."""
    return days.by_day(session, year)


FREQUENT_DAYS = 120
FREQUENT_MIN = 3
FREQUENT_SHOWN = 8


@router.get("/frequent")
def frequent(session: Session = Depends(get_session)):
    """Quick add's favourites: what was entered at least three times in the last
    four months, the same way (description, type, category, account), most
    often first, with the latest amount."""
    since = date_type.today() - timedelta(days=FREQUENT_DAYS)
    rows = session.query(Transaction).filter(Transaction.deleted_at.is_(None), Transaction.date >= since) \
        .order_by(Transaction.date.desc(), Transaction.id.desc()).all()
    seen: dict[tuple, dict] = {}
    for t in rows:  # newest first: the first one met gives the amount
        key = (t.description.strip().lower(), t.transaction_type.value, t.category.name, t.account.name)
        if key in seen:
            seen[key]["times"] += 1
        else:
            seen[key] = {"description": t.description.strip(), "transaction_type": t.transaction_type.value,
                         "category": t.category.name, "account": t.account.name, "amount": t.amount, "times": 1}
    often = [f for f in seen.values() if f["times"] >= FREQUENT_MIN]
    return sorted(often, key=lambda f: -f["times"])[:FREQUENT_SHOWN]


@router.post("", response_model=TransactionOut)
def create_transaction(payload: TransactionIn, session: Session = Depends(get_session)):
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    category = cat_repo.add(payload.category)
    account = acct_repo.resolve(payload.account)
    txn = tx_repo.create(
        date=payload.date, description=renames.apply(session, payload.description), amount=payload.amount,
        transaction_type=TransactionType(payload.transaction_type), category=category, account=account,
        notes=payload.notes,
    )
    session.commit()
    return _to_out(txn)


@router.post("/bulk", response_model=list[TransactionOut])
def bulk_create_transactions(payload: BulkCreateIn, session: Session = Depends(get_session)):
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    created, known = [], renames.rules(session)
    for row in payload.transactions:
        category = cat_repo.add(row.category)
        account = acct_repo.resolve(row.account)
        created.append(tx_repo.create(
            date=row.date, description=renames.apply(session, row.description, known), amount=row.amount,
            transaction_type=TransactionType(row.transaction_type), category=category, account=account,
            notes=row.notes,
        ))
    session.commit()
    return [_to_out(t) for t in created]


@router.post("/bulk_delete")
def bulk_delete_transactions(payload: BulkDeleteIn, session: Session = Depends(get_session)):
    transfers.before_delete(session, _profile(), payload.transaction_ids)
    count = TransactionRepository(session).bulk_soft_delete(payload.transaction_ids)
    session.commit()
    return {"deleted_count": count}


@router.post("/bulk_rename")
def bulk_rename_transactions(payload: BulkRenameIn, session: Session = Depends(get_session)):
    """One new name for the ticked rows; with `remember`, later rows with any
    of their old names get it too (typed in, imported, from the phone)."""
    description = payload.description.strip()
    if not description:
        raise HTTPException(422, "Type the new name.")
    result = renames.rename(session, payload.transaction_ids, description, payload.remember)
    session.commit()
    return result


@router.get("/rename_rules")
def rename_rules(session: Session = Depends(get_session)):
    """The names kept by bulk rename: an old name, as it was, and the new one."""
    return renames.listed(session)


@router.delete("/rename_rules/{rule_id}")
def forget_rename_rule(rule_id: int, session: Session = Depends(get_session)):
    """Later rows keep the name they come with again; renamed rows stay renamed."""
    if not renames.forget(session, rule_id):
        raise HTTPException(404, "That rule is already gone.")
    session.commit()
    return renames.listed(session)


@router.get("/trash", response_model=list[TransactionTrashOut])
def list_trash(session: Session = Depends(get_session)):
    rows = TransactionRepository(session).list_trash()
    return [_to_trash_out(t) for t in rows]


@router.post("/bulk_restore")
def bulk_restore_transactions(payload: BulkDeleteIn, session: Session = Depends(get_session)):
    count = TransactionRepository(session).bulk_restore(payload.transaction_ids)
    session.commit()
    return {"restored_count": count}


@router.post("/bulk_permanent_delete")
def bulk_permanent_delete_transactions(payload: BulkDeleteIn, session: Session = Depends(get_session)):
    repo = TransactionRepository(session)
    synced_ids = [
        tid for tid in payload.transaction_ids
        if (txn := repo.get_by_transaction_id(tid))
        and txn.deleted_at is not None and txn.last_synced_at is not None and txn.sync_status == SyncStatus.synced
    ]

    if synced_ids:
        try:
            _clear_synced_rows_from_sheet(synced_ids)
        except Exception:
            logger.warning("Couldn't clear %d rows from the Sheet before deleting them for good", len(synced_ids), exc_info=True)
            # Couldn't confirm the Sheets rows are gone - don't hard-delete any
            # transaction that needed that (they'd just come back next sync).
            # Ones that never synced at all are unaffected and still go through.
            never_synced_ids = [tid for tid in payload.transaction_ids if tid not in synced_ids]
            result = repo.bulk_permanent_delete(never_synced_ids)
            session.commit()
            result["blocked"] += len(synced_ids)
            return result

    result = repo.bulk_permanent_delete(payload.transaction_ids)
    session.commit()
    return result


@router.post("/{transaction_id}/restore", response_model=TransactionOut)
def restore_transaction(transaction_id: str, session: Session = Depends(get_session)):
    txn = TransactionRepository(session).restore(transaction_id)
    if not txn:
        raise HTTPException(404, "Transaction not found in trash")
    session.commit()
    return _to_out(txn)


@router.delete("/{transaction_id}/permanent")
def permanent_delete_transaction(transaction_id: str, session: Session = Depends(get_session)):
    repo = TransactionRepository(session)
    txn = repo.get_by_transaction_id(transaction_id)
    if not txn:
        raise HTTPException(404, "Transaction not found")
    if txn.deleted_at is None:
        raise HTTPException(400, "Transaction is not in trash - delete it first")
    if txn.last_synced_at is not None and txn.sync_status != SyncStatus.synced:
        raise HTTPException(409, "This deletion hasn't synced to Google Sheets yet - wait for the next sync before permanently deleting")

    # A synced transaction still has a row in the sheet - clear it too, or
    # the next pull() would just recreate the transaction we're about to
    # hard-delete locally (this was happening: "permanently deleted but
    # syncing brings it back").
    if txn.last_synced_at is not None:
        try:
            _clear_synced_rows_from_sheet([transaction_id])
        except Exception as e:
            raise HTTPException(
                503,
                "Could not remove the row from Google Sheets, so it was NOT deleted locally either "
                f"(it would just reappear on the next sync): {e}",
            ) from e

    result = repo.permanent_delete(transaction_id)
    if result != "deleted":
        raise HTTPException(409, f"Could not permanently delete (unexpected state: {result})")
    session.commit()
    return {"ok": True}


@router.delete("/pending")
def delete_all_pending(session: Session = Depends(get_session)):
    """Bulk-deletes every transaction currently in pending/error sync state -
    registered before /{transaction_id} so "pending" isn't swallowed as an id."""
    result = TransactionRepository(session).delete_all_pending()
    session.commit()
    return result


@router.get("/recurring_income", response_model=list[RecurringIncomeSuggestion])
def recurring_income(session: Session = Depends(get_session)):
    """One-click-away reminders for a recurring income (a monthly paycheck,
    say) that hasn't shown up yet this month - see
    TransactionRepository.missing_recurring_income for how "recurring" is
    recognized (by amount across 3+ distinct months, since the description
    itself is usually too irregular - "Paycheck September" vs "Paycheck
    August 2026 (credited ...)" - to normalize the way suggest_from_rules
    does for other recurring transactions). Registered before /{transaction_id}
    so "recurring_income" isn't swallowed as an id, same reasoning as /pending above."""
    current_period_key = period_key_for(date_type.today())
    return TransactionRepository(session).missing_recurring_income(current_period_key)


@router.post("/recurring_income/dismiss")
def dismiss_recurring_income(payload: DismissRecurringIncomeIn, session: Session = Depends(get_session)):
    """"Not this time" for one recurring_income() suggestion, for the
    CURRENT month only - see TransactionRepository.dismiss_recurring_income.
    It reappears next month if the same amount keeps recurring; this isn't
    a permanent "never suggest this amount again"."""
    current_period_key = period_key_for(date_type.today())
    TransactionRepository(session).dismiss_recurring_income(payload.amount, current_period_key)
    return {"dismissed": True}


@router.put("/{transaction_id}", response_model=TransactionOut)
def update_transaction(transaction_id: str, payload: TransactionIn, session: Session = Depends(get_session)):
    """Changes a transaction. On one side of a transfer the category and type
    stay; a new date or amount follows to the other side (transfers.follow)."""
    link = transfers.link_of(session, transaction_id)
    days, amount = 0, None
    if link is not None:
        txn = TransactionRepository(session).get_by_transaction_id(transaction_id)
        if txn is not None and (payload.category != txn.category.name
                                or payload.transaction_type != txn.transaction_type.value):
            raise HTTPException(409, f"This is a transfer with {link.other_profile}: choose Not a transfer first "
                                     "to change its category or type.")
        if txn is not None:
            days = (payload.date - txn.date).days
            amount = round(payload.amount, 2) if round(payload.amount, 2) != round(txn.amount, 2) else None
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    category = cat_repo.add(payload.category)
    account = acct_repo.resolve(payload.account)
    txn = tx_repo.update(
        transaction_id, date=payload.date, description=payload.description, amount=payload.amount,
        transaction_type=TransactionType(payload.transaction_type), category=category, account=account,
        notes=payload.notes,
    )
    if not txn:
        raise HTTPException(404, "Transaction not found")
    was = transfers.follow(_profile(), link, days, amount) if link is not None else None
    try:
        session.commit()
    except Exception:
        session.rollback()
        transfers.put_back(_profile(), link, was)
        raise
    return _to_out(txn, transfer_profile=link.other_profile if link is not None else None)


@router.delete("/{transaction_id}")
def delete_transaction(transaction_id: str, session: Session = Depends(get_session)):
    transfers.before_delete(session, _profile(), [transaction_id])
    txn = TransactionRepository(session).soft_delete(transaction_id)
    if not txn:
        raise HTTPException(404, "Transaction not found")
    session.commit()
    return {"ok": True}


@router.post("/{transaction_id}/split", response_model=list[TransactionOut])
def split_transaction(transaction_id: str, payload: SplitIn, session: Session = Depends(get_session)):
    """One row into parts with their own categories, adding up to its amount."""
    try:
        made = splits.split(session, transaction_id, [(p.category, p.amount) for p in payload.parts])
    except splits.SplitError as e:
        raise HTTPException(e.status, str(e))
    session.commit()
    parts = splits.info(session, [t.transaction_id for t in made])
    return [_to_out(t, None, parts.get(t.transaction_id)) for t in made]


@router.post("/{transaction_id}/unsplit")
def unsplit_transaction(transaction_id: str, session: Session = Depends(get_session)):
    """The original row back as it was; the other parts go to the Trash.
    Returns the parts it had, for Undo."""
    try:
        out = splits.unsplit(session, transaction_id)
    except splits.SplitError as e:
        raise HTTPException(e.status, str(e))
    session.commit()
    return out
