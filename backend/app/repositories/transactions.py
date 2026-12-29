import json
import operator
import re
from datetime import date as date_type, timedelta

from sqlalchemy import and_, func, not_, or_, select, update
from sqlalchemy.orm import Session, joinedload

from app.money.amounts import as_typed_search
from app.models import Account, Category, DismissedRecurringIncome, SyncStatus, Transaction, TransactionSource, TransactionType
from app.core.utils import content_hash, next_transaction_id, normalize_description, period_key_for, shift_period_key, utcnow
from typing import Optional

# How many prior occurrences of a normalized description are needed before
# trusting it as a "rule" worth auto-filling from, rather than a coincidence -
# see suggest_from_rules() below.
RECURRING_RULE_MIN_COUNT = 3


# "a phrase", > 500 with or without the space, or a word.
_WORD = r'(?:"[^"]+"|[^\s"|]+)'
# One space at most between > and the number: \s* there could make a long run
# of spaces slow to search (CodeQL).
_SEARCH_TERM = re.compile(rf'-?{_WORD}(?:\|{_WORD})+|-?"[^"]+"|[<>]=? ?[₹$€£]?[\d,.]+|\S+')
_AMOUNT = re.compile(r"(?P<op>[<>]=?)? ?[₹$€£]?(?P<low>\d[\d,]*(?:\.\d+)?)(?:-(?P<high>\d[\d,]*(?:\.\d+)?))?")


def _search_conditions(search: str) -> list:
    """Every word has to be there, in any order: in the description, the notes,
    the category or the account. A number also finds that amount (450 finds
    450.50 too); >500, <=200 and 500-1000 look at amounts. -salary leaves those
    out, and zomato|swiggy finds either."""
    conditions = []
    for term in _SEARCH_TERM.findall(search):
        if re.match(r'-["\w]', term) and not term[1].isdigit():
            conditions.append(not_(and_(*_search_conditions(term[1:]))))
            continue
        if "|" in term:
            either = [and_(*c) for c in map(_search_conditions, re.findall(_WORD, term)) if c]
            if len(either) > 1:
                conditions.append(or_(*either))
                continue
        word = term.strip('"').strip().lower()
        if not word:
            continue
        number = _AMOUNT.fullmatch(term)
        amount = None
        if number:
            low = float(number["low"].replace(",", ""))
            if number["op"]:
                compare = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le}[number["op"]]
                conditions.append(compare(Transaction.amount, low))
                continue
            high = number["high"]
            amount = (Transaction.amount.between(low, float(high.replace(",", ""))) if high
                      else and_(Transaction.amount >= low, Transaction.amount < low + (1 if low == int(low) else 0.01)))

        def has(column):
            return func.lower(func.coalesce(column, "")).contains(word, autoescape=True)
        found = [has(Transaction.description), has(Transaction.notes),
                 Transaction.category.has(has(Category.name)), Transaction.account.has(has(Account.name))]
        conditions.append(or_(*found) if amount is None else or_(amount, *found))
    return conditions



ID_HIGH_KEY = "txn_id_high"  # + _YYYY: the highest id ever given that year (next_id)

