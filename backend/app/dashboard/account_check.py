"""What needs a look in each of an account's profiles, for the All profiles
page: repeating payments due soon or late, budgets used up or nearly, and
how long since the last transaction (a profile nobody imported into lately)."""
from calendar import monthrange
from datetime import date as date_type, timedelta
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.utils import period_key_for, shift_period_key
from app.dashboard import calculations as calc, recurring
from app.models import Transaction

SOON_DAYS = 7    # a repeating payment due within this many days is listed
STALE_DAYS = 10  # no transaction for longer: probably not imported lately


def _due_on(day: int, today: date_type) -> date_type:
    return today.replace(day=min(day, monthrange(today.year, today.month)[1]))


def repeating(session: Session, today: date_type) -> list[dict]:
    """Due within SOON_DAYS, or late: paid last month and not yet this one,
    past its day. Soonest first."""
    out = []
    last_month = shift_period_key(period_key_for(today), -1)
    for s in recurring.find(recurring.load(session, today=today), today, recurring.ignored(session)):
        due = _due_on(s.day, today)
        if s.status == "due" and due <= today + timedelta(days=SOON_DAYS):
            out.append({"name": s.name, "amount": round(s.amount, 2), "due": due.isoformat(), "late": due < today})
        elif s.status == "missing" and s.last.month == last_month:
            out.append({"name": s.name, "amount": round(s.amount, 2), "due": due.isoformat(), "late": True})
    return sorted(out, key=lambda r: r["due"])


def budgets(session: Session, today: date_type) -> list[dict]:
    """Spending budgets of this month used up or at 90% and more."""
    return [{"category": a["category"], "goal": a["goal"], "actual": a["actual"], "over": a["status"] == "critical"}
            for a in calc.budget_alerts(session, period_key_for(today)) if a["status"] in ("critical", "warning")]


def last_transaction(session: Session) -> Optional[date_type]:
    return session.scalar(select(func.max(Transaction.date)).where(Transaction.deleted_at.is_(None)))


def for_profile(session: Session, today: date_type) -> dict:
    last = last_transaction(session)
    return {"repeating": repeating(session, today), "budgets": budgets(session, today),
            "last_transaction": last.isoformat() if last else None,
            "stale": last is None or (today - last).days > STALE_DAYS}
