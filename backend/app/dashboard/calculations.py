"""All dashboard numbers come from here - pure DB queries, never a spreadsheet cell
(spec section 13). Used by both the in-app Dashboard API and sync/reports.py, so the
web UI and the generated sheet tabs can never disagree (spec feedback: 'keep everything in sync')."""
from dataclasses import dataclass
from datetime import date as date_type, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Category, CategoryGroup, Transaction, TransactionType, TransferLink
from app.repositories.budgets import BudgetRepository
from app.repositories.savings_goal import SavingsGoalRepository
from app.core.utils import day_key_for, period_key_for, shift_period_key, week_key_for, year_key_for
from typing import Optional


# Money moved between two of an account's profiles is neither income, spending
# nor saving, so no figure counts it (app/money/transfers.py).
NOT_TRANSFER = Transaction.category_id.not_in(select(Category.id).where(Category.is_transfer.is_(True)))


def _where(stmt, date_from: Optional[date_type] = None, date_to: Optional[date_type] = None):
    stmt = stmt.where(Transaction.deleted_at.is_(None), NOT_TRANSFER)
    if date_from:
        stmt = stmt.where(Transaction.date >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.date <= date_to)
    return stmt


MONTH = func.strftime("%Y-%m", Transaction.date)


def _categories(session: Session) -> dict[int, Category]:
    return {c.id: c for c in session.scalars(select(Category).options(joinedload(Category.group)))}


def moved(session: Session, date_from: Optional[date_type] = None, date_to: Optional[date_type] = None) -> dict:
    """Money moved in from and out to the account's other profiles: shown on
    its own line, never as income or spending. Money out that counts as saved
    (_saved_by_transfer) is in its savings line instead, not in both: what's
    left adds up each amount once."""
    stmt = select(Transaction.transaction_type, func.sum(Transaction.amount)).where(
        Transaction.deleted_at.is_(None), ~NOT_TRANSFER).group_by(Transaction.transaction_type)
    if date_from:
        stmt = stmt.where(Transaction.date >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.date <= date_to)
    sums = {kind: total for kind, total in session.execute(stmt)}
    saved = sum(total for _c, total, _n, _k in _saved_by_transfer(session, _categories(session), date_from, date_to, None))
    return {"moved_in": round(sums.get(TransactionType.income) or 0.0, 2),
            "moved_out": round((sums.get(TransactionType.expense) or 0.0) - saved, 2)}


def moved_by_month(session: Session) -> dict[str, dict]:
    """moved() for every month that has any: {"2026-06": {"moved_in": .., "moved_out": ..}}."""
    stmt = select(MONTH, Transaction.transaction_type, func.sum(Transaction.amount)).where(
        Transaction.deleted_at.is_(None), ~NOT_TRANSFER).group_by(MONTH, Transaction.transaction_type)
    out: dict[str, dict] = {}
    for month, kind, total in session.execute(stmt):
        side = out.setdefault(month, {"moved_in": 0.0, "moved_out": 0.0})
        side["moved_in" if kind == TransactionType.income else "moved_out"] = round(total or 0.0, 2)
    for _c, total, _n, month in _saved_by_transfer(session, _categories(session), None, None, MONTH):
        out[month]["moved_out"] = round(out[month]["moved_out"] - total, 2)  # counted as saved, as in moved()
    return out


def refund_categories(session: Session, categories: dict[int, Category]) -> set[int]:
    """Categories where money in is a refund: spending categories (not the
    income one, not the transfer one) where money comes back no more often,
    and no more of it, than goes out: each purchase can be refunded once, and
    never for more than it cost. A category made for income, like a "Salary"
    of your own, has its money in counted as income, as before."""
    totals: dict[int, list[float]] = {}  # purchases, refunds, spent, back
    for cat_id, kind, n, amount in session.execute(
            select(Transaction.category_id, Transaction.transaction_type, func.count(), func.sum(Transaction.amount))
            .where(Transaction.deleted_at.is_(None)).group_by(Transaction.category_id, Transaction.transaction_type)):
        row, back = totals.setdefault(cat_id, [0, 0, 0.0, 0.0]), kind == TransactionType.income
        row[back] += n
        row[2 + back] += amount or 0.0
    return {cid for cid, (out, refunds, spent, back) in totals.items()
            if cid in categories and out and out >= refunds and spent >= back
            and categories[cid].counts_as_expense and not categories[cid].is_income and not categories[cid].is_transfer}


