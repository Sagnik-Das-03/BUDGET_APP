"""Yearly set-aside funds: a cost that comes once a year (insurance, a yearly
fee), spread over the months before it, so that month isn't a shock.

Nothing is moved or kept aside: each fund only says how much a month it
takes and how far along it should be by now. Two kinds:
- found: bills paid about a year apart, twice or more (dashboard/recurring.py's
  find_occasional, every 12 months); its year starts at the last payment;
- added: typed in by the user (name, amount, the month and day it's due),
  kept per profile in an app setting; its year starts a year before it's due.

Save-up targets are the same once over: something to save for by a month
(a laptop by June), spread over the months from the day it was added. It
ends after that month.
"""
import json
import secrets
from calendar import monthrange
from dataclasses import asdict, dataclass
from datetime import date
from typing import Optional

from sqlalchemy.orm import Session

from app.dashboard import recurring
from app.repositories.app_settings import AppSettingRepository

ADDED_KEY = "yearly_costs"
TARGETS_KEY = "save_targets"


@dataclass
class Fund:
    key: str  # "added|<id>" or the found bill's key
    name: str
    amount: float
    monthly: float  # to put aside each month
    start: date  # when this year's saving began
    due: date
    saved: float  # how much should be aside by now
    months_left: int
    source: str  # found | added | target

    def out(self) -> dict:
        return {**asdict(self), "start": self.start.isoformat(), "due": self.due.isoformat()}


def _months(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def _on(year: int, month: int, day: int) -> date:
    return date(year, month, min(day, monthrange(year, month)[1]))


def next_due(month: int, day: int, today: date) -> date:
    """The next time it's due: this year, or next if that day has passed."""
    this_year = _on(today.year, month, day)
    return this_year if this_year >= today else _on(today.year + 1, month, day)


def fund(key: str, name: str, amount: float, start: date, due: date, today: date, source: str) -> Fund:
    """Saved so far grows by a month's share each month since the start: none in
    the month it was paid, all of it in the month it's due."""
    total = max(_months(start, due), 1)
    done = min(max(_months(start, today), 0), total)
    return Fund(key, name, round(amount, 2), round(amount / total, 2), start, due,
                round(amount * done / total, 2), total - done, source)


def added(session: Session) -> list[dict]:
    try:
        return list(json.loads(AppSettingRepository(session).get(ADDED_KEY) or "[]"))
    except ValueError:
        return []


def add(session: Session, name: str, amount: float, month: int, day: int = 1) -> dict:
    item = {"id": secrets.token_hex(4), "name": name, "amount": round(amount, 2), "month": month, "day": day}
    _save(session, [*added(session), item])
    return item


def remove(session: Session, item_id: str) -> bool:
    items = added(session)
    kept = [i for i in items if i["id"] != item_id]
    _save(session, kept)
    return len(kept) < len(items)


def _save(session: Session, items: list[dict], key: str = ADDED_KEY) -> None:
    AppSettingRepository(session).set(key, json.dumps(items, ensure_ascii=False))


# ---------- save-up targets ----------

def _targets_saved(session: Session) -> list[dict]:
    try:
        return list(json.loads(AppSettingRepository(session).get(TARGETS_KEY) or "[]"))
    except ValueError:
        return []


def add_target(session: Session, name: str, amount: float, due: date, today: Optional[date] = None) -> dict:
    """`due`: the first of the month it's needed by; it starts today."""
    today = today or date.today()
    if (due.year, due.month) < (today.year, today.month):
        raise ValueError("Pick this month or a later one.")
    item = {"id": secrets.token_hex(4), "name": name, "amount": round(amount, 2),
            "start": today.isoformat(), "due": date(due.year, due.month, 1).isoformat()}
    _save(session, [*_targets_saved(session), item], TARGETS_KEY)
    return item


def remove_target(session: Session, item_id: str) -> bool:
    items = _targets_saved(session)
    kept = [i for i in items if i["id"] != item_id]
    _save(session, kept, TARGETS_KEY)
    return len(kept) < len(items)


def targets(session: Session, today: Optional[date] = None) -> list[Fund]:
    """Each target still to come or due this month, soonest first. All of it
    by its month: a month's share from the one it was added in."""
    today = today or date.today()
    out = []
    for i in _targets_saved(session):
        start, due = date.fromisoformat(i["start"]), date.fromisoformat(i["due"])
        if (due.year, due.month) < (today.year, today.month):
            continue  # its month is over: it ended
        out.append(fund(f"target|{i['id']}", i["name"], i["amount"], start, due, today, "target"))
    return sorted(out, key=lambda f: f.due)


def funds(session: Session, today: Optional[date] = None) -> list[Fund]:
    """Every fund, soonest due first."""
    today = today or date.today()
    skip = set(recurring.ignored(session))
    found = [
        fund(o.key, o.name, o.amount, o.last.date, o.next_date, today, "found")
        for o in recurring.find_occasional(recurring.load(session, recurring.OCCASIONAL_MONTHS, today), today, skip)
        if o.every == 12 and o.last.kind == "bill" and o.key not in skip
    ]
    typed = []
    for i in added(session):
        due = next_due(i["month"], i["day"], today)
        typed.append(fund(f"added|{i['id']}", i["name"], i["amount"], _on(due.year - 1, due.month, due.day), due, today, "added"))
    return sorted(found + typed, key=lambda f: f.due)
