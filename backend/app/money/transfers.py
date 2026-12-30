"""Money moved between two profiles of the same account - from HDFC to SBI,
say. Left as it was, it counts as spending in one profile and income in the
other. Marked as a transfer, both sides go into the built-in Transfer category,
which no total counts (app/dashboard/calculations.py).

Only ever on purpose: the app suggests likely pairs (same amount, opposite
direction, within DAYS days of each other, same currency) and the person says
yes or no. Pairs whose descriptions say so ("NEFT", "self", the other
profile's bank) or that were said yes to before come first, with the reason. Profiles of another account are never involved: money sent to
someone else stays spending.

Each side's link (models/transfers.py) lives in its own profile's database, on
the desktop only; the Sheets just show the Transfer category."""
import re
from contextlib import contextmanager
from datetime import date as date_type, timedelta
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.db import session_for
from app.models import Category, SplitLink, Transaction, TransactionType, TransferDismissal, TransferLink
from app.money import currency
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.security.user_registry import registry

DAYS = 2  # a bank often books the other side a day or two later
LOOK_BACK_DAYS = 45  # how far back suggestions look
MAX_SUGGESTIONS = 10
MAX_IMPORTED = 1000  # rows of one import looked at for transfers
# Words a bank or a person writes on money moved between their own accounts.
TRANSFER_WORDS = ("transfer", "trf", "xfer", "self", "own", "neft", "imps", "rtgs", "sweep")
_WORD = re.compile(r"[a-z]+")


class TransferError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


# ---------- profiles ----------

def other_profiles(profile: str) -> list[dict]:
    """The account's other profiles; none for a profile without an account."""
    account = registry.account_for_tenant(profile)
    if not account:
        return []
    return sorted((u for u in registry.tenants_for_account(account) if u["username"] != profile),
                  key=lambda u: u["username"].casefold())


def check_other(profile: str, other_profile: str) -> None:
    """TransferError unless both are profiles of the same account."""
    _other(profile, other_profile)


def _other(profile: str, other_profile: str) -> dict:
    for entry in other_profiles(profile):
        if entry["username"] == other_profile:
            return entry
    raise TransferError(404, f"{other_profile} isn't another profile of your account.")


@contextmanager
def _open(entry: dict):
    with session_for(entry["db_file"]) as session:
        CategoryRepository(session).ensure_transfer()
        yield session


def _sync_soon(names: Iterable[str]) -> None:
    from app.sync.profiles import sync_soon  # sync imports the API's models; late keeps startup order simple
    sync_soon(n for n in names if n != registry.get_active())  # the open one syncs by itself


# ---------- one profile's own rows ----------

def link_of(session: Session, transaction_id: str) -> Optional[TransferLink]:
    return session.scalar(select(TransferLink).where(TransferLink.transaction_id == transaction_id))


def linked_profiles(session: Session, transaction_ids: Iterable[str]) -> dict[str, str]:
    """transaction id -> the other profile, for the rows that are one side of a transfer."""
    ids = list(transaction_ids)
    if not ids:
        return {}
    return {l.transaction_id: l.other_profile
            for l in session.scalars(select(TransferLink).where(TransferLink.transaction_id.in_(ids)))}


def _get(session: Session, transaction_id: str) -> Optional[Transaction]:
    return session.scalar(select(Transaction).options(joinedload(Transaction.category))
                          .where(Transaction.transaction_id == transaction_id, Transaction.deleted_at.is_(None)))


def _free(session: Session, txn: Optional[Transaction]) -> bool:
    """Could be one side of a new transfer: there, not one already, and not part of a split."""
    return (txn is not None and not txn.category.is_transfer and link_of(session, txn.transaction_id) is None
            and session.scalar(select(SplitLink.id).where(SplitLink.transaction_id == txn.transaction_id)) is None)


def _window(session: Session, start: date_type, end: date_type) -> list[Transaction]:
    rows = session.scalars(
        select(Transaction).options(joinedload(Transaction.category))
        .join(Category).where(Transaction.deleted_at.is_(None), Category.is_transfer.is_(False),
                              Transaction.date.between(start, end)))
    linked = {l.transaction_id for l in session.scalars(select(TransferLink))}
    return [t for t in rows if t.transaction_id not in linked]