@dataclass
class Sum:
    """What one category comes to, as income or as money going out."""
    category: Category
    income: bool
    total: float
    count: int
    key: object = None  # the day or month, when asked for `per` one

    @property
    def spending(self) -> bool:
        return not self.income and self.category.counts_as_expense


def _sums(session: Session, date_from: Optional[date_type] = None, date_to: Optional[date_type] = None, per=None) -> list[Sum]:
    """Added up by the database. Every figure starts from this: loading the
    transactions themselves took a second per figure with ten years of them."""
    categories = _categories(session)
    by = [Transaction.category_id, Transaction.transaction_type] + ([per] if per is not None else [])
    stmt = _where(select(*by, func.sum(Transaction.amount), func.count()), date_from, date_to).group_by(*by)
    sums: dict[tuple, Sum] = {}
    refunds = refund_categories(session, categories)
    for row in session.execute(stmt):
        category, income, key = categories[row[0]], row[1] == TransactionType.income, row[2] if per is not None else None
        total = row[-2]
        if income and category.id in refunds:
            # Money back filed under a spending category: a refund. It takes
            # that much off the category's spending instead of being income.
            income, total = False, -total
        found = sums.get((category.id, income, key))
        if found:
            found.total, found.count = found.total + total, found.count + row[-1]
        else:
            sums[(category.id, income, key)] = Sum(category, income, total, row[-1], key)
    for category, total, count, key in _saved_by_transfer(session, categories, date_from, date_to, per):
        found = sums.get((category.id, False, key))
        if found:
            found.total, found.count = found.total + total, found.count + count
        else:
            sums[(category.id, False, key)] = Sum(category, False, total, count, key)
    return list(sums.values())


def _saved_by_transfer(session: Session, categories: dict[int, Category], date_from, date_to, per):
    """Money sent to another of the account's profiles that was set aside
    before it was marked a transfer (Savings, an investment...): still counted
    there, so marking it a transfer doesn't empty the Savings tile. Set-aside
    groups aren't spending, so income, expenses and net stay as they are."""
    set_aside = {c.name: c for c in categories.values() if not c.counts_as_expense and not c.is_transfer}
    if not set_aside:
        return []
    by = [TransferLink.previous_category] + ([per] if per is not None else [])
    stmt = (select(*by, func.sum(Transaction.amount), func.count())
            .join(TransferLink, TransferLink.transaction_id == Transaction.transaction_id)
            .where(Transaction.deleted_at.is_(None), ~NOT_TRANSFER, Transaction.transaction_type == TransactionType.expense,
                   TransferLink.previous_category.in_(set_aside))
            .group_by(*by))
    if date_from:
        stmt = stmt.where(Transaction.date >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.date <= date_to)
    return [(set_aside[row[0]], row[-2], row[-1], row[1] if per is not None else None) for row in session.execute(stmt)]


def _bucket(category: Category) -> str:
    """Buckets one category of expense-type transactions into 'expenses' (any category whose
    group counts as spending), 'sip' (the Investments group: SIP, FD, RD, ...),
    'cash_savings' (the Savings group) or 'other' (a custom set-aside group the
    user added, e.g. Insurance or Gold - reported only by group, see totals()).
    The first three keys keep their old names because saved chart palettes and
    the Sheets report columns are keyed on them; the UI labels them by group."""
    if category.counts_as_expense:
        return "expenses"
    key = category.group.key if category.group else "savings"
    return {"investment": "sip", "savings": "cash_savings"}.get(key, "other")


