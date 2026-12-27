"""Where this month is heading: what is already spent, plus the bills still to
come, plus everyday spending for the days left. How far off that usually is gets
measured by making the same forecast for past months, as of the same day."""
from calendar import monthrange
from datetime import date as date_type
from math import ceil
from statistics import median
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.dashboard import calculations as calc
from app.dashboard import recurring
from app.dashboard.recurring import Entry, Series
from app.core.utils import period_key_for, shift_period_key

HISTORY_MONTHS = 3
MIN_HISTORY = 2
CHECKED_MONTHS = 6
MIN_CHECKED = 3
# What the oldest of those forecasts looks back on, for its bills or its usual months.
MONTHS_BACK = max(CHECKED_MONTHS + max(recurring.WINDOW_MONTHS, HISTORY_MONTHS), recurring.OCCASIONAL_MONTHS)
OVER_BY = 1.05  # a budget has to be missed by this much to be worth a warning


def _days_in(month: str) -> int:
    return monthrange(int(month[:4]), int(month[5:]))[1]


def _history(entries: list[Entry], month: str) -> list[str]:
    """The full months before this one that can be learned from. One the data
    only starts halfway through doesn't count."""
    if not entries:
        return []
    first = entries[0].date
    start = first.strftime("%Y-%m") if first.day <= 7 else shift_period_key(first.strftime("%Y-%m"), 1)
    return [m for m in (shift_period_key(month, -n) for n in range(1, HISTORY_MONTHS + 1)) if m >= start]


def project(entries: list[Entry], today: date_type, skip: Iterable[str] = ()) -> Optional[dict]:
    """The forecast as it would have been on that day; later entries are only
    used if they are in this month already (a bill entered ahead).

    expected spending = spent so far + bills still due + everyday spending to come.
    Everyday spending to come, per category: the median, over the last
    HISTORY_MONTHS full months, of what came after this day of the month
    (scaled to the days left), times a pace factor: 1 + (share of month gone) x
    (this month so far / usual so far - 1), that ratio held between 0.5 and 2.
    Bills (monthly, or every 3 or 12 months) are left out of it, and counted
    as due instead. Needs MIN_HISTORY full months; a month the data starts in
    after its 7th day doesn't count."""
    month = period_key_for(today)
    history = _history(entries, month)
    if len(history) < MIN_HISTORY:
        return None
    series = recurring.find(entries, today, skip)
    monthly = {e.id for s in series for e in s.entries}
    due = [s for s in series if s.status == "due"]
    # Paid every three or twelve months, and due now: insurance, a yearly plan.
    for o in recurring.find_occasional([e for e in entries if e.id not in monthly], today, skip):
        monthly.update(e.id for e in o.entries)  # not everyday spending either
        if o.status == "due":
            day = o.next_date.day if period_key_for(o.next_date) == month else today.day + 1
            due.append(Series(o.key, o.entries, amount=o.amount, day=day, status="due"))
    current = [e for e in entries if e.month == month]
    recent = [e for e in entries if e.kind == "bill" and (e.month in history or e.month == month)]
    spent = [e for e in current if e.kind == "bill"]

    days, left = _days_in(month), _days_in(month) - today.day
    part = today.day / days
    everyday: dict[str, float] = {}
    for category in {e.category for e in recent}:
        past = [e for e in recent if e.category == category and e.month != month and e.id not in monthly]
        # What usually still comes after this day. The middle month, not the
        # average: one flight doesn't make a habit.
        usual_rest = median(sum(e.amount for e in past if e.month == m and e.date.day > today.day)
                            * left / max(_days_in(m) - today.day, 1) for m in history)
        usual_so_far = median(sum(e.amount for e in past if e.month == m and e.date.day <= today.day) for m in history)
        if usual_so_far:
            # A faster or slower month counts for more as it goes on.
            this_month = sum(e.amount for e in spent if e.category == category and e.id not in monthly)
            usual_rest *= 1 + part * (min(max(this_month / usual_so_far, 0.5), 2) - 1)
        if usual_rest:
            everyday[category] = usual_rest

    def total(kind: str) -> tuple[float, float]:
        return sum(e.amount for e in current if e.kind == kind), sum(s.amount for s in due if s.last.kind == kind)

    (income, income_due), (aside, aside_due) = total("income"), total("set_aside")
    so_far, bills = total("bill")
    return {
        "month": month, "day": today.day, "days_left": left, "due": due, "everyday": everyday,
        "spent": so_far, "bills": bills, "everyday_total": sum(everyday.values()),
        "expenses": so_far + bills + sum(everyday.values()),
        "income": income + income_due, "income_due": income_due, "set_aside": aside + aside_due, "set_aside_due": aside_due,
    }


