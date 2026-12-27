"""What each account holds, worked out from a balance you typed in.

You type in what the bank says an account holds on a day (a BalanceCheck);
from there the app adds the money that came in and takes off what went out,
in both directions of time. Every row of the account counts, transfers and
SIP included: that money really left or reached the account.

An account is tracked only once it has a check, so a profile that records only
some of its money (one where you track what you sent and what was spent, not
everything that comes in) simply never gets one, and shows no balance. A newer
check corrects whatever was not recorded; when one is added, the app says how
far off its own figure was.

A balance is what the bank showed when you typed it in. Rows of that same day
already in the app then are in it; rows of that day added afterwards (the
evening's dinner) still change it. For an earlier day, that means the balance at
the end of it."""
from calendar import monthrange
from datetime import date as date_type, datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import and_, case, delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.utils import period_key_for
from app.models import Account, BalanceCheck, Transaction, TransactionType

MONTHS = 12


class BalanceError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def _sum(session: Session, account_id: int, *where) -> float:
    """Money in minus money out on this account, for the rows that match."""
    signed = case((Transaction.transaction_type == TransactionType.income, Transaction.amount), else_=-Transaction.amount)
    total = session.scalar(select(func.coalesce(func.sum(signed), 0)).where(
        Transaction.account_id == account_id, Transaction.deleted_at.is_(None), *where))
    return float(total or 0)


def _since(session: Session, c: BalanceCheck, upto: date_type) -> float:
    """What changed after the check, up to the end of `upto`: later days, and
    rows of its own day added after it was typed in."""
    return _sum(session, c.account_id, Transaction.date <= upto, or_(
        Transaction.date > c.date, and_(Transaction.date == c.date, Transaction.created_at > c.created_at)))


def _before(session: Session, c: BalanceCheck, day: date_type) -> float:
    """What the check already holds that happened after the end of `day`."""
    return _sum(session, c.account_id, Transaction.date > day, or_(
        Transaction.date < c.date, and_(Transaction.date == c.date, Transaction.created_at <= c.created_at)))


def _checks(session: Session, account_id: int) -> list[BalanceCheck]:
    return list(session.scalars(select(BalanceCheck).where(BalanceCheck.account_id == account_id)
                                .order_by(BalanceCheck.date)))


def balance_on(session: Session, account_id: int, day: date_type,
               checks: Optional[list[BalanceCheck]] = None) -> Optional[float]:
    """At the end of `day`: from the last check before it, or back from the first one after it."""
    checks = _checks(session, account_id) if checks is None else checks
    if not checks:
        return None
    before = [c for c in checks if c.date <= day]
    if before:
        return round(before[-1].balance + _since(session, before[-1], day), 2)
    return round(checks[0].balance - _before(session, checks[0], day), 2)


def _account(session: Session, name: str) -> Account:
    acct = session.scalar(select(Account).where(Account.name == name))
    if acct is None:
        raise BalanceError(404, f"No account called {name}.")
    return acct


def record(session: Session, account_name: str, day: date_type, balance: float) -> dict:
    """Keeps what the bank says, and says how far the app's own figure was from it."""
    if day > date_type.today():
        raise BalanceError(400, "That day hasn't happened yet.")
    acct = _account(session, account_name)
    checks = _checks(session, acct.id)
    others = [c for c in checks if c.date != day]
    expected = balance_on(session, acct.id, day, others)
    since = max((c.date for c in others if c.date < day), default=None)
    same = next((c for c in checks if c.date == day), None)
    now = datetime.now(timezone.utc).replace(tzinfo=None)  # as the rows' created_at: UTC
    if same:
        same.balance, same.created_at = round(balance, 2), now
    else:
        session.add(BalanceCheck(account_id=acct.id, date=day, balance=round(balance, 2), created_at=now))
    session.flush()
    return {"account": acct.name, "date": day.isoformat(), "balance": round(balance, 2), "expected": expected,
            "off": None if expected is None else round(balance - expected, 2),
            "since": since.isoformat() if since else None}


def clear(session: Session, account_name: str) -> int:
    """Stops tracking this account's balance."""
    acct = _account(session, account_name)
    return session.execute(delete(BalanceCheck).where(BalanceCheck.account_id == acct.id)).rowcount


def tracked(session: Session) -> list[Account]:
    """The accounts with a balance typed in."""
    return list(session.scalars(select(Account).where(Account.id.in_(select(BalanceCheck.account_id))).order_by(Account.name)))


def month_end(year: int, month: int) -> date_type:
    return date_type(year, month, monthrange(year, month)[1])


def _month_ends(first: date_type, today: date_type) -> list[date_type]:
    """The end of each month from `first`'s to last month's, then today."""
    out, y, m = [], first.year, first.month
    while (y, m) < (today.year, today.month):
        out.append(date_type(y, m, monthrange(y, m)[1]))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out + [today]


def overview(session: Session, today: Optional[date_type] = None, months: int = MONTHS) -> dict:
    """Each tracked account now and at each month's end, and their total."""
    today = today or date_type.today()
    oldest = date_type(today.year, today.month, 1)
    for _ in range(months - 1):
        oldest = (oldest - timedelta(days=1)).replace(day=1)
    accounts, series = [], []
    for acct in session.scalars(select(Account).order_by(Account.name)):
        checks = _checks(session, acct.id)
        if not checks:
            continue
        first_row = session.scalar(select(func.min(Transaction.date)).where(
            Transaction.account_id == acct.id, Transaction.deleted_at.is_(None)))
        start = max(oldest, min(first_row or checks[0].date, checks[0].date))
        points = [{"date": d.isoformat(), "month": period_key_for(d), "balance": balance_on(session, acct.id, d, checks)}
                  for d in _month_ends(start, today)]
        last = checks[-1]
        accounts.append({"account": acct.name, "balance": balance_on(session, acct.id, today, checks),
                         "checked": {"date": last.date.isoformat(), "balance": last.balance},
                         "checks": len(checks)})
        series.append({"account": acct.name, "points": points})
    total = round(sum(a["balance"] for a in accounts), 2) if accounts else None
    return {"accounts": accounts, "total": total, "series": series}


def total_now(session: Session) -> Optional[float]:
    """For All profiles: what this profile's tracked accounts hold, or None if none is tracked."""
    return overview(session, months=1)["total"]