def totals(session: Session, date_from: Optional[date_type] = None, date_to: Optional[date_type] = None) -> dict:
    """net = income - expenses; savings rate = net / income (0 with no income).

    'expenses' is everything in a group that counts as spending. Every other
    group is money that's still yours, so it is left out of 'expenses' and
    therefore still counted in Net Savings and the savings rate. 'groups' has
    one total per category group (zero included, so each group always has a
    tile), each with the categories inside it that had any spending this
    period, largest first - e.g. Investments: SIP, FD. 'sip' and
    'cash_savings' repeat the Investments and Savings groups under their older
    names."""
    sums = _sums(session, date_from, date_to)
    income = sum(s.total for s in sums if s.income)
    expenses = sum(s.total for s in sums if s.spending)
    in_group: dict[int, list[Sum]] = {}
    for s in sums:
        if not s.income and s.category.group_id is not None:
            in_group.setdefault(s.category.group_id, []).append(s)
    groups = [
        {"key": g.key, "name": g.name, "color_hex": g.color_hex, "counts_as_expense": g.counts_as_expense,
         "built_in": g.built_in, "total": round(sum(s.total for s in in_group.get(g.id, [])), 2),
         "categories": [
             {"name": s.category.name, "color_hex": s.category.color_hex, "total": round(s.total, 2)}
             for s in sorted(in_group.get(g.id, []), key=lambda s: -s.total)
         ]}
        for g in session.scalars(select(CategoryGroup).order_by(CategoryGroup.built_in.desc(), CategoryGroup.id))
    ]
    by_key = {g["key"]: g["total"] for g in groups}
    net = income - expenses
    return {
        "income": round(income, 2), "expenses": round(expenses, 2),
        "sip": by_key.get("investment", 0.0), "cash_savings": by_key.get("savings", 0.0),
        "net": round(net, 2), "savings_rate": round(net / income, 4) if income else 0.0,
        "groups": groups,
        **moved(session, date_from, date_to),
    }


def kpi_variables(t: dict) -> dict[str, float]:
    """What a custom KPI formula can use: the period totals plus every group
    total by its key (see app/dashboard/kpi_formula.py)."""
    names = {"income": t["income"], "expenses": t["expenses"], "net": t["net"]}
    names.update({g["key"]: g["total"] for g in t["groups"]})
    return names


def by_category(session: Session, date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
                 transaction_type: str = "Expense") -> list[dict]:
    rows = [{"category": s.category.name, "total": round(s.total, 2), "color": s.category.color_hex}
            for s in _sums(session, date_from, date_to) if s.income == (transaction_type == "Income")]
    rows.sort(key=lambda r: -r["total"])
    return rows


def by_category_and_month(session: Session, date_from: date_type, date_to: date_type) -> list[dict]:
    """Money going out, per category and month: {"category", "months": {"2026-04": 120.0}, "total"}, largest first."""
    out: dict[str, dict] = {}
    for s in _sums(session, date_from, date_to, per=MONTH):
        if not s.income:
            row = out.setdefault(s.category.name, {"category": s.category.name, "months": {}, "total": 0.0})
            row["months"][s.key] = round(s.total, 2)
            row["total"] = round(row["total"] + s.total, 2)
    return sorted(out.values(), key=lambda r: (-r["total"], r["category"]))


def _period_buckets(session: Session, key_fn, date_from: Optional[date_type], date_to: Optional[date_type]) -> dict:
    """Totals per day, week, month or year. `key_fn` gets a day, or the first one
    of a month when a month is all it needs."""
    monthly = key_fn in (period_key_for, year_key_for)
    buckets: dict[str, dict] = {}
    for s in _sums(session, date_from, date_to, per=MONTH if monthly else Transaction.date):
        key = key_fn(period_start(s.key) if monthly else s.key)
        b = buckets.setdefault(key, {"income": 0.0, "expenses": 0.0, "sip": 0.0, "cash_savings": 0.0, "other": 0.0})
        b["income" if s.income else _bucket(s.category)] += s.total
    return buckets


def daily_trend(session: Session, date_from: Optional[date_type] = None,
                 date_to: Optional[date_type] = None) -> list[dict]:
    buckets = _period_buckets(session, day_key_for, date_from, date_to)
    return [
        {"day": k, "income": round(buckets[k]["income"], 2), "expenses": round(buckets[k]["expenses"], 2),
         "net": round(buckets[k]["income"] - buckets[k]["expenses"], 2)}
        for k in sorted(buckets.keys())
    ]


def monthly_trend(session: Session, limit: Optional[int] = None,
                   date_from: Optional[date_type] = None, date_to: Optional[date_type] = None) -> list[dict]:
    buckets = _period_buckets(session, period_key_for, date_from, date_to)
    keys = sorted(buckets.keys())
    if limit:
        keys = keys[-limit:]
    return [
        {"period_key": k, "label": k, "income": round(buckets[k]["income"], 2),
         "expenses": round(buckets[k]["expenses"], 2),
         "net": round(buckets[k]["income"] - buckets[k]["expenses"], 2)}
        for k in keys
    ]


