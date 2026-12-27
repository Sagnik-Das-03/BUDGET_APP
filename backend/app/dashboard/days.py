"""What was spent on each day of a year, for the calendar that goes from green
to red. A day is compared with a usual one of your own, and monthly bills are
kept apart: with them in, every rent day would be red."""
from calendar import monthrange
from collections import defaultdict
from datetime import date as date_type, timedelta
from statistics import median
from typing import Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.dashboard import recurring
from app.dashboard.recurring import Entry
from app.models import Category, Transaction, TransactionType
from app.core.utils import period_key_for, shift_period_key

USUAL_DAYS = 365
EDGE = timedelta(days=7)  # a week over New Year needs days from both years


def _month_end(month: str) -> date_type:
    year, number = int(month[:4]), int(month[5:])
    return date_type(year, number, monthrange(year, number)[1])


def bill_ids(entries: list[Entry], start: date_type, end: date_type, today: date_type, skip: Iterable[str] = ()) -> set[int]:
    """The bills between two days, also ones that have stopped since: what
    looked monthly in any of those months, or soon after, when a new one had
    been paid often enough to tell."""
    ids, month = set(), period_key_for(start)
    last = min(shift_period_key(period_key_for(end), recurring.WINDOW_MONTHS - 1), period_key_for(today))
    while month <= last:
        for series in recurring.find(entries, min(_month_end(month), today), skip):
            if series.last.kind == "bill":
                ids.update(e.id for e in series.entries)
        month = shift_period_key(month, 1)
    return ids


def _usual(per_day: Iterable[float]) -> Optional[float]:
    """A usual day: the median of the days that had spending (bills left out),
    over the USUAL_DAYS up to the last day shown (today in this year). Each
    day on the calendar is coloured by how it compares with it."""
    amounts = [v for v in per_day if v > 0]
    return round(median(amounts), 2) if amounts else None


def _due(entries: list[Entry], today: date_type, skip: Iterable[str]) -> list[dict]:
    """Bills still to come this month. One that is late is expected tomorrow."""
    last = _month_end(period_key_for(today)).day
    if today.day == last:
        return []
    return [{"date": today.replace(day=min(max(s.day, today.day + 1), last)), "name": s.name, "amount": round(s.amount, 2)}
            for s in recurring.find(entries, today, skip) if s.last.kind == "bill" and s.status == "due"]


def by_day(session: Session, year: int, today: Optional[date_type] = None) -> dict:
    today = today or date_type.today()
    start, end = date_type(year, 1, 1) - EDGE, date_type(year, 12, 31) + EDGE
    # A whole year back from the last day shown, so January has a usual day too.
    until = min(date_type(year, 12, 31), today)
    since = until - timedelta(days=USUAL_DAYS - 1)
    # Bills are told from the months before and after the days shown.
    entries = recurring.load(session, today=min(start, since), until=_month_end(shift_period_key(period_key_for(end), recurring.WINDOW_MONTHS)))
    skip = recurring.ignored(session)
    spending = [e for e in entries if e.kind == "bill"]
    bills = bill_ids(entries, min(start, since), end, today, skip)
    first = session.scalar(select(func.min(Transaction.date)).join(Category).where(
        Transaction.deleted_at.is_(None), Transaction.transaction_type == TransactionType.expense, Category.counts_as_expense.is_(True),
        Category.is_transfer.is_(False)))

    days = defaultdict(lambda: {"spent": 0.0, "bills": 0.0, "items": []})
    everyday, everything = defaultdict(float), defaultdict(float)
    for e in spending:
        bill = e.id in bills
        if since <= e.date <= until:
            everything[e.date] += e.amount
            if not bill:
                everyday[e.date] += e.amount
        if start <= e.date <= end:
            day = days[e.date]
            day["bills" if bill else "spent"] += e.amount
            day["items"].append({"name": e.description, "category": e.category, "amount": round(e.amount, 2), "bill": bill})
    for day in days.values():
        day["spent"], day["bills"] = round(day["spent"], 2), round(day["bills"], 2)
        day["items"].sort(key=lambda i: -i["amount"])
    return {
        "today": today,
        "first": first or today,
        "usual": _usual(everyday.values()),
        "usual_with_bills": _usual(everything.values()),
        "days": [{"date": d, **days[d]} for d in sorted(days)],
        "due": _due(entries, today, skip) if year == today.year else [],
    }