def summary(txn: Transaction) -> dict:
    return {"transaction_id": txn.transaction_id, "date": txn.date.isoformat(), "description": txn.description,
            "amount": round(txn.amount, 2), "transaction_type": _kind(txn).value, "category": txn.category.name}


def _kind(txn: Transaction) -> TransactionType:
    return TransactionType(txn.transaction_type)


def _opposite(kind: TransactionType) -> TransactionType:
    return TransactionType.expense if kind == TransactionType.income else TransactionType.income


def _set_category(session: Session, txn: Transaction, category: Category) -> None:
    TransactionRepository(session).update(txn.transaction_id, category=category)


def _restore(session: Session, txn: Transaction, link: TransferLink) -> None:
    """Puts a side back the way it was before it was marked."""
    if link.created_by_pairing:
        TransactionRepository(session).soft_delete(txn.transaction_id)
    else:
        _set_category(session, txn, CategoryRepository(session).add(link.previous_category or "Other"))
    session.delete(link)


# ---------- what the person does ----------

def candidates(session: Session, profile: str, transaction_id: str) -> dict:
    """For "Mark as transfer": each other profile, with its likely other sides."""
    txn = _get(session, transaction_id)
    if txn is None:
        raise TransferError(404, "Transaction not found.")
    if not _free(session, txn):
        raise TransferError(409, "This is already a transfer, or part of a split.")
    mine = currency.get(session).code
    names = _name_words(profile)
    out = []
    for entry in other_profiles(profile):
        name = entry["username"]
        with _open(entry) as other:
            theirs = currency.get(other).code
            same = theirs == mine
            known = _said_yes(session, other, name)
            matches = [(t, _why(txn, t, names[profile], names.get(name, set()), known, name))
                       for t in _window(other, txn.date - timedelta(days=DAYS), txn.date + timedelta(days=DAYS))
                       if _kind(t) == _opposite(_kind(txn)) and (not same or abs(t.amount - txn.amount) < 0.005)]
            matches.sort(key=lambda m: (-_score(m[1]), abs((m[0].date - txn.date).days), m[0].date))
            out.append({"profile": name, "currency": theirs, "same_currency": same,
                        "matches": [{**summary(t), "why": why} for t, why in matches]})
    return {"transaction": summary(txn), "currency": mine, "profiles": out}


def mark(session: Session, profile: str, transaction_id: str, other_profile: str,
         other_transaction_id: Optional[str] = None, create: bool = False) -> dict:
    """Both sides become Transfer and point at each other. With `create`, the
    other profile gets the missing side (same currency only)."""
    txn = _get(session, transaction_id)
    if txn is None:
        raise TransferError(404, "Transaction not found.")
    if not _free(session, txn):
        raise TransferError(409, "This is already a transfer, or part of a split.")
    entry = _other(profile, other_profile)
    own_transfer = CategoryRepository(session).ensure_transfer()
    with _open(entry) as other:
        if create:
            if currency.get(other).code != currency.get(session).code:
                raise TransferError(400, f"{other_profile} keeps another currency: pick its side instead.")
            kind = _opposite(_kind(txn))
            side = TransactionRepository(other).create(
                date=txn.date, amount=txn.amount, transaction_type=kind,
                description=f"Transfer {'from' if kind == TransactionType.income else 'to'} {profile}",
                category=CategoryRepository(other).ensure_transfer(), account=AccountRepository(other).resolve(None))
            other.add(TransferLink(transaction_id=side.transaction_id, other_profile=profile,
                                   other_transaction_id=txn.transaction_id, created_by_pairing=True))
        else:
            side = _get(other, other_transaction_id or "")
            if not _free(other, side):
                raise TransferError(409, f"That transaction in {other_profile} is gone, already a transfer or part of a split.")
            if _kind(side) == _kind(txn):
                raise TransferError(400, "One side has to be money out, the other money in.")
            other.add(TransferLink(transaction_id=side.transaction_id, other_profile=profile,
                                   other_transaction_id=txn.transaction_id, previous_category=side.category.name))
            _set_category(other, side, CategoryRepository(other).ensure_transfer())
        session.add(TransferLink(transaction_id=txn.transaction_id, other_profile=other_profile,
                                 other_transaction_id=side.transaction_id, previous_category=txn.category.name))
        _set_category(session, txn, own_transfer)
        session.flush()
        other.commit()
        other_id = side.transaction_id
    try:
        session.commit()
    except Exception:
        # The other profile is saved already: put its side back, so it isn't
        # left a transfer of nothing.
        session.rollback()
        _undo_other_side(profile, TransferLink(other_profile=other_profile, other_transaction_id=other_id))
        raise
    _sync_soon([other_profile])
    return {"transaction_id": transaction_id, "other_profile": other_profile, "other_transaction_id": other_id}