QUARTER_DAYS = 92  # the longest quarter, July to September


def trend_for_range(session: Session, range_: str, date_from: Optional[date_type],
                     date_to: Optional[date_type]) -> dict:
    """One call that picks the natural breakdown granularity for whatever range is
    selected - This Week -> daily, This Month -> weekly, This Year -> monthly,
    All Time/custom -> yearly, a custom quarter or shorter -> weekly. Powers the
    Dashboard's trend chart and stats."""
    short = range_ == "custom" and date_from and date_to and (date_to - date_from).days < QUARTER_DAYS
    if range_ == "this_week":
        return {"granularity": "daily", "rows": daily_trend(session, date_from, date_to)}
    if range_ == "this_month" or short:
        return {"granularity": "weekly", "rows": weekly_trend(session, date_from=date_from, date_to=date_to, limit=None)}
    if range_ in ("this_year", "this_fy"):
        return {"granularity": "monthly", "rows": monthly_trend(session, date_from=date_from, date_to=date_to)}
    return {"granularity": "yearly", "rows": yearly_trend(session)}


def monthly_breakdown(session: Session) -> list[dict]:
    """Like monthly_trend(), but with SIP and cash_savings (family/household
    transfers) broken out as their own columns instead of folded into Net Savings -
    both still count toward the savings rate, they're just shown separately."""
    buckets = _period_buckets(session, period_key_for, None, None)
    out = []
    for k in sorted(buckets.keys()):
        b = buckets[k]
        net = b["income"] - b["expenses"]
        out.append({
            "period_key": k, "income": round(b["income"], 2), "expenses": round(b["expenses"], 2),
            "sip": round(b["sip"], 2), "cash_savings": round(b["cash_savings"], 2), "other": round(b["other"], 2),
            "net": round(net, 2), "savings_rate": round(net / b["income"], 4) if b["income"] else 0.0,
        })
    return out


def weekly_trend(session: Session, limit: Optional[int] = 12, date_from: Optional[date_type] = None,
                  date_to: Optional[date_type] = None) -> list[dict]:
    buckets = _period_buckets(session, week_key_for, date_from, date_to)
    keys = sorted(buckets.keys())
    if limit:
        keys = keys[-limit:]
    return [
        {"week_key": k, "income": round(buckets[k]["income"], 2), "expenses": round(buckets[k]["expenses"], 2),
         "net": round(buckets[k]["income"] - buckets[k]["expenses"], 2)}
        for k in keys
    ]


def yearly_trend(session: Session) -> list[dict]:
    buckets = _period_buckets(session, year_key_for, None, None)
    keys = sorted(buckets.keys())
    return [
        {"year": k, "income": round(buckets[k]["income"], 2), "expenses": round(buckets[k]["expenses"], 2),
         "net": round(buckets[k]["income"] - buckets[k]["expenses"], 2)}
        for k in keys
    ]


def category_drilldown(session: Session, date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
                        transaction_type: str = "Expense", top: Optional[int] = None) -> list[dict]:
    """Two-level tree (category -> its transactions, largest first) for the
    drill-down panel and for chart forms that want hierarchy (sunburst). With
    `top`, only that many of each: All Time would otherwise send every
    transaction there is. `count` says how many there are."""
    kind = TransactionType(transaction_type)
    place = func.row_number().over(
        partition_by=Transaction.category_id, order_by=(Transaction.amount.desc(), Transaction.date, Transaction.id)).label("place")
    ranked = _where(select(Transaction.category_id, Transaction.description, Transaction.amount, Transaction.date,
                           Transaction.transaction_id, place), date_from, date_to).where(Transaction.transaction_type == kind).subquery()
    stmt = select(ranked).order_by(ranked.c.category_id, ranked.c.place)
    if top:
        stmt = stmt.where(ranked.c.place <= top)
    children: dict[int, list[dict]] = {}
    for category_id, description, amount, day, transaction_id, _ in session.execute(stmt):
        children.setdefault(category_id, []).append({
            "name": description, "value": round(amount, 2), "date": day.isoformat(), "transaction_id": transaction_id})
    result = [{"name": s.category.name, "color": s.category.color_hex, "value": round(s.total, 2), "count": s.count,
               "children": children.get(s.category.id, [])}
              for s in _sums(session, date_from, date_to) if s.income == (kind == TransactionType.income)]
    result.sort(key=lambda n: -n["value"])
    return result


