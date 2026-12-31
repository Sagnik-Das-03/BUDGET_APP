"""Patterns in the spending, shown beside the totals: unusually large ones,
steady or swinging categories, which days it falls on, needs and wants,
saving streaks, and a few big purchases or many small ones."""
from datetime import date as date_type, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.utils import period_key_for, shift_period_key
from app.dashboard.calculations import MONTH, _sums, _where, monthly_breakdown
from app.dashboard.ranges import period_start
from app.models import Category, Transaction, TransactionType


def detect_anomalies(session: Session, date_from: Optional[date_type], date_to: Optional[date_type],
                      min_multiple: float = 2.0, min_absolute_gap: float = 100.0,
                      min_history: int = 3, limit: int = 5) -> list[dict]:
    """Flags individual expense transactions in [date_from, date_to] that are
    unusually large relative to that category's OWN historical average
    (computed only from transactions strictly before date_from, so a category
    can't inflate its own baseline by including the very spike being
    flagged). Deliberately a plain statistical heuristic, not a model call -
    this is meant to render passively on every Dashboard load, and a local
    LLM call is far too slow (seconds to a minute) for that. A category needs
    at least min_history prior transactions before it gets a baseline at
    all, so a category with one or two data points can't flag everything in
    it as "unusual" relative to itself.

    Categories with counts_as_expense=False (SIP, Savings) are excluded
    entirely - those are money that's still yours (invested or saved), the
    same distinction _categorize_expense() draws for the KPIs, so a bigger
    SIP contribution is good news, not something to red-flag as unusual
    overspending."""
    before = date_from - timedelta(days=1) if date_from else None
    baselines = {s.category.name: s.total / s.count for s in _sums(session, None, before) if s.spending and s.count >= min_history}

    anomalies = []
    stmt = _where(select(Transaction.transaction_id, Transaction.date, Transaction.description, Transaction.amount, Category.name)
                  .join(Category), date_from, date_to)
    stmt = stmt.where(Transaction.transaction_type == TransactionType.expense, Category.counts_as_expense.is_(True))
    for t in session.execute(stmt):
        baseline = baselines.get(t.name)
        if not baseline or baseline <= 0:
            continue
        multiple = t.amount / baseline
        if multiple >= min_multiple and (t.amount - baseline) >= min_absolute_gap:
            anomalies.append({
                "transaction_id": t.transaction_id, "date": t.date.isoformat(), "description": t.description,
                "category": t.name, "amount": round(t.amount, 2),
                "category_avg": round(baseline, 2), "multiple": round(multiple, 2),
            })
    anomalies.sort(key=lambda a: -a["multiple"])
    return anomalies[:limit]


def _month_keys(start: date_type, end: date_type) -> list[str]:
    keys, key = [], period_key_for(start)
    while key <= period_key_for(end):
        keys.append(key)
        key = shift_period_key(key, 1)
    return keys


def category_volatility(session: Session, months: int = 6, min_months: int = 3) -> list[dict]:
    """Classifies each expense category as stable/moderate/volatile by the
    coefficient of variation (stdev / mean) of its monthly totals over the
    last `months` FULLY-ELAPSED calendar months (the current, in-progress
    month is excluded so its necessarily-partial total doesn't read as a
    sudden drop). A category needs at least `min_months` of those months with
    any spending at all before it's judged - one or two data points can't
    say anything about consistency. Once judged, a month with nothing spent
    counts as 0 (a category bought every other month isn't stable), from
    the first month the profile has any spending in. A low CoV (stable) is a good candidate
    for a tight fixed budget goal; a high CoV (volatile) swings too much
    month to month for a single number to mean much - it needs a bigger
    cushion or shouldn't be budgeted as a fixed amount at all."""
    this_month_start = period_start(period_key_for(date_type.today()))
    window_start = this_month_start
    for _ in range(months):
        window_start = period_start(period_key_for(window_start - timedelta(days=1)))
    window_end = this_month_start - timedelta(days=1)

    per_cat_month: dict[str, dict[str, float]] = {}
    for s in _sums(session, window_start, window_end, per=MONTH):
        if s.spending:
            per_cat_month.setdefault(s.category.name, {})[s.key] = s.total
    seen = sorted({k for totals in per_cat_month.values() for k in totals})
    window = [k for k in _month_keys(window_start, window_end) if seen and k >= seen[0]]

    results = []
    for cat, month_totals in per_cat_month.items():
        if sum(v > 0 for v in month_totals.values()) < min_months:
            continue
        values = [month_totals.get(k, 0.0) for k in window]
        mean = sum(values) / len(values)
        variance = sum((v - mean) ** 2 for v in values) / len(values)
        stdev = variance ** 0.5
        cov = stdev / mean if mean else 0.0
        status = "volatile" if cov >= 0.5 else "moderate" if cov >= 0.2 else "stable"
        results.append({
            "category": cat, "months_observed": len(values), "avg_monthly": round(mean, 2),
            "stdev": round(stdev, 2), "coefficient_of_variation": round(cov, 4), "status": status,
        })
    results.sort(key=lambda r: -r["coefficient_of_variation"])
    return results


_DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def spending_pattern(session: Session, date_from: Optional[date_type] = None,
                      date_to: Optional[date_type] = None) -> dict:
    """Where DISCRETIONARY expense spending concentrates within a week (which
    day of the week) and within a month (which third of it) - a purely
    descriptive breakdown, no threshold beyond the essential/discretionary
    split itself (Category.is_essential, same flag and same "real expense"
    counts_as_expense gate as essential_vs_discretionary() above). Essential
    spending (rent, utility bills) is excluded on purpose: it's usually paid
    on a fixed date every month regardless of behavior, so including it would
    just make "early in the month" win by default and bury the actual
    behavioral pattern (a 'weekend spender' habit, say) this is meant to
    surface in the first place."""
    by_dow = {name: 0.0 for name in _DAY_NAMES}
    by_third = {"1st (days 1-10)": 0.0, "2nd (days 11-20)": 0.0, "3rd (days 21+)": 0.0}
    total = 0.0
    for s in _sums(session, date_from, date_to, per=Transaction.date):
        if not s.spending or s.category.is_essential:
            continue
        total += s.total
        by_dow[_DAY_NAMES[s.key.weekday()]] += s.total
        third_key = "1st (days 1-10)" if s.key.day <= 10 else "2nd (days 11-20)" if s.key.day <= 20 else "3rd (days 21+)"
        by_third[third_key] += s.total

    return {
        "by_day_of_week": [
            {"day": d, "total": round(by_dow[d], 2), "pct": round(by_dow[d] / total, 4) if total else 0.0}
            for d in _DAY_NAMES
        ],
        "by_month_third": [
            {"label": k, "total": round(v, 2), "pct": round(v / total, 4) if total else 0.0}
            for k, v in by_third.items()
        ],
    }


def essential_vs_discretionary(session: Session, date_from: Optional[date_type] = None,
                                date_to: Optional[date_type] = None) -> dict:
    """Splits real expense spending (counts_as_expense=True categories only -
    SIP/Savings are excluded the same way the Expenses KPI already excludes
    them) into essential (Category.is_essential=True - Rent/Utilities/etc by
    default) vs discretionary. is_essential is a user-editable judgment call
    (see Settings, and DEFAULT_CATEGORIES' seeded starting guess), not
    something this function determines on its own. Also breaks each side down
    by category (sorted by amount) so the UI can show which categories
    actually make up "essential" vs "discretionary", not just the two totals."""
    essential_by_cat: dict[str, float] = {}
    discretionary_by_cat: dict[str, float] = {}
    for s in _sums(session, date_from, date_to):
        if s.spending:
            (essential_by_cat if s.category.is_essential else discretionary_by_cat)[s.category.name] = s.total

    essential = sum(essential_by_cat.values())
    discretionary = sum(discretionary_by_cat.values())
    total = essential + discretionary

    def _rows(by_cat: dict[str, float]) -> list[dict]:
        return sorted(
            ({"category": name, "total": round(v, 2)} for name, v in by_cat.items()),
            key=lambda r: -r["total"],
        )

    return {
        "essential": round(essential, 2), "discretionary": round(discretionary, 2),
        "essential_pct": round(essential / total, 4) if total else 0.0,
        "discretionary_pct": round(discretionary / total, 4) if total else 0.0,
        "essential_categories": _rows(essential_by_cat),
        "discretionary_categories": _rows(discretionary_by_cat),
    }


def savings_streak(session: Session, as_of: Optional[date_type] = None) -> dict:
    """How many consecutive FULLY-ELAPSED months (most recent first, the
    current in-progress month excluded so a half-finished month doesn't
    falsely end a streak) have had a positive net - built on the same
    monthly_breakdown() data as the Dashboard's monthly savings-rate trend.
    Also reports the longest streak on record, for context on whether the
    current run is actually notable."""
    current_period_key = period_key_for(as_of or date_type.today())
    rows = sorted(
        (r for r in monthly_breakdown(session) if r["period_key"] < current_period_key),
        key=lambda r: r["period_key"],
    )

    current_streak = 0
    for r in reversed(rows):
        if r["net"] <= 0:
            break
        current_streak += 1

    best_streak = running = 0
    for r in rows:
        running = running + 1 if r["net"] > 0 else 0
        best_streak = max(best_streak, running)

    return {
        "current_streak_months": current_streak,
        "best_streak_months": best_streak,
        "months_observed": len(rows),
    }


def spend_concentration(session: Session, date_from: Optional[date_type] = None,
                         date_to: Optional[date_type] = None, top_n: int = 3) -> dict:
    """What share of real expense spending came from just the top_n largest
    single transactions in the period - flags whether a big period total is
    concentrated in a few big-ticket purchases (a one-off, less actionable)
    or spread across many small ones (an everyday-habits problem), which
    changes what you'd actually do about it. Complements the Largest Expense
    KPI, which only ever shows the single biggest transaction."""
    spending = [s for s in _sums(session, date_from, date_to) if s.spending]
    total = sum(s.total for s in spending)
    largest = _where(select(Transaction.amount).join(Category), date_from, date_to).where(
        Transaction.transaction_type == TransactionType.expense, Category.counts_as_expense.is_(True))
    top_sum = sum(session.scalars(largest.order_by(Transaction.amount.desc()).limit(top_n)))
    return {
        "top_n": top_n, "top_sum": round(top_sum, 2), "total": round(total, 2),
        "pct": round(top_sum / total, 4) if total else 0.0,
        "transaction_count": sum(s.count for s in spending),
    }