def unmark(session: Session, profile: str, transaction_id: str) -> dict:
    """"Not a transfer": both sides back as they were. Says what the other
    side was, and whether the pairing had added it, so it can be undone."""
    link = link_of(session, transaction_id)
    txn = _get(session, transaction_id)
    if link is None or txn is None:
        raise TransferError(404, "That isn't a transfer.")
    made = _undo_other_side(profile, link)
    _set_category(session, txn, CategoryRepository(session).add(link.previous_category or "Other"))
    other = {"other_profile": link.other_profile, "other_transaction_id": link.other_transaction_id, "made": made}
    session.delete(link)
    session.commit()
    _sync_soon([link.other_profile])
    return other


def _undo_other_side(profile: str, link: TransferLink) -> bool:
    """Puts the other side back; True if the pairing had added it (now in the Trash)."""
    try:
        entry = _other(profile, link.other_profile)
    except TransferError:
        return False  # that profile is gone; only this side is left to put back
    with _open(entry) as other:
        theirs = link_of(other, link.other_transaction_id)
        side = _get(other, link.other_transaction_id)
        made = bool(theirs and theirs.created_by_pairing)
        if theirs is not None and side is not None:
            _restore(other, side, theirs)
        elif theirs is not None:
            other.delete(theirs)
        other.commit()
        return made


def follow(profile: str, link: TransferLink, days: int, amount: Optional[float]) -> Optional[tuple]:
    """One side's date or amount changed: the other side's date moves by the
    same days (a bank that booked it a day later stays a day later) and it
    takes the amount. Its description and notes stay its own. Saved in the
    other profile at once; what it was is returned, for put_back(). None when
    there is nothing to follow (no change, the other profile or side gone)."""
    if not days and amount is None:
        return None
    try:
        entry = _other(profile, link.other_profile)
    except TransferError:
        return None
    with _open(entry) as other:
        side = _get(other, link.other_transaction_id)
        if side is None:
            return None
        was = (side.date, side.amount)
        TransactionRepository(other).update(side.transaction_id, amount=amount,
                                            date=side.date + timedelta(days=days) if days else None)
        other.commit()
    _sync_soon([link.other_profile])
    return was


def put_back(profile: str, link: TransferLink, was: Optional[tuple]) -> None:
    """Undoes follow() when this side's own change then failed to save."""
    if was is None:
        return
    with _open(_other(profile, link.other_profile)) as other:
        TransactionRepository(other).update(link.other_transaction_id, date=was[0], amount=was[1])
        other.commit()


def before_delete(session: Session, profile: str, transaction_ids: Iterable[str]) -> None:
    """Deleting one side of a transfer puts the other back the way it was, and
    this side's category too, so restoring it from the Trash restores it as it
    was. Called before the delete itself."""
    touched = set()
    for tid in transaction_ids:
        link = link_of(session, tid)
        if link is None:
            continue
        _undo_other_side(profile, link)
        if link.previous_category:
            TransactionRepository(session).update(tid, category=CategoryRepository(session).add(link.previous_category))
        session.delete(link)
        touched.add(link.other_profile)
    session.flush()
    _sync_soon(touched)


