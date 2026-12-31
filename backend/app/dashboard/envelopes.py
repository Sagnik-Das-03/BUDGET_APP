"""Envelopes: each category's goal for the month, what's gone out of it, and
what's safe to spend. The month's budget is the median income of the 6 full
months before (calculations.income_base) and goals are a percent of it, so
they follow income. Each month starts fresh at its goal; what was left
unspent is tracked month by month rather than carried over.

A goal on a spending category is a cap (going over is bad); one on a set-aside
category (Savings, Investments...) is a target (reaching it is good), as in
calculations.budget_vs_actual."""
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.dashboard import calculations as calc, goal_math
from app.dashboard.calculations import MONTH, _period_buckets, _sums, period_key_for
from app.dashboard.ranges import period_end, period_start
from app.models import Budget
from app.repositories.budgets import BudgetRepository

HISTORY_MONTHS = 12


def _month_keys(before: str, count: int) -> list[str]:
    """The `count` months before `before`, oldest first."""
    keys, start = [], period_start(before)
    for _ in range(count):
        start = period_start(period_key_for(start - timedelta(days=1)))
        keys.append(period_key_for(start))
    return list(reversed(keys))


def _spent(session: Session, first: str, last: str) -> dict[str, dict[str, float]]:
    """{month: {category: what went out}} from the start of `first` to the end
    of `last`, refunds taken off (calculations._sums)."""
    out: dict[str, dict[str, float]] = {}
    for s in _sums(session, period_start(first), period_end(last), per=MONTH):
        if not s.income:
            by = out.setdefault(period_key_for(period_start(s.key)), {})
            by[s.category.name] = by.get(s.category.name, 0.0) + s.total
    return out


def _goals(session: Session, key: str, base: Optional[float]) -> dict[str, tuple[Budget, float]]:
    return {name: (b, goal_math.goal_amount(b, base)) for name, b in BudgetRepository(session).rows_for_period(key).items()}


def _unspent(goals: dict[str, tuple[Budget, float]], spent: dict[str, float], caps: set[str]) -> tuple[float, float]:
    """What the spending envelopes had left at the end of a month, and how far
    the overspent ones went over."""
    left = over = 0.0
    for name, (_, goal) in goals.items():
        if name in caps and goal > 0:
            rest = goal - spent.get(name, 0.0)
            left, over = left + max(rest, 0.0), over + max(-rest, 0.0)
    return round(left, 2), round(over, 2)


def view(session: Session, today: Optional[date] = None) -> dict:
    """Each envelope this month: its goal, what went out of it (refunds taken
    off), what's left, and for spending what's left shared over the days left,
    today included. Safe to spend is what the spending envelopes have left
    together; `net_left` the same with the overspent ones taken off (below 0:
    over in all). Spending in a category without a goal is counted apart. Last
    month's figures and the last 12 months' unspent use each month's own goals
    and budget."""
    today = today or date.today()
    this = period_key_for(today)
    history = _month_keys(this, HISTORY_MONTHS)
    # Every budget needed, from one load: each month's looks at the 6 before it.
    first_base_month = _month_keys(history[0], goal_math.BASE_MONTHS)[0]
    buckets = _period_buckets(session, period_key_for, period_start(first_base_month), period_start(this) - timedelta(days=1))
    bases = {k: goal_math.income_base(session, k, buckets) for k in [*history, this]}
    median = {k: (b["median"] if b else None) for k, b in bases.items()}
    spent = _spent(session, history[0], this)
    categories = {c.name: c for c in calc._categories(session).values()}
    caps = {name for name, c in categories.items() if c.counts_as_expense and not c.is_transfer}

    goals = _goals(session, this, median[this])
    last_key = history[-1]
    last_goals = _goals(session, last_key, median[last_key])
    days_left = (period_end(this) - today).days + 1
    rows = []
    for name, (budget, goal) in sorted(goals.items(), key=lambda kv: -kv[1][1]):
        if goal <= 0:
            continue
        out = round(spent.get(this, {}).get(name, 0.0), 2)
        left = round(goal - out, 2)
        cap = name in caps
        last_goal = last_goals.get(name, (None, 0.0))[1]
        last_out = spent.get(last_key, {}).get(name, 0.0)
        rows.append({
            "category": name, "color": categories[name].color_hex if name in categories else None,
            "kind": "cap" if cap else "target", "percent": budget.goal_percent, "goal": goal, "spent": out, "left": left,
            "per_day": round(max(left, 0.0) / days_left, 2) if cap else None,
            "last_month": {"goal": last_goal, "spent": round(last_out, 2), "left": round(last_goal - last_out, 2)}
            if last_goal > 0 else None,
        })
    planned = {r["category"] for r in rows}
    unplanned = sum(v for name, v in spent.get(this, {}).items() if name in caps and name not in planned)
    safe = round(sum(max(r["left"], 0.0) for r in rows if r["kind"] == "cap"), 2)
    # What the spending envelopes have left, the overspent ones taken off: under (+) or over (-) together.
    net = round(sum(r["left"] for r in rows if r["kind"] == "cap"), 2)
    goals_total = round(sum(r["goal"] for r in rows), 2)
    unspent = []
    for k in history:
        left, over = _unspent(_goals(session, k, median[k]), spent.get(k, {}), caps)
        unspent.append({"period_key": k, "unspent": left, "over": over})
    base = bases[this]
    return {
        "period_key": this, "base": base, "days_left": days_left, "envelopes": rows,
        "goals_total": goals_total, "assigned_percent": round(goals_total / base["median"] * 100, 1) if base and base["median"] else None,
        "unassigned": round(base["median"] - goals_total, 2) if base else None,
        "safe_to_spend": safe, "safe_per_day": round(safe / days_left, 2), "net_left": net,
        "unplanned_spent": round(unplanned, 2),
        "unspent": unspent, "unspent_total": round(sum(u["unspent"] for u in unspent), 2),
    }


def adopt_percents(session: Session, today: Optional[date] = None) -> int:
    """Goals saved as amounts become percents of their month's budget, once,
    so they follow income from then on; a fixed one stays its amount. Nothing changes while there isn't
    enough history for a budget. How many changed."""
    this = period_key_for(today or date.today())
    changed, bases = 0, {}
    for budget in BudgetRepository(session).list():
        if budget.goal_percent is not None or budget.fixed or budget.goal_amount <= 0:
            continue
        key = budget.period_key or this
        if key not in bases:
            found = goal_math.income_base(session, key)
            bases[key] = found["median"] if found else None
        if bases[key]:
            budget.goal_percent = round(budget.goal_amount / bases[key] * 100, 4)  # 4: it comes back to the same amount
            changed += 1
    if changed:
        session.flush()
    return changed
