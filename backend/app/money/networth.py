"""Net worth: what the bank accounts hold, plus what was put into investments,
minus what is owed. Shown per profile on the All profiles page.

- Bank: the tracked accounts (app/money/balances.py). A profile with none
  tracked records only part of its money, so it has no net worth.
- Put into investments: the Investments group's total up to that day, the
  same figure as its Dashboard tile over all time. What was paid in, not what
  it is worth now: no growth, no losses.
- Owed: each loan or card from what was typed in on a day, like a balance.
  Expense rows in its category (an EMI, a card's bill) pay it down after that
  day, and before it the same rows are added back. Never below zero.
"""
from datetime import date as date_type, datetime, timezone
from typing import Optional

from sqlalchemy import and_, delete, func, or_, select
from sqlalchemy.orm import Session

from app.dashboard import calculations as calc
from app.money import balances
from app.models import Category, Debt, DebtCheck, Transaction, TransactionType


class DebtError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _paid(session: Session, debt: Debt, *where) -> float:
    """Expense rows in the debt's category that match: what was paid towards it."""
    if not debt.category:
        return 0.0
    total = session.scalar(select(func.coalesce(func.sum(Transaction.amount), 0)).where(
        Transaction.category_id == select(Category.id).where(Category.name == debt.category).scalar_subquery(),
        Transaction.transaction_type == TransactionType.expense,
        Transaction.deleted_at.is_(None), *where))
    return float(total or 0)


def _checks(session: Session, debt_id: int) -> list[DebtCheck]:
    return list(session.scalars(select(DebtCheck).where(DebtCheck.debt_id == debt_id).order_by(DebtCheck.date)))


def owed_on(session: Session, debt: Debt, day: date_type, checks: Optional[list[DebtCheck]] = None) -> Optional[float]:
    """At the end of `day`: the last amount typed in before it, less what was paid
    since; or the first one after it, plus what was paid in between."""
    checks = _checks(session, debt.id) if checks is None else checks
    if not checks:
        return None
    before = [c for c in checks if c.date <= day]
    if before:
        c = before[-1]
        paid = _paid(session, debt, Transaction.date <= day, or_(
            Transaction.date > c.date, and_(Transaction.date == c.date, Transaction.created_at > c.created_at)))
        return round(max(0.0, c.owed - paid), 2)
    c = checks[0]
    paid = _paid(session, debt, Transaction.date > day, or_(
        Transaction.date < c.date, and_(Transaction.date == c.date, Transaction.created_at <= c.created_at)))
    return round(c.owed + paid, 2)


def put_in(session: Session, day: date_type) -> float:
    """Paid into the Investments group up to the end of `day`."""
    return calc.totals(session, None, day)["sip"]


def worth_on(session: Session, day: date_type) -> Optional[dict]:
    """Net worth at the end of `day` and what makes it up; None without a tracked bank account."""
    bank = [b for a in balances.tracked(session) if (b := balances.balance_on(session, a.id, day)) is not None]
    if not bank:
        return None
    owed = sum(o for d in session.scalars(select(Debt)) if (o := owed_on(session, d, day)) is not None)
    invested = put_in(session, day)
    bank_total = sum(bank)
    return {"total": round(bank_total + invested - owed, 2), "bank": round(bank_total, 2),
            "invested": round(invested, 2), "owed": round(owed, 2)}


def on_months(session: Session, months: list[str], today: Optional[date_type] = None) -> list[Optional[float]]:
    """Net worth at the end of each "YYYY-MM" (today for this month), for the All
    profiles chart. None before the profile's first row, and for months to come."""
    today = today or date_type.today()
    first = session.scalar(select(func.min(Transaction.date)).where(Transaction.deleted_at.is_(None)))
    out = []
    for m in months:
        y, mo = int(m[:4]), int(m[5:7])
        end = min(today, balances.month_end(y, mo))
        counted = first is not None and first <= end and (y, mo) <= (today.year, today.month)
        worth = worth_on(session, end) if counted else None
        out.append(worth["total"] if worth else None)
    return out


def debts(session: Session, today: Optional[date_type] = None) -> list[dict]:
    """Each loan or card, with what is owed now and the last amount typed in."""
    today = today or date_type.today()
    out = []
    for d in session.scalars(select(Debt).order_by(Debt.name)):
        checks = _checks(session, d.id)
        last = checks[-1] if checks else None
        out.append({"name": d.name, "category": d.category, "owed": owed_on(session, d, today, checks),
                    "checked": {"date": last.date.isoformat(), "owed": last.owed} if last else None})
    return out


def _debt(session: Session, name: str) -> Debt:
    debt = session.scalar(select(Debt).where(Debt.name == name))
    if debt is None:
        raise DebtError(404, f"No loan or card called {name}.")
    return debt


def save(session: Session, name: str, day: date_type, owed: float, category: Optional[str]) -> dict:
    """A loan or card, with what was owed on a day; a new name adds one."""
    if day > date_type.today():
        raise DebtError(400, "That day hasn't happened yet.")
    if owed < 0:
        raise DebtError(400, "What's owed can't be below zero.")
    debt = session.scalar(select(Debt).where(Debt.name == name))
    if debt is None:
        debt = Debt(name=name)
        session.add(debt)
    debt.category = category or None
    session.flush()
    same = session.scalar(select(DebtCheck).where(DebtCheck.debt_id == debt.id, DebtCheck.date == day))
    now = datetime.now(timezone.utc).replace(tzinfo=None)  # as the rows' created_at: UTC
    if same:
        same.owed, same.created_at = round(owed, 2), now
    else:
        session.add(DebtCheck(debt_id=debt.id, date=day, owed=round(owed, 2), created_at=now))
    session.flush()
    return {"name": debt.name, "category": debt.category, "date": day.isoformat(), "owed": round(owed, 2)}


def remove(session: Session, name: str) -> None:
    """Paid off, or added by mistake: gone from net worth on every day."""
    debt = _debt(session, name)
    session.execute(delete(DebtCheck).where(DebtCheck.debt_id == debt.id))
    session.delete(debt)
    session.flush()