def dismiss(session: Session, profile: str, transaction_id: str, other_profile: str, other_transaction_id: str) -> None:
    """"Not a transfer" for a suggestion: not suggested again, from either profile."""
    entry = _other(profile, other_profile)
    if not _seen(session, transaction_id, other_profile, other_transaction_id):
        session.add(TransferDismissal(transaction_id=transaction_id, other_profile=other_profile,
                                      other_transaction_id=other_transaction_id))
    with _open(entry) as other:
        if not _seen(other, other_transaction_id, profile, transaction_id):
            other.add(TransferDismissal(transaction_id=other_transaction_id, other_profile=profile,
                                        other_transaction_id=transaction_id))
        other.commit()
    session.commit()


# ---------- why a pair looks like a transfer ----------

def _words(text: str) -> set[str]:
    return set(_WORD.findall((text or "").lower()))


def _plain(text: str) -> str:
    """A description without its numbers (references, dates), to recognise it next month."""
    return " ".join(_WORD.findall((text or "").lower()))


def _name_words(profile: str) -> dict[str, set[str]]:
    """The words that tell the account's profiles apart: "sbi" for Asha-SBI,
    not "asha", which all of them have."""
    names = [profile] + [e["username"] for e in other_profiles(profile)]
    words = {n: {w for w in _words(n) if len(w) >= 2} for n in names}
    shared = set.intersection(*words.values()) if len(words) > 1 else set()
    return {n: w - shared for n, w in words.items()}


def _said_yes(session: Session, other: Session, other_profile: str) -> set[tuple[str, str]]:
    """Descriptions of pairs already marked between this profile and that one."""
    own = session.execute(select(Transaction.description, TransferLink.other_transaction_id)
                          .join(TransferLink, TransferLink.transaction_id == Transaction.transaction_id)
                          .where(TransferLink.other_profile == other_profile)).all()
    if not own:
        return set()
    theirs = dict(other.execute(select(Transaction.transaction_id, Transaction.description)
                                .where(Transaction.transaction_id.in_([tid for _d, tid in own]))).all())
    return {(_plain(d), _plain(theirs[tid])) for d, tid in own if tid in theirs}


def _why(a: Transaction, b: Transaction, a_names: set[str], b_names: set[str],
         known: set[tuple[str, str]], b_profile: str) -> list[str]:
    """What makes a (in this profile) and b (in b_profile) look like one
    transfer, beyond amount and date; the strongest first."""
    why = []
    if (_plain(a.description), _plain(b.description)) in known:
        why.append("you said yes to this pair before")
    if _words(a.description) & b_names or _words(b.description) & a_names:
        why.append(f"mentions {b_profile}" if _words(a.description) & b_names else "mentions this profile")
    said = sorted((_words(a.description) | _words(b.description)) & set(TRANSFER_WORDS), key=TRANSFER_WORDS.index)
    if said:
        why.append(f'says "{said[0].upper() if said[0] in ("neft", "imps", "rtgs") else said[0]}"')
    return why


def _score(why: list[str]) -> int:
    return sum(2 if w.startswith("you said yes") else 1 for w in why)


def _seen(session: Session, transaction_id: str, other_profile: str, other_transaction_id: str) -> bool:
    return session.scalar(select(TransferDismissal.id).where(
        TransferDismissal.transaction_id == transaction_id, TransferDismissal.other_profile == other_profile,
        TransferDismissal.other_transaction_id == other_transaction_id)) is not None