class TransactionRepository:
    def __init__(self, session: Session):
        self.session = session

    # ---------- lookups ----------

    def get_by_transaction_id(self, transaction_id: str) -> Optional[Transaction]:
        return self.session.scalar(select(Transaction).where(Transaction.transaction_id == transaction_id))

    def all_transaction_ids(self) -> list[str]:
        return list(self.session.scalars(select(Transaction.transaction_id)))

    def next_id(self, year: int) -> str:
        """The year's highest TXN-YYYY-NNNNNN plus one, never handed out
        twice: the highest ever given is kept too (ID_HIGH_KEY), so an id
        freed by deleting the newest transaction for good, which may still
        be in an export, a backup or another device, isn't given again. The
        numbers are zero-padded, so the largest id is the largest number:
        one indexed lookup instead of reading every id for each new row."""
        from app.repositories.app_settings import AppSettingRepository
        top = self.session.scalar(select(func.max(Transaction.transaction_id)).where(
            Transaction.transaction_id.op("GLOB")(f"TXN-{year:04d}-" + "[0-9]" * 6)))
        settings, key = AppSettingRepository(self.session), f"{ID_HIGH_KEY}_{year:04d}"
        tid = next_transaction_id([x for x in (top, settings.get(key)) if x], year)
        settings.set(key, tid)  # also what stops two new rows in one sync sharing an id
        return tid

    def sent_to_sheet(self) -> list[Transaction]:
        """Every transaction the Sheet has had and should still have: sent at
        least once, and nothing waiting to go."""
        return list(self.session.scalars(select(Transaction).where(
            Transaction.last_synced_at.is_not(None), Transaction.sync_status == SyncStatus.synced)))

    def list_pending_sync(self) -> list[Transaction]:
        """Deliberately does NOT filter out deleted_at rows - a soft-deleted
        transaction still needs its deletion pushed to Sheets (mapping.to_row
        already encodes deleted_at as the Deleted column). Excluding them here
        was a bug: it meant no deletion ever reached Sheets, regardless of the
        sync interval - deletes stayed local-only forever."""
        return list(self.session.scalars(select(Transaction).where(self._needs_sending())))

    @staticmethod
    def _needs_sending():
        """Includes a row marked synced whose content isn't what was last sent:
        an edit saved in the same instant a sync finished."""
        return or_(
            Transaction.sync_status.in_([SyncStatus.pending, SyncStatus.error]),
            and_(Transaction.sync_status == SyncStatus.synced,
                 Transaction.content_hash != Transaction.last_synced_hash),
        )

    def count_waiting(self) -> tuple[int, int]:
        """(changes not sent yet, conflicts needing a decision)"""
        def count(condition) -> int:
            return self.session.scalar(select(func.count()).select_from(Transaction).where(condition)) or 0
        return count(self._needs_sending()), count(Transaction.sync_status == SyncStatus.conflict)

    def list_conflicts(self) -> list[Transaction]:
        stmt = select(Transaction).where(Transaction.sync_status == SyncStatus.conflict)
        return list(self.session.scalars(stmt))

    def filter(
        self,
        *,
        year: Optional[int] = None,
        month: Optional[int] = None,
        period_key: Optional[str] = None,
        category_ids: Optional[list[int]] = None,
        category_exclude: bool = False,
        account_ids: Optional[list[int]] = None,
        account_exclude: bool = False,
        transaction_type: Optional[str] = None,
        date_from: Optional[date_type] = None,
        date_to: Optional[date_type] = None,
        amount_min: Optional[float] = None,
        amount_max: Optional[float] = None,
        search: Optional[str] = None,
        not_synced: bool = False,
        include_deleted: bool = False,
    ) -> list[Transaction]:
        stmt = select(Transaction)
        if not include_deleted:
            stmt = stmt.where(Transaction.deleted_at.is_(None))
        if period_key:
            stmt = stmt.where(Transaction.period_key == period_key)
        elif year and month:
            stmt = stmt.where(Transaction.period_key == f"{year:04d}-{month:02d}")
        elif year:
            stmt = stmt.where(Transaction.period_key.startswith(f"{year:04d}"))
        if category_ids:
            cond = Transaction.category_id.in_(category_ids)
            stmt = stmt.where(~cond if category_exclude else cond)
        if account_ids:
            cond = Transaction.account_id.in_(account_ids)
            stmt = stmt.where(~cond if account_exclude else cond)
        if transaction_type:
            stmt = stmt.where(Transaction.transaction_type == transaction_type)
        if date_from:
            stmt = stmt.where(Transaction.date >= date_from)
        if date_to:
            stmt = stmt.where(Transaction.date <= date_to)
        if amount_min is not None:
            stmt = stmt.where(Transaction.amount >= amount_min)
        if amount_max is not None:
            stmt = stmt.where(Transaction.amount <= amount_max)
        if search:
            stmt = stmt.where(*_search_conditions(as_typed_search(search)))
        if not_synced:  # not in the Sheet as it is here: waiting to go, failed, or in conflict
            stmt = stmt.where(or_(self._needs_sending(), Transaction.sync_status == SyncStatus.conflict))
        stmt = stmt.order_by(Transaction.date.desc(), Transaction.id.desc())
        return list(self.session.scalars(stmt))

    def all_active(self) -> list[Transaction]:
        return self.filter()

    def recent_descriptions(self, limit: int = 300) -> list[str]:
        stmt = (
            select(Transaction.description)
            .where(Transaction.deleted_at.is_(None))
            .order_by(Transaction.date.desc(), Transaction.id.desc())
            .limit(limit)
        )
        return list(self.session.scalars(stmt))

    def category_for_description(self, description: str) -> Optional[str]:
        """The category of the most recent active transaction with this exact
        (case-insensitive) description - a real prior categorization beats any
        model guess, so callers should try this before falling back to the LLM."""
        stmt = (
            select(Category.name)
            .join(Transaction, Transaction.category_id == Category.id)
            # A transfer is only ever marked on purpose, never remembered for a new row.
            .where(Transaction.deleted_at.is_(None), Transaction.description.ilike(description), Category.is_transfer.is_(False))
            .order_by(Transaction.date.desc(), Transaction.id.desc())
            .limit(1)
        )
        return self.session.scalar(stmt)

    def remembered_category(self, description: str, transaction_type: str) -> Optional[str]:
        """What this was filed under last time, ignoring case and a trailing
        date. Failing that, what "Swiggy dinner" and "Swiggy lunch" say about
        "Swiggy" (or the other way round), if they all agree."""
        base = normalize_description(description)
        if len(base) < 3:
            return None
        related = set()
        for past, category in self.session.execute(
            select(Transaction.description, Category.name)
            .join(Category, Transaction.category_id == Category.id)
            .where(Transaction.deleted_at.is_(None), Transaction.transaction_type == transaction_type,
                   Category.is_transfer.is_(False))
            .order_by(Transaction.date.desc(), Transaction.id.desc())
        ):
            other = normalize_description(past)
            if other == base:
                return category
            if len(other) >= 3 and (other.startswith(base + " ") or base.startswith(other + " ")):
                related.add(category)
        return related.pop() if len(related) == 1 else None

    def suggest_from_rules(self, description: str) -> Optional[dict]:
        """Recognizes a RECURRING transaction that category_for_description()'s
        exact match misses - e.g. "Zomato (06/10/26)" vs "Zomato (07/11/26)",
        the same merchant re-entered every time with a fresh date baked into
        the description, which compare as two unrelated strings verbatim.
        Normalizes away that trailing date (see normalize_description) and
        looks for OTHER active transactions sharing the same normalized base,
        appearing at least RECURRING_RULE_MIN_COUNT times with the SAME
        category every time (an inconsistent history - e.g. "Swiggy" filed
        under both Quick-Commerce and Food-Order - is treated as no rule at
        all, not a guess at the majority).

        Returns None if no rule applies, else {"category": str, "amount":
        float | None} - amount is only included when every one of those past
        occurrences charged the exact same amount too (a fixed subscription
        or rent payment, not just a frequent but variable-cost merchant)."""
        base = normalize_description(description)
        if len(base) < 3:
            return None

        stmt = (
            select(Transaction)
            .options(joinedload(Transaction.category))
            .where(Transaction.deleted_at.is_(None))
        )
        matches = [t for t in self.session.scalars(stmt)
                   if normalize_description(t.description) == base and not t.category.is_transfer]
        if len(matches) < RECURRING_RULE_MIN_COUNT:
            return None

        categories = {t.category.name for t in matches}
        if len(categories) != 1:
            return None

        amounts = {round(t.amount, 2) for t in matches}
        return {"category": categories.pop(), "amount": amounts.pop() if len(amounts) == 1 else None}

    def missing_recurring_income(self, current_period_key: str) -> list[dict]:
        """A monthly paycheck's own description is too irregular to
        normalize ("Paycheck September (01/10/26)" vs "Paycheck August 2026
        (credited 02/09/2026)" - the month NAME itself varies, not just a
        trailing date like suggest_from_rules handles) - so recurring INCOME
        is recognized by amount instead: the same amount landing in 3+
        DISTINCT months (one occurrence per month - two same-amount Income
        rows in the SAME month count once, so a stray duplicate can't
        inflate the count) is treated as a fixed recurring income, same
        reasoning as a FIXED amount in suggest_from_rules.

        Returns one entry per such amount that hasn't shown up yet in
        current_period_key, each a template for a one-click "add it" -
        description/account/category copied from its most recent real
        occurrence. Skips an amount whose last occurrence isn't in either
        of the two periods immediately before current_period_key - i.e. a
        paycheck that's stopped recurring (job change, etc.) isn't
        suggested forever just because it recurred 3+ times once."""
        stmt = (
            select(Transaction)
            .options(joinedload(Transaction.category), joinedload(Transaction.account))
            .where(Transaction.deleted_at.is_(None), Transaction.transaction_type == TransactionType.income)
            .order_by(Transaction.date.desc(), Transaction.id.desc())
        )
        # Money moved in from another profile every month isn't a paycheck.
        income = [t for t in self.session.scalars(stmt) if not t.category.is_transfer]

        by_amount: dict[float, list[Transaction]] = {}
        for t in income:
            by_amount.setdefault(round(t.amount, 2), []).append(t)

        recent_period_keys = {shift_period_key(current_period_key, -1), shift_period_key(current_period_key, -2)}
        dismissed_amounts = set(self.session.scalars(
            select(DismissedRecurringIncome.amount).where(DismissedRecurringIncome.period_key == current_period_key)
        ))

        suggestions = []
        for amount, txns in by_amount.items():
            months = {t.period_key for t in txns}
            if len(months) < RECURRING_RULE_MIN_COUNT or current_period_key in months:
                continue
            if round(amount, 2) in dismissed_amounts:
                continue
            latest = txns[0]  # already ordered by date desc
            if latest.period_key not in recent_period_keys:
                continue
            suggestions.append({
                "amount": amount, "description": latest.description,
                "category": latest.category.name, "account": latest.account.name,
                "last_date": latest.date, "occurrences": len(months),
            })
        suggestions.sort(key=lambda s: -s["amount"])
        return suggestions

    def dismiss_recurring_income(self, amount: float, period_key: str) -> None:
        """Hides one missing_recurring_income() suggestion for just the one
        month it was shown for - e.g. "not this time" for a paycheck that
        didn't actually land this month. Idempotent (a unique constraint on
        (amount, period_key) backs this, so dismissing twice is a no-op, not
        an error) since the caller has no easy way to know if it already did."""
        existing = self.session.scalar(
            select(DismissedRecurringIncome).where(
                DismissedRecurringIncome.amount == round(amount, 2),
                DismissedRecurringIncome.period_key == period_key,
            )
        )
        if existing is None:
            self.session.add(DismissedRecurringIncome(amount=round(amount, 2), period_key=period_key))
            self.session.commit()

    def find_duplicates(self, *, date: date_type, amount: float, transaction_type: str, days: int = 0) -> list[Transaction]:
        """Same date + type + amount (to the paisa) as an existing active transaction -
        used by CSV import to flag likely-already-entered rows before they're committed.
        `days` also accepts dates that far apart: a bank often books a payment later."""
        stmt = select(Transaction).where(
            Transaction.date.between(date - timedelta(days=days), date + timedelta(days=days)),
            Transaction.transaction_type == transaction_type,
            Transaction.deleted_at.is_(None),
        )
        candidates = list(self.session.scalars(stmt))
        # A row split into parts still matches the amount on the bank's statement.
        from app.models.splits import SplitLink
        before = dict(self.session.execute(select(SplitLink.transaction_id, SplitLink.original_amount).where(
            SplitLink.transaction_id.in_([t.transaction_id for t in candidates]),
            SplitLink.split_of == SplitLink.transaction_id)).all()) if candidates else {}
        return [t for t in candidates if abs(before.get(t.transaction_id, t.amount) - amount) < 0.01]

    # ---------- app-side writes (source="app") ----------

    def create(
        self,
        *,
        date: date_type,
        description: str,
        amount: float,
        transaction_type: TransactionType,
        category: Category,
        account: Account,
        notes: Optional[str] = None,
        source: TransactionSource = TransactionSource.app,
        transaction_id: Optional[str] = None,
    ) -> Transaction:
        tid = transaction_id or self.next_id(date.year)
        h = content_hash(
            date=date, description=description, amount=amount, transaction_type=transaction_type.value
            if isinstance(transaction_type, TransactionType) else transaction_type,
            category_name=category.name, account_name=account.name, notes=notes,
        )
        txn = Transaction(
            transaction_id=tid,
            date=date,
            description=description.strip(),
            amount=round(float(amount), 2),
            transaction_type=transaction_type,
            category_id=category.id,
            account_id=account.id,
            period_key=period_key_for(date),
            notes=notes,
            source=source,
            content_hash=h,
            sync_status=SyncStatus.pending,
        )
        self.session.add(txn)
        self.session.flush()
        return txn

    def update(
        self,
        transaction_id: str,
        *,
        date: Optional[date_type] = None,
        description: Optional[str] = None,
        amount: Optional[float] = None,
        transaction_type: Optional[TransactionType] = None,
        category: Optional[Category] = None,
        account: Optional[Account] = None,
        notes: Optional[str] = None,
    ) -> Optional[Transaction]:
        txn = self.get_by_transaction_id(transaction_id)
        if not txn:
            return None
        if date is not None:
            txn.date = date
            txn.period_key = period_key_for(date)
        if description is not None:
            txn.description = description.strip()
        if amount is not None:
            txn.amount = round(float(amount), 2)
        if transaction_type is not None:
            txn.transaction_type = transaction_type
        if category is not None:
            # Assign the relationship, not just category_id - the ORM already
            # has txn.category loaded from get_by_transaction_id() above, and
            # setting only the FK column leaves that cached object stale for
            # the rest of this method, including the content_hash computed
            # below from txn.category.name (and the response the caller
            # serializes afterwards, both of which would silently keep
            # showing the OLD category otherwise).
            txn.category = category
        if account is not None:
            txn.account = account
        if notes is not None:
            txn.notes = notes

        txn.content_hash = content_hash(
            date=txn.date, description=txn.description, amount=txn.amount,
            transaction_type=txn.transaction_type.value if isinstance(txn.transaction_type, TransactionType) else txn.transaction_type,
            category_name=txn.category.name, account_name=txn.account.name, notes=txn.notes,
            deleted=txn.deleted_at is not None,
        )
        if txn.sync_status != SyncStatus.conflict:
            txn.sync_status = SyncStatus.pending
        self.session.flush()
        return txn

    def soft_delete(self, transaction_id: str) -> Optional[Transaction]:
        txn = self.get_by_transaction_id(transaction_id)
        if not txn:
            return None
        txn.deleted_at = utcnow()
        txn.sync_status = SyncStatus.pending
        # Recompute content_hash including the new deleted state - without this,
        # a pull() that runs before this deletion gets pushed would see an
        # unchanged content_hash, conclude "the app side didn't really change",
        # and revert deleted_at back to None from the sheet's still-stale row.
        txn.content_hash = content_hash(
            date=txn.date, description=txn.description, amount=txn.amount,
            transaction_type=txn.transaction_type.value if isinstance(txn.transaction_type, TransactionType) else txn.transaction_type,
            category_name=txn.category.name, account_name=txn.account.name, notes=txn.notes,
            deleted=True,
        )
        self.session.flush()
        return txn

    def bulk_soft_delete(self, transaction_ids: list[str]) -> int:
        """Soft-deletes each id, same as calling soft_delete() once per id.
        Returns how many ids actually matched a transaction - can be less than
        len(transaction_ids) if some no longer exist (e.g. already hard-deleted
        by delete_all_pending, or the id was simply wrong)."""
        count = 0
        for tid in transaction_ids:
            txn = self.soft_delete(tid)
            if txn is not None:
                count += 1
        return count

    def list_trash(self) -> list[Transaction]:
        stmt = select(Transaction).where(Transaction.deleted_at.is_not(None)).order_by(Transaction.deleted_at.desc())
        return list(self.session.scalars(stmt))

    def restore(self, transaction_id: str) -> Optional[Transaction]:
        txn = self.get_by_transaction_id(transaction_id)
        if not txn or txn.deleted_at is None:
            return None
        txn.deleted_at = None
        txn.content_hash = content_hash(
            date=txn.date, description=txn.description, amount=txn.amount,
            transaction_type=txn.transaction_type.value if isinstance(txn.transaction_type, TransactionType) else txn.transaction_type,
            category_name=txn.category.name, account_name=txn.account.name, notes=txn.notes,
            deleted=False,
        )
        if txn.sync_status != SyncStatus.conflict:
            txn.sync_status = SyncStatus.pending
        self.session.flush()
        return txn

    def bulk_restore(self, transaction_ids: list[str]) -> int:
        count = 0
        for tid in transaction_ids:
            if self.restore(tid) is not None:
                count += 1
        return count

    def permanent_delete(self, transaction_id: str) -> str:
        """Hard-deletes a trashed transaction. Returns 'deleted', 'not_found',
        'not_trashed', or 'blocked' (soft-deleted but its deletion hasn't
        synced to Sheets yet - hard-deleting now would drop that pending push,
        same risk delete_all_pending guards against for never-synced rows)."""
        txn = self.get_by_transaction_id(transaction_id)
        if not txn:
            return "not_found"
        if txn.deleted_at is None:
            return "not_trashed"
        if txn.last_synced_at is not None and txn.sync_status != SyncStatus.synced:
            return "blocked"
        self.session.delete(txn)
        self.session.flush()
        return "deleted"

    def bulk_permanent_delete(self, transaction_ids: list[str]) -> dict:
        deleted = blocked = not_found = 0
        for tid in transaction_ids:
            result = self.permanent_delete(tid)
            if result == "deleted":
                deleted += 1
            elif result == "blocked":
                blocked += 1
            else:
                not_found += 1
        return {"deleted": deleted, "blocked": blocked, "not_found": not_found}

    def delete_all_pending(self) -> dict:
        """Bulk-deletes every active transaction currently sitting in pending/error
        sync state - e.g. to discard a bad CSV import before it ever reaches Sheets.
        A row that was never synced (last_synced_at is None) is hard-deleted: there's
        nothing on the Sheets side to reconcile, so soft-deleting it would just queue
        a pointless "deleted" row to be appended to the sheet on the next sync. A row
        that WAS synced before (edited since, hence pending again) is soft-deleted as
        usual, so the deletion still propagates to Sheets on the next sync."""
        stmt = select(Transaction).where(
            Transaction.sync_status.in_([SyncStatus.pending, SyncStatus.error]),
            Transaction.deleted_at.is_(None),
        )
        rows = list(self.session.scalars(stmt))
        hard_deleted = 0
        soft_deleted = 0
        for txn in rows:
            if txn.last_synced_at is None:
                self.session.delete(txn)
                hard_deleted += 1
            else:
                txn.deleted_at = utcnow()
                soft_deleted += 1
        self.session.flush()
        return {"hard_deleted": hard_deleted, "soft_deleted": soft_deleted, "total": hard_deleted + soft_deleted}

    # ---------- sync-side writes (source="google_sheets") ----------

    def upsert_from_sheet(
        self,
        *,
        transaction_id: str,
        date: date_type,
        description: str,
        amount: float,
        transaction_type: str,
        category: Category,
        account: Account,
        notes: Optional[str],
        deleted: bool,
        row_hint: Optional[int],
    ) -> tuple[Transaction, str]:
        """Reconciles one sheet row into the DB. Returns (transaction, action) where
        action is one of: created, updated, conflict, unchanged."""
        sheet_hash = content_hash(
            date=date, description=description, amount=amount, transaction_type=transaction_type,
            category_name=category.name, account_name=account.name, notes=notes, deleted=deleted,
        )
        now = utcnow()
        existing = self.get_by_transaction_id(transaction_id)

        if existing is None:
            txn = Transaction(
                transaction_id=transaction_id,
                date=date,
                description=description.strip(),
                amount=round(float(amount), 2),
                transaction_type=transaction_type,
                category_id=category.id,
                account_id=account.id,
                period_key=period_key_for(date),
                notes=notes,
                source=TransactionSource.google_sheets,
                row_hint=row_hint,
                content_hash=sheet_hash,
                last_synced_hash=sheet_hash,
                last_synced_at=now,
                sync_status=SyncStatus.synced,
                deleted_at=now if deleted else None,
            )
            self.session.add(txn)
            self.session.flush()
            return txn, "created"

        existing.row_hint = row_hint
        app_changed = existing.content_hash != (existing.last_synced_hash or "")
        # deleted is folded into both hashes (see content_hash's docstring), so this
        # comparison alone already covers a deleted-only change on either side - no
        # separate "did deleted change" flag needed, and comparing the sheet against
        # the app's CURRENT deleted flag (rather than its last-synced one) would wrongly
        # flag a not-yet-pushed local delete as a sheet-side change on every pull.
        sheet_changed = sheet_hash != (existing.last_synced_hash or "")

        if not sheet_changed:
            self.session.flush()
            return existing, "unchanged"

        if not app_changed:
            existing.date = date
            existing.description = description.strip()
            existing.amount = round(float(amount), 2)
            existing.transaction_type = transaction_type
            existing.category_id = category.id
            existing.account_id = account.id
            existing.period_key = period_key_for(date)
            existing.notes = notes
            existing.deleted_at = now if deleted else None
            existing.content_hash = sheet_hash
            existing.last_synced_hash = sheet_hash
            existing.last_synced_at = now
            existing.sync_status = SyncStatus.synced
            self.session.flush()
            return existing, "updated"

        # both sides changed since last sync
        if sheet_hash == existing.content_hash:
            # converged on the same value independently (deleted included) - not a real conflict
            existing.last_synced_hash = sheet_hash
            existing.last_synced_at = now
            existing.sync_status = SyncStatus.synced
            self.session.flush()
            return existing, "updated"

        existing.sync_status = SyncStatus.conflict
        existing.conflict_sheet_snapshot = json.dumps({
            "date": date.isoformat(),
            "description": description,
            "amount": round(float(amount), 2),
            "transaction_type": transaction_type,
            "category": category.name,
            "account": account.name,
            "notes": notes,
            "deleted": deleted,
        })
        self.session.flush()
        return existing, "conflict"

    def mark_synced(self, transaction_id: str, sent_hash: Optional[str] = None) -> None:
        """`sent_hash`: the content_hash of what was actually written to the
        Sheet. Sending takes seconds to minutes, and the row may have been
        edited meanwhile through another session - compared inside the
        database, so that edit stays pending instead of being called synced."""
        txn = self.get_by_transaction_id(transaction_id)
        if not txn:
            return
        sent_hash = sent_hash or txn.content_hash
        this_row = update(Transaction).where(Transaction.id == txn.id).execution_options(synchronize_session=False)
        self.session.flush()
        self.session.execute(this_row.values(last_synced_hash=sent_hash, last_synced_at=utcnow()))
        self.session.execute(this_row.where(Transaction.content_hash == sent_hash).values(sync_status=SyncStatus.synced))
        self.session.expire(txn)

    def mark_error(self, transaction_id: str) -> None:
        txn = self.get_by_transaction_id(transaction_id)
        if txn and txn.sync_status != SyncStatus.conflict:
            txn.sync_status = SyncStatus.error
            self.session.flush()

    def resolve_conflict(self, transaction_id: str, keep: str) -> Optional[Transaction]:
        """keep = 'app', 'sheets', or 'both'. 'both' leaves this transaction
        holding the app's value (same as 'app') and additionally creates a new
        transaction from the sheet-side snapshot, so neither edit is lost -
        unless the sheet side was itself a deletion, in which case there's no
        alternate value to keep and this behaves exactly like 'app'."""
        txn = self.get_by_transaction_id(transaction_id)
        if not txn or txn.sync_status != SyncStatus.conflict:
            return txn
        if keep == "both" and txn.conflict_sheet_snapshot:
            # Local import - avoids a module-level cycle with the category/account
            # repositories, which don't otherwise need to know about transactions.
            from app.repositories.accounts import AccountRepository
            from app.repositories.categories import CategoryRepository

            snap = json.loads(txn.conflict_sheet_snapshot)
            if not snap.get("deleted"):
                category = CategoryRepository(self.session).get_or_create(snap["category"])
                account = AccountRepository(self.session).get_or_create(snap["account"])
                self.create(
                    date=date_type.fromisoformat(snap["date"]),
                    description=snap["description"],
                    amount=snap["amount"],
                    transaction_type=TransactionType(snap["transaction_type"]),
                    category=category,
                    account=account,
                    notes=snap["notes"],
                )
        if keep == "sheets" and txn.conflict_sheet_snapshot:
            snap = json.loads(txn.conflict_sheet_snapshot)
            cat = self.session.scalar(select(Category).where(Category.name == snap["category"]))
            acct = self.session.scalar(select(Account).where(Account.name == snap["account"]))
            txn.date = date_type.fromisoformat(snap["date"])
            txn.description = snap["description"]
            txn.amount = snap["amount"]
            txn.transaction_type = snap["transaction_type"]
            txn.notes = snap["notes"]
            txn.period_key = period_key_for(txn.date)
            txn.deleted_at = utcnow() if snap.get("deleted") else None
            if cat:
                txn.category_id = cat.id
            if acct:
                txn.account_id = acct.id
            txn.content_hash = content_hash(
                date=txn.date, description=txn.description, amount=txn.amount,
                transaction_type=txn.transaction_type, category_name=snap["category"],
                account_name=snap["account"], notes=txn.notes, deleted=txn.deleted_at is not None,
            )
        # "keep app": content_hash already reflects the app's current values - just clear the flag
        txn.conflict_sheet_snapshot = None
        txn.sync_status = SyncStatus.pending
        self.session.flush()
        return txn