def _accuracy(entries: list[Entry], today: date_type, skip: Iterable[str]) -> Optional[dict]:
    """How far off it was as of this day of the month, in past months: the
    forecast made on the same day of each of the last CHECKED_MONTHS months
    against what was really spent. "Within" is the miss that 3 in 4 of
    them stayed inside (the 75th percentile). Needs MIN_CHECKED months."""
    misses = []
    for n in range(1, CHECKED_MONTHS + 1):
        month = shift_period_key(period_key_for(today), -n)
        then = date_type(int(month[:4]), int(month[5:]), min(today.day, _days_in(month)))
        guess = project([e for e in entries if e.date <= then], then, skip)
        if guess:
            misses.append(abs(guess["expenses"] - sum(e.amount for e in entries if e.month == month and e.kind == "bill")))
    if len(misses) < MIN_CHECKED:
        return None
    misses.sort()
    usual = ceil(0.75 * len(misses))
    return {"within": round(misses[usual - 1], 2), "times": usual, "checked": len(misses)}


def _line(entries: list[Entry], p: dict) -> dict:
    """Spending added up day by day: as it was, then as it is expected."""
    days = _days_in(p["month"])
    daily = [0.0] * (days + 1)
    for e in entries:
        if e.month == p["month"] and e.kind == "bill":
            daily[e.date.day] += e.amount
    spent, total = [], 0.0
    for day in range(1, p["day"] + 1):
        total += daily[day]
        spent.append(round(total, 2))
    if not p["days_left"]:
        return {"spent": spent, "expected": []}
    for s in p["due"]:
        if s.last.kind == "bill":
            daily[min(max(s.day, p["day"] + 1), days)] += s.amount
    expected = [round(total, 2)]
    for day in range(p["day"] + 1, days + 1):
        total += daily[day] + p["everyday_total"] / p["days_left"]
        expected.append(round(total, 2))
    return {"spent": spent, "expected": expected}


def _budgets(session: Session, p: dict) -> list[dict]:
    """Spending budgets that still hold today but won't at this rate:
    heading = spent so far + the category's expected everyday spending + its
    bills still due, warned about when heading > OVER_BY x the budget."""
    out = []
    for row in calc.budget_vs_actual(session, p["month"]):
        if row["kind"] != "cap" or row["goal"] <= 0 or row["actual"] > row["goal"]:
            continue
        heading = (row["actual"] + p["everyday"].get(row["category"], 0.0)
                   + sum(s.amount for s in p["due"] if s.last.kind == "bill" and s.last.category == row["category"]))
        if heading > OVER_BY * row["goal"]:
            out.append({"category": row["category"], "goal": row["goal"], "actual": row["actual"], "heading": round(heading, 2)})
    return sorted(out, key=lambda r: r["goal"] - r["heading"])


def due_out(s: Series) -> dict:
    return {"key": s.key, "name": s.name, "category": s.last.category, "amount": round(s.amount, 2), "day": s.day}


def month_end(session: Session, today: Optional[date_type] = None) -> dict:
    today = today or date_type.today()
    entries, skip = recurring.load(session, MONTHS_BACK, today), recurring.ignored(session)
    p = project(entries, today, skip)
    if p is None:
        return {"ready": False}
    income, expenses = p["income"], p["expenses"]
    money = ("spent", "bills", "everyday_total", "expenses", "income", "income_due", "set_aside", "set_aside_due")
    return {
        "ready": True, "month": p["month"], "days_left": p["days_left"], **{k: round(p[k], 2) for k in money},
        "savings_rate": round((income - expenses) / income, 4) if income else None,
        "bills_due": [due_out(s) for s in p["due"] if s.last.kind == "bill"],
        "accuracy": _accuracy(entries, today, skip) if p["days_left"] else None,
        "line": _line(entries, p), "over_budget": _budgets(session, p),
    }