def suggestions(session: Session, profile: str, today: Optional[date_type] = None,
                among: Optional[Iterable[str]] = None) -> list[dict]:
    """Likely transfers from the last LOOK_BACK_DAYS days: this profile's money
    out matched with money in of the same amount in another profile of the
    account (or the other way round), DAYS days apart at most. Each
    transaction is in one suggestion at most, the closest in date.

    `among`: only these transactions (the rows one import just added),
    whatever their dates - an old statement has none in the last weeks - and
    all of their pairs, not the first few."""
    if among is not None:
        wanted = set(list(among)[:MAX_IMPORTED])
        mine = [t for t in session.scalars(select(Transaction).options(joinedload(Transaction.category))
                                           .where(Transaction.transaction_id.in_(wanted))) if _free(session, t)]
        if not mine:
            return []
        start, today = min(t.date for t in mine), max(t.date for t in mine)
        limit = len(mine)
    else:
        today = today or date_type.today()
        start = today - timedelta(days=LOOK_BACK_DAYS)
        mine = _window(session, start, today)
        limit = MAX_SUGGESTIONS
    if not mine:
        return []
    code = currency.get(session).code
    names = _name_words(profile)
    dismissed = {(d.transaction_id, d.other_profile, d.other_transaction_id)
                 for d in session.scalars(select(TransferDismissal))}
    pairs = []
    for entry in other_profiles(profile):
        name = entry["username"]
        with _open(entry) as other:
            if currency.get(other).code != code:
                continue  # different amounts on each side: pair those by hand
            dismissed |= {(d.other_transaction_id, name, d.transaction_id)
                          for d in other.scalars(select(TransferDismissal)) if d.other_profile == profile}
            theirs = _window(other, start - timedelta(days=DAYS), today + timedelta(days=DAYS))
            known = _said_yes(session, other, name)
            for a in mine:
                for b in theirs:
                    gap = abs((a.date - b.date).days)
                    if (gap <= DAYS and _kind(b) == _opposite(_kind(a)) and abs(a.amount - b.amount) < 0.005
                            and (a.transaction_id, name, b.transaction_id) not in dismissed):
                        why = _why(a, b, names[profile], names.get(name, set()), known, name)
                        pairs.append((-_score(why), gap, -a.date.toordinal(), a, name, b, why))
    # The likeliest first: what the descriptions say, then the closest dates.
    pairs.sort(key=lambda p: p[:3])
    used_mine, used_theirs, out = set(), set(), []
    for _score_, _gap, _when, a, name, b, why in pairs:
        if a.transaction_id in used_mine or (name, b.transaction_id) in used_theirs:
            continue
        used_mine.add(a.transaction_id)
        used_theirs.add((name, b.transaction_id))
        out.append({"transaction": summary(a), "other_profile": name, "other": summary(b), "why": why})
    return out[:limit]


FLOW_ITEMS = 5  # the latest transfers listed under each flow


def flows(session: Session, profile: str, start: Optional[date_type] = None,
          end: Optional[date_type] = None) -> list[dict]:
    """What this profile sent to each of the account's other profiles in the
    period, from its own money-out side of each transfer (so each is counted
    once): {"to", "total", "count", "items": the latest few, "months": {"2026-06": total}}."""
    stmt = (select(Transaction, TransferLink.other_profile)
            .join(TransferLink, TransferLink.transaction_id == Transaction.transaction_id)
            .where(Transaction.deleted_at.is_(None), Transaction.transaction_type == TransactionType.expense)
            .order_by(Transaction.date.desc(), Transaction.id.desc()))
    if start:
        stmt = stmt.where(Transaction.date >= start)
    if end:
        stmt = stmt.where(Transaction.date <= end)
    out: dict[str, dict] = {}
    for txn, to in session.execute(stmt):
        flow = out.setdefault(to, {"from": profile, "to": to, "total": 0.0, "count": 0, "items": [], "months": {}})
        flow["total"] = round(flow["total"] + txn.amount, 2)
        month = txn.date.strftime("%Y-%m")
        flow["months"][month] = round(flow["months"].get(month, 0.0) + txn.amount, 2)
        flow["count"] += 1
        if len(flow["items"]) < FLOW_ITEMS:
            flow["items"].append({"date": txn.date.isoformat(), "description": txn.description, "amount": txn.amount})
    return sorted(out.values(), key=lambda f: -f["total"])


def profile_renamed(old: str, new: str) -> None:
    """Links name the other profile; a rename updates them in its account's profiles."""
    account = registry.account_for_tenant(new)
    if not account:
        return
    for entry in registry.tenants_for_account(account):
        with _open(entry) as s:
            for model in (TransferLink, TransferDismissal):
                for row in s.scalars(select(model).where(model.other_profile == old)):
                    row.other_profile = new
            s.commit()