def highlights(session: Session, date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
               today: Optional[date_type] = None) -> dict:
    """Extra header metrics beyond the core KPIs: top spending category,
    transaction count, and average daily spend over the days of the range that
    have been (a month half over isn't divided by all of its days)."""
    cats = by_category(session, date_from, date_to, transaction_type="Expense")
    count, first, final = session.execute(
        _where(select(func.count(), func.min(Transaction.date), func.max(Transaction.date)), date_from, date_to)).one()
    t = totals(session, date_from, date_to)
    if date_from and date_to:
        today = today or date_type.today()
        last = min(date_to, today) if date_from <= today else date_to
        days = (last - date_from).days + 1
    else:
        days = (final - first).days + 1 if count else 1
    return {
        "top_category": cats[0] if cats else None,
        "transaction_count": count,
        "avg_daily_spend": round(t["expenses"] / days, 2) if days else 0.0,
        "days": days,
    }


def _pct_delta(current: float, previous: float) -> Optional[float]:
    if previous == 0:
        return None
    return round((current - previous) / abs(previous), 4)


def same_days_before(range_: str, start: date_type, today: date_type) -> Optional[tuple[date_type, date_type]]:
    """The previous week, month or year up to the same day, so one that has only
    begun isn't compared with a complete one."""
    if range_ == "this_week":
        return start - timedelta(days=7), today - timedelta(days=7)
    if range_ == "this_month":
        last = start - timedelta(days=1)
        whole = today == period_end(period_key_for(today))
        return last.replace(day=1), last if whole else last.replace(day=min(today.day, last.day))
    if range_ in ("this_year", "this_fy"):
        day = 28 if (today.month, today.day) == (2, 29) else today.day
        return start.replace(year=start.year - 1), today.replace(year=today.year - 1, day=day)
    return None


def _previous_range_bounds(range_: str, date_from: Optional[date_type],
                           today: Optional[date_type] = None) -> Optional[tuple[date_type, date_type]]:
    """The immediately preceding range of the same kind (previous week/month/year) -
    shared by period_comparison() and category_trends(). None for all_time/custom,
    which have no natural 'previous period' to compare against. With `today`,
    only up to the same day: the current one isn't over yet."""
    if not date_from:
        return None
    if today:
        return same_days_before(range_, date_from, today)
    fn = {
        "this_week": lambda: range_this_week(date_from - timedelta(days=7)),
        "this_month": lambda: _range_previous_month(date_from),
        "this_year": lambda: range_previous_year(date_from),
        "this_fy": lambda: range_this_fy(date_from - timedelta(days=1)),
    }.get(range_)
    return fn() if fn else None


def period_comparison(session: Session, range_: str, date_from: Optional[date_type],
                       date_to: Optional[date_type], today: Optional[date_type] = None) -> Optional[dict]:
    """Compares the current range's totals to the immediately preceding range of
    the same kind (previous week/month/year). None for all_time/custom, which have
    no natural 'previous period'."""
    prev = _previous_range_bounds(range_, date_from, today)
    if not prev:
        return None
    cur = totals(session, date_from, date_to)
    prv = totals(session, *prev)
    return {
        "income_delta_pct": _pct_delta(cur["income"], prv["income"]),
        "expenses_delta_pct": _pct_delta(cur["expenses"], prv["expenses"]),
        # Net can be zero or negative (a losing week/month is a real, valid
        # state) unlike Income/Expenses which are almost always comfortably
        # positive - a PERCENTAGE change against a near-zero or negative
        # baseline blows up into a meaningless number (e.g. a previous net of
        # -Rs 1,000 swinging to +Rs 58,000 isn't a real "5,939% increase",
        # it's a swing from a loss to a gain). net_delta_abs (a plain rupee
        # difference) is well-defined no matter the sign of either side, so
        # the frontend uses that instead of net_delta_pct for this one.
        "net_delta_pct": _pct_delta(cur["net"], prv["net"]),
        "net_delta_abs": round(cur["net"] - prv["net"], 2),
        "previous_range": {"date_from": prev[0].isoformat(), "date_to": prev[1].isoformat()},
    }


