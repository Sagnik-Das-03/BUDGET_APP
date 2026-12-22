"""Finds what repeats every month - bills, set-aside money and income - from
the transactions alone, and where each one stands this month. Plain arithmetic:
it runs on every Dashboard load, and once more for every past month the
forecast checks itself on (forecast.py)."""
import json
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date as date_type, timedelta
from functools import lru_cache
from statistics import median
from typing import Iterable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category, Transaction, TransactionType
from app.repositories.app_settings import AppSettingRepository
from app.core.utils import period_key_for, shift_period_key

IGNORED_KEY = "recurring_ignored"
MIN_MONTHS = 3
WINDOW_MONTHS = 6  # full months looked back on, plus the current one
GRACE_DAYS = 7  # this long after its usual day a payment still counts as on its way

_MONTHS = "jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
# What differs from month to month in "Rent (03/08)", "Paycheck September 2026" or "EMI 4 of 12".
_VARYING = re.compile(rf"\([^)]*\d[^)]*\)|\b(?:{_MONTHS})\b|\S*\d\S*|[^\w\s&+]", re.IGNORECASE)


@dataclass
class Entry:
    """The few things about a transaction that matter here."""
    id: int
    date: date_type
    month: str
    amount: float
    kind: str  # bill (counts as spending) | set_aside | income
    category: str
    description: str
    base: str


@dataclass
class Series:
    key: str
    entries: list[Entry] = field(repr=False)  # oldest first
    amount: float = 0.0  # expected next time
    day: int = 1  # of the month, usually
    status: str = "due"  # paid | due | missing
    was: Optional[float] = None  # the steady amount before the latest one, if that changed

    @property
    def last(self) -> Entry:
        return self.entries[-1]

    @property
    def name(self) -> str:
        """Without the date at the end: "Rent (03/12)" is Rent."""
        return re.sub(r"\s*\([^)]*\d[^)]*\)\s*$", "", self.last.description) or self.last.description


@lru_cache(maxsize=4096)
def _base(description: str) -> str:
    return " ".join(_VARYING.sub(" ", description).lower().split())


def load(session: Session, months_back: int = WINDOW_MONTHS, today: Optional[date_type] = None,
         until: Optional[date_type] = None) -> list[Entry]:
    """What find() needs on that day: the month it is in and as many before it.
    Someone looking at earlier days too asks for more months."""
    first = shift_period_key(period_key_for(today or date_type.today()), -months_back)
    stmt = (select(Transaction.id, Transaction.date, Transaction.amount, Transaction.transaction_type, Transaction.description,
                   Category.name, Category.counts_as_expense).join(Category)
            .where(Transaction.deleted_at.is_(None), Category.is_transfer.is_(False),  # a monthly transfer isn't a bill
                   Transaction.date >= date_type(int(first[:4]), int(first[5:]), 1))
            .order_by(Transaction.date, Transaction.id))
    if until:
        stmt = stmt.where(Transaction.date <= until)
    return [Entry(t.id, t.date, period_key_for(t.date), t.amount,
                  "income" if t.transaction_type == TransactionType.income else "bill" if t.counts_as_expense else "set_aside",
                  t.name, t.description, _base(t.description or "")) for t in session.execute(stmt)]


def ignored(session: Session) -> list[str]:
    try:
        return list(json.loads(AppSettingRepository(session).get(IGNORED_KEY) or "[]"))
    except ValueError:
        return []


def set_ignored(session: Session, keys: Iterable[str]) -> None:
    AppSettingRepository(session).set(IGNORED_KEY, json.dumps(sorted(set(keys)), ensure_ascii=False))


def _near(values: list[float], middle: float, within: float) -> float:
    """The share of the values that close to the middle."""
    return sum(abs(v - middle) <= within * middle for v in values) / len(values)


def _is_monthly(entries: list[Entry], this_month: str) -> bool:
    months = {e.month for e in entries}
    if len(months) < MIN_MONTHS or len(entries) > 1.25 * len(months):
        return False
    if max(months) < shift_period_key(this_month, -2):
        return False  # it stopped
    amounts = [e.amount for e in entries]
    middle = median(amounts)
    if _near(amounts, middle, 0.02) >= 0.6:
        return True  # a fixed price, which may have changed once
    days = [e.date.day for e in entries]
    return _near(amounts, middle, 0.3) >= 0.75 and sum(abs(d - median(days)) <= 7 for d in days) >= 0.6 * len(days)


def _series(key: str, entries: list[Entry], today: date_type) -> Series:
    amounts = [e.amount for e in entries]
    before = median(amounts[:-1])
    fixed = _near(amounts[:-1], before, 0.02) == 1
    s = Series(key, entries, amount=amounts[-1] if fixed else median(amounts[-3:]), day=round(median(e.date.day for e in entries)))
    if fixed and abs(amounts[-1] - before) > 0.05 * before:
        s.was = before
    this_month = period_key_for(today)
    due = today.replace(day=min(s.day, monthrange(today.year, today.month)[1]))
    # A bill for the 1st is sometimes paid on the 30th before.
    if s.last.month == this_month or (due - s.last.date).days < 20:
        s.status = "paid"
    elif today > due + timedelta(days=GRACE_DAYS) or s.last.month < shift_period_key(this_month, -1):
        s.status = "missing"
    return s


def find(entries: list[Entry], today: date_type, skip: Iterable[str] = ()) -> list[Series]:
    """Every monthly series as it looked on that day, largest first."""
    this_month, skip = period_key_for(today), set(skip)
    since = shift_period_key(this_month, -WINDOW_MONTHS)
    recent = [e for e in entries if e.month >= since and e.date <= today]
    groups: dict[tuple, list[Entry]] = {}
    for e in recent:
        if len(e.base) >= 3:
            groups.setdefault((e.kind, e.base, e.category), []).append(e)

    out, used = [], set()

    def add(key: str, found: list[Entry]) -> None:
        used.update(e.id for e in found)
        if key not in skip:
            out.append(_series(key, found, today))

    def by_amount(prefix: str, rest: list[Entry]) -> None:
        amounts: dict[float, list[Entry]] = {}
        for e in rest:
            amounts.setdefault(round(e.amount, 2), []).append(e)
        for amount, same in amounts.items():
            if _is_monthly(same, this_month):
                add(f"{prefix}|{amount:.2f}", same)

    for (kind, base, category), found in groups.items():
        key = f"{kind}|{base}|{category}"
        if _is_monthly(found, this_month):
            add(key, found)
        else:
            by_amount(key, found)  # two loans written the same way, say
    # A salary often reads differently every month, but the amount is the same.
    by_amount("income", [e for e in recent if e.kind == "income" and e.id not in used])
    return sorted(out, key=lambda s: (-s.amount, s.key))
