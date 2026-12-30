"""Bills coming up in the next few days and not paid yet, found from what
repeats (dashboard/recurring.py). The phone writes them to a file after each
refresh (write_for_phone), and its morning reminder reads that file, so a
reminder needs neither the server nor Python running at that moment."""
import json
import logging
from calendar import monthrange
from datetime import date as date_type, timedelta
from pathlib import Path
from typing import Iterable

from sqlalchemy.orm import Session

from app.core.db import session_for
from app.dashboard import recurring
from app.money import currency

logger = logging.getLogger(__name__)

DAYS = 7  # how far ahead


def _on(year: int, month: int, day: int) -> date_type:
    return date_type(year, month, min(day, monthrange(year, month)[1]))


def bills_due(session: Session, today: date_type, days: int = DAYS) -> list[dict]:
    """Bills due from today to `days` ahead, or past their day this month and
    not paid yet but still expected; soonest first. Not savings or income: a
    reminder is for money that has to go out."""
    until = today + timedelta(days=days)
    skip = recurring.ignored(session)
    out = []
    for s in recurring.find(recurring.load(session, today=today), today, skip):
        if s.last.kind != "bill" or s.status == "missing":
            continue
        this_month = _on(today.year, today.month, s.day)
        if s.status == "due":
            due = this_month
        else:  # paid this month: next month's, if that is close
            nxt = _on(today.year + today.month // 12, today.month % 12 + 1, s.day)
            due = nxt
        if due <= until:
            out.append({"name": s.name, "amount": round(s.amount, 2), "due": due.isoformat(), "late": due < today})
    for o in recurring.find_occasional(recurring.load(session, recurring.OCCASIONAL_MONTHS, today=today), today, skip):
        if o.last.kind == "bill" and o.status in ("upcoming", "due") and o.next_date <= until:
            out.append({"name": o.name, "amount": o.amount, "due": o.next_date.isoformat(), "late": o.next_date < today})
    return sorted(out, key=lambda b: b["due"])


def write_for_phone(path: Path, profiles: Iterable[tuple[str, str]], today: date_type) -> None:
    """Each profile's bills_due, as {"written": day, "items": [{profile, symbol, grouping, ...}]}.
    A profile that fails is left out; the others still are written."""
    items = []
    for name, db_file in profiles:
        try:
            with session_for(db_file) as session:
                money = currency.get(session)  # the phone writes "₹15,000" with them
                items += [{"profile": name, "symbol": money.symbol, "grouping": money.grouping, **b}
                          for b in bills_due(session, today)]
        except Exception:
            logger.exception("Couldn't find the bills due for %r", name)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"written": today.isoformat(), "items": sorted(items, key=lambda b: b["due"])}), encoding="utf-8")
    tmp.replace(path)