def category_trends(session: Session, range_: str, date_from: Optional[date_type],
                     date_to: Optional[date_type], transaction_type: str = "Expense",
                     today: Optional[date_type] = None) -> list[dict]:
    """Per-category version of period_comparison() - how much more/less each
    category moved vs. the immediately preceding range of the same kind.
    Empty for all_time/custom, which have no natural 'previous period'.
    Sorted by absolute rupee swing (not percentage) so a category that went
    from Rs 50 to Rs 150 (a huge 200% jump, but trivial in real money) doesn't
    outrank one that went from Rs 20,000 to Rs 24,000 (a modest 20% jump that
    actually moved the budget).

    For Expense trends, categories with counts_as_expense=False (SIP, Savings)
    are excluded entirely - the same distinction the Expenses KPI, essential/
    discretionary split, and anomaly detection already draw. A bigger SIP
    contribution isn't "spending moving in the wrong direction" - it doesn't
    belong in a spending-trends comparison at all."""
    prev = _previous_range_bounds(range_, date_from, today)
    if not prev:
        return []
    cur_rows = by_category(session, date_from, date_to, transaction_type=transaction_type)
    prv_rows = by_category(session, *prev, transaction_type=transaction_type)
    if transaction_type == "Expense":
        real_expense_names = {
            c.name for c in session.scalars(select(Category).where(Category.counts_as_expense.is_(True)))
        }
        cur_rows = [r for r in cur_rows if r["category"] in real_expense_names]
        prv_rows = [r for r in prv_rows if r["category"] in real_expense_names]
    cur = {r["category"]: r["total"] for r in cur_rows}
    prv = {r["category"]: r["total"] for r in prv_rows}
    rows = []
    for name in set(cur) | set(prv):
        c, p = cur.get(name, 0.0), prv.get(name, 0.0)
        rows.append({
            "category": name, "current": round(c, 2), "previous": round(p, 2),
            "delta_abs": round(c - p, 2), "delta_pct": _pct_delta(c, p),
        })
    rows.sort(key=lambda r: (-abs(r["delta_abs"]), r["category"]))
    return rows


def _range_previous_month(current_start: date_type) -> tuple[date_type, date_type]:
    prev_last_day = current_start - timedelta(days=1)
    return period_start(period_key_for(prev_last_day)), prev_last_day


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


def period_start(period_key: str) -> date_type:
    year, month = period_key.split("-")
    return date_type(int(year), int(month), 1)


def period_end(period_key: str) -> date_type:
    year, month = int(period_key.split("-")[0]), int(period_key.split("-")[1])
    if month == 12:
        return date_type(year, 12, 31)
    return date_type(year, month + 1, 1) - timedelta(days=1)


# ---------- time-range presets (spec section 15) ----------

def range_this_week(today: Optional[date_type] = None) -> tuple[date_type, date_type]:
    today = today or date_type.today()
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=6)


def range_this_month(today: Optional[date_type] = None) -> tuple[date_type, date_type]:
    today = today or date_type.today()
    return period_start(period_key_for(today)), period_end(period_key_for(today))


def range_this_year(today: Optional[date_type] = None) -> tuple[date_type, date_type]:
    today = today or date_type.today()
    return date_type(today.year, 1, 1), date_type(today.year, 12, 31)


FY_START_MONTH = 4  # the Indian financial year: April to March


def range_this_fy(today: Optional[date_type] = None) -> tuple[date_type, date_type]:
    today = today or date_type.today()
    year = today.year if today.month >= FY_START_MONTH else today.year - 1
    return date_type(year, FY_START_MONTH, 1), date_type(year + 1, FY_START_MONTH, 1) - timedelta(days=1)


def range_previous_year(today: Optional[date_type] = None) -> tuple[date_type, date_type]:
    today = today or date_type.today()
    return date_type(today.year - 1, 1, 1), date_type(today.year - 1, 12, 31)


_RANGES = {"this_week": range_this_week, "this_month": range_this_month,
           "this_year": range_this_year, "this_fy": range_this_fy, "previous_year": range_previous_year}


def resolve_range(name: str, date_from: Optional[date_type] = None,
                  date_to: Optional[date_type] = None) -> tuple[Optional[date_type], Optional[date_type]]:
    """The first and last day of a range the pages know by name. An unknown
    name is this month."""
    if name == "all_time":
        return None, None
    if name == "custom":
        return date_from, date_to
    return _RANGES.get(name, range_this_month)()
