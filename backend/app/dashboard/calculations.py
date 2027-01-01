"""All dashboard numbers come from here - pure DB queries, never a spreadsheet cell
(spec section 13). Used by both the in-app Dashboard API and sync/reports.py, so the
web UI and the generated sheet tabs can never disagree (spec feedback: 'keep everything in sync')."""
from dataclasses import dataclass
from datetime import date as date_type

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.models import Category, CategoryGroup, Transaction, TransactionType, TransferLink
from app.core.utils import day_key_for, period_key_for, week_key_for, year_key_for
from app.dashboard.ranges import period_start, previous_range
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


def kept(income: float, expenses: float, moved_in: float, moved_out: float) -> dict:
    """Net savings and the savings rate. Money moved from and to the account's
    other profiles is neither income nor spending, but it did arrive or leave:
    net is what the profile kept, and the rate is of all that came in (0 when
    nothing did). A profile that lives on money moved in still shows what it
    kept, as "Left" on the Dashboard and All profiles do."""
    net = income - expenses + moved_in - moved_out
    came_in = income + moved_in
    return {"net": round(net, 2), "savings_rate": round(net / came_in, 4) if came_in else 0.0}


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
    """net = income - expenses + moved in - moved out; savings rate = net over
    income plus money moved in (0 when nothing came in), see kept().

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
    m = moved(session, date_from, date_to)
    return {
        "income": round(income, 2), "expenses": round(expenses, 2),
        "sip": by_key.get("investment", 0.0), "cash_savings": by_key.get("savings", 0.0),
        **kept(income, expenses, m["moved_in"], m["moved_out"]),
        "groups": groups,
        **m,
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
    both still count toward the savings rate, they're just shown separately.
    Net and the rate count money moved in and out, as totals() does."""
    buckets = _period_buckets(session, period_key_for, None, None)
    moves = moved_by_month(session)
    out = []
    for k in sorted(buckets.keys() | moves.keys()):
        b = buckets.get(k, {"income": 0.0, "expenses": 0.0, "sip": 0.0, "cash_savings": 0.0, "other": 0.0})
        m = moves.get(k, {"moved_in": 0.0, "moved_out": 0.0})
        out.append({
            "period_key": k, "income": round(b["income"], 2), "expenses": round(b["expenses"], 2),
            "sip": round(b["sip"], 2), "cash_savings": round(b["cash_savings"], 2), "other": round(b["other"], 2),
            **m, **kept(b["income"], b["expenses"], m["moved_in"], m["moved_out"]),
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



def period_comparison(session: Session, range_: str, date_from: Optional[date_type],
                       date_to: Optional[date_type], today: Optional[date_type] = None) -> Optional[dict]:
    """Compares the current range's totals to the immediately preceding range of
    the same kind (previous week/month/year). None for all_time/custom, which have
    no natural 'previous period'."""
    prev = previous_range(range_, date_from, today)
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
    prev = previous_range(range_, date_from, today)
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
