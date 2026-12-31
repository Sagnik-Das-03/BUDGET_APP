"""The monthly budget (the median income of the months before) and what each
goal comes to in it, how far spending is against them, and goals suggested
from history."""
from datetime import date as date_type, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.utils import period_key_for
from app.dashboard.calculations import MONTH, _period_buckets, _sums, by_category, totals
from app.dashboard.ranges import period_end, period_start
from app.models import Category
from app.repositories.budgets import BudgetRepository
from app.repositories.savings_goal import SavingsGoalRepository


BASE_MONTHS = 6  # the monthly budget looks at this many full months before
BASE_MIN_MONTHS = 3  # with fewer months that have anything in them, there is no budget yet
_ASK = object()


def _median(values: list[float]) -> float:
    values, mid = sorted(values), len(values) // 2
    return values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2


def income_base(session: Session, period_key: str, buckets: Optional[dict] = None) -> Optional[dict]:
    """The monthly budget for a month: the median income of the BASE_MONTHS
    full months before it, so a bonus or a month without salary doesn't move
    it; the average is given beside it. Only months with anything in them
    count (a month before the profile began isn't a month without income),
    and with fewer than BASE_MIN_MONTHS of them there is no budget yet (None).
    `buckets`: monthly totals already loaded (_period_buckets)."""
    start = period_start(period_key)
    keys = []
    for _ in range(BASE_MONTHS):
        start = period_start(period_key_for(start - timedelta(days=1)))
        keys.append(period_key_for(start))
    if buckets is None:
        buckets = _period_buckets(session, period_key_for, start, period_start(period_key) - timedelta(days=1))
    months = [{"period_key": k, "income": round(buckets[k]["income"], 2)} for k in reversed(keys) if k in buckets]
    if len(months) < BASE_MIN_MONTHS:
        return None
    incomes = [m["income"] for m in months]
    return {"median": round(_median(incomes), 2), "average": round(sum(incomes) / len(incomes), 2), "months": months}


def goal_amount(budget, base: Optional[float]) -> float:
    """What a goal comes to: its percent of the month's budget, or the amount
    saved with it while there's no budget (or no percent). A fixed goal has no
    percent, so it is always its amount."""
    if budget.goal_percent is not None and base:
        return round(base * budget.goal_percent / 100, 2)
    return budget.goal_amount


def budget_goals(session: Session, period_key: str, base=_ASK) -> dict[str, float]:
    """{category: amount} for a month, goals in percent following that month's
    budget (income_base). `base`: the budget, when the caller has it."""
    rows = BudgetRepository(session).rows_for_period(period_key)
    if base is _ASK:
        found = income_base(session, period_key) if any(b.goal_percent is not None for b in rows.values()) else None
        base = found["median"] if found else None
    return {name: goal_amount(b, base) for name, b in rows.items()}


def budget_vs_actual(session: Session, period_key: str) -> list[dict]:
    """One row per category with a goal or spending this period. `kind` says
    what the goal means, from the category's group: "cap" for spending
    (going over is bad) or "target" for money set aside - Savings,
    Investments, any non-spending group - where reaching it is good."""
    goals = budget_goals(session, period_key)
    actuals = {row["category"]: row["total"] for row in by_category(
        session, date_from=period_start(period_key), date_to=period_end(period_key), transaction_type="Expense")}
    spending = {c.name: c.counts_as_expense for c in session.scalars(select(Category))}
    categories = set(goals) | set(actuals)
    return sorted(
        [{"category": c, "goal": goals.get(c, 0.0), "actual": actuals.get(c, 0.0),
          "kind": "cap" if spending.get(c, True) else "target"} for c in categories],
        key=lambda r: r["category"],
    )


def savings_goal_progress(session: Session, period_key: str, warning_threshold: float = 0.7) -> Optional[dict]:
    """Progress toward a Net Savings goal for the period - unlike budget_alerts()
    (where more spend is bad), here more is good: 'met' at >=100% of goal, 'behind'
    below warning_threshold (default 70%), 'warning' in between. Returns None if no
    goal is set for this period."""
    goal_repo = SavingsGoalRepository(session)
    goal = goal_repo.for_period(period_key)
    if goal is None or goal <= 0:
        return None
    actual = totals(session, period_start(period_key), period_end(period_key))["net"]
    pct = actual / goal
    status = "met" if pct >= 1.0 else "warning" if pct >= warning_threshold else "behind"
    return {"goal": goal, "actual": round(actual, 2), "pct": round(pct, 4), "status": status}


def budget_alerts(session: Session, period_key: str, warning_threshold: float = 0.9) -> list[dict]:
    """Categories with a goal set (goal > 0) worth a banner this period. For a
    spending cap: 'warning' from warning_threshold (default 90%), 'critical' at
    100% or more. For a savings/investment target (see budget_vs_actual's
    `kind`), going over is good news, so it only ever gets 'met' at 100% or
    more - falling short mid-month isn't flagged, since the month isn't over."""
    rows = budget_vs_actual(session, period_key)
    alerts = []
    for row in rows:
        if row["goal"] <= 0:
            continue
        pct = row["actual"] / row["goal"]
        if row["kind"] == "target":
            if pct < 1.0:
                continue
            status = "met"
        elif pct < warning_threshold:
            continue
        else:
            status = "critical" if pct >= 1.0 else "warning"
        alerts.append({
            "category": row["category"], "goal": row["goal"], "actual": row["actual"],
            "pct": round(pct, 4), "status": status, "kind": row["kind"],
        })
    alerts.sort(key=lambda r: -r["pct"])
    return alerts


def _tidy_up(amount: float) -> float:
    """Up to a round figure: 37 -> 40, 612 -> 650, 4,120 -> 4,200, 23,100 -> 23,500."""
    step = 10 if amount < 100 else 50 if amount < 1000 else 100 if amount < 10000 else 500
    return float(-(-amount // step) * step)


def budget_suggestions(session: Session, months: int = 6, min_months: int = 4,
                       today: Optional[date_type] = None) -> list[dict]:
    """A monthly budget per spending category from its own history: the median
    month of the last `months` full months, a month without any counting as
    zero, rounded up to a tidy figure. Only for categories with spending in at
    least `min_months` of them, so the median is a month that really happened
    and a one-off doesn't become a budget."""
    this_month_start = period_start(period_key_for(today or date_type.today()))
    keys, start = [], this_month_start
    for _ in range(months):
        start = period_start(period_key_for(start - timedelta(days=1)))
        keys.append(period_key_for(start))
    per_cat: dict[str, dict[str, float]] = {}
    for s in _sums(session, start, this_month_start - timedelta(days=1), per=MONTH):
        if s.spending:
            per_cat.setdefault(s.category.name, {})[s.key] = s.total
    goals = budget_goals(session, period_key_for(this_month_start))
    out = []
    for name, by_month in per_cat.items():
        if len([v for v in by_month.values() if v > 0]) < min_months:
            continue
        values = sorted(by_month.get(k, 0.0) for k in keys)
        mid = len(values) // 2
        typical = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
        out.append({"category": name, "suggested": _tidy_up(typical), "typical": round(typical, 2),
                    "months_with_spending": len([v for v in by_month.values() if v > 0]), "months": months,
                    "current_goal": goals.get(name)})
    out.sort(key=lambda r: -r["suggested"])
    return out
