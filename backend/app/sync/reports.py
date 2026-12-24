"""Regenerates every generated, read-only tab (this month, years, Weekly Summary, Yearly
Summary, Dashboard) from the current DB state - human-readable formatting + native
charts, reusing the validated color palette from the earlier xlsx dashboard work.
Called at the end of every sync cycle that actually changed something, so these
views can never drift from the canonical Transactions tab."""
import hashlib
import json
import re
from datetime import date as date_type
from functools import partial
from typing import Callable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.money import currency
from app.dashboard import calculations as calc
from app.dashboard import recurring
from app.models import (Account, BalanceCheck, Category, DismissedRecurringIncome, MonthlyPeriod, SavedView,
                        SavingsGoal, Transaction, TransactionType, TransferLink)
from app.repositories.accounts import AccountRepository
from app.repositories.app_settings import AppSettingRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.category_groups import CategoryGroupRepository
from app.repositories.kpis import KpiRepository
from app.repositories.savings_goal import SavingsGoalRepository
from app.repositories.transactions import TransactionRepository
from app.sheets import formatting, mapping
from app.sheets.adapter import GoogleSheetsService
from app.sync import periods as periods_mod
from app.security.user_registry import ADMIN_USERNAME, registry
from app.core.utils import month_label_for, period_key_for, week_key_for, year_key_for

# Kept in sync by hand with app/api/appearance.py's DEFAULT_PALETTE - this is
# the fixed fallback baked into the Sheets-side generated native charts, which
# can't read the user's live palette customization the way the app's own
# frontend charts do via usePalette().
INCOME_COLOR = "#3B82F6"
EXPENSE_COLOR = "#F43F5E"
NET_COLOR = "#6366F1"
GOAL_COLOR = "#898781"
MAGNITUDE_COLOR = "#3B82F6"
SIP_COLOR = "#D97706"
CASH_SAVINGS_COLOR = "#0D9488"

NOTE = "Auto-generated from the app database - do not edit directly. Edit via the app or the Transactions tab."

# What was last written to each report tab, kept with the profile.
WRITTEN_KEY = "report_tabs"
CONFIG_WRITTEN_KEY = "config_tab"  # what the Config tab was last written with
LAYOUT = 1  # raise it when tabs should be rewritten because their formatting changed


class _ReportTabs:
    """The Sheets client for one round of report tabs: the list of tabs is read
    once instead of once per tab, and a tab that would come out the same is
    left alone, also after a restart: rewriting one costs 5 calls out of
    Google's 60 a minute, and one edit touches its month and a few totals.
    A deleted tab is noticed and made again."""

    def __init__(self, sheets: GoogleSheetsService, spreadsheet_id: str, session: Session):
        self._sheets, self._spreadsheet_id, self._session = sheets, spreadsheet_id, session
        self._ids = {s.title: s.sheet_id for s in sheets.get_sheets(spreadsheet_id)}
        kept = json.loads(AppSettingRepository(session).get(WRITTEN_KEY) or "{}")
        # title -> [sheet id, fingerprint]
        self._written: dict[str, list] = kept.get("tabs", {}) if kept.get("spreadsheet") == spreadsheet_id else {}

    def __getattr__(self, name):
        return getattr(self._sheets, name)

    def ensure_sheet(self, spreadsheet_id: str, title: str) -> int:
        if title not in self._ids:
            self._ids[title] = self._sheets.create_sheet(spreadsheet_id, title)
        return self._ids[title]

    def is_written(self, title: str, now: list) -> bool:
        return self._written.get(title) == now

    def remember(self, title: str, now: Optional[list]) -> None:
        """Saved at once: a round can be cut short at any tab."""
        self._written.pop(title, None)
        if now:
            self._written[title] = now
        AppSettingRepository(self._session).set(
            WRITTEN_KEY, json.dumps({"spreadsheet": self._spreadsheet_id, "tabs": self._written}))
        self._session.commit()

    def not_ours(self, titles: list[str], look_again: bool = False) -> set[str]:
        """Which of these tabs exist and hold something else than a report.
        `look_again`: also at those the app wrote, someone may have used one since."""
        unsure = [t for t in titles if t in self._ids and (look_again or t not in self._written)]
        if not unsure:
            return set()
        tops = self._sheets.get_tops(self._spreadsheet_id, unsure)
        return {t for t, rows in tops.items() if any(any(r) for r in rows) and not (len(rows) > 1 and rows[1][:1] == [NOTE])}

    def merge_months(self, year: str, months: list[str], rows: int) -> None:
        """Deletes these months' tabs, once their year's tab is seen to hold
        all of its rows."""
        here = [m for m in months if m in self._ids]
        kept = self.not_ours(here, look_again=True)
        done = [m for m in here if m not in kept]
        if not done:
            return
        if len(self._sheets.get_rows(self._spreadsheet_id, year)) < rows:
            self.remember(year, None)  # so that it's written again
            raise RuntimeError(f"The tab {year} is missing rows. Its month tabs were kept.")
        self._sheets.delete_sheets(self._spreadsheet_id, [self._ids[m] for m in done])
        for month in done:
            del self._ids[month]
            self.remember(month, None)


def format_transactions_header(sheets: GoogleSheetsService, spreadsheet_id: str) -> None:
    sheet_id = sheets.ensure_sheet(spreadsheet_id, "Transactions")
    num_cols = len(mapping.HEADERS)
    sheets.batch_format(spreadsheet_id, [
        formatting.bold_header_request(sheet_id, 0, num_cols),
        formatting.freeze_row_request(sheet_id, 1),
        # Plain number, not currency - this tab is hand-edited, and a ₹-formatted
        # cell comes back from the Sheets API pre-formatted (e.g. "₹2,000.00"),
        # which used to fail to parse. See plain_number_format_request's docstring.
        formatting.plain_number_format_request(sheet_id, 1, None, 5, 6),
        formatting.column_alignment_request(sheet_id, 1, None, mapping.COL["Date"], "CENTER"),
        formatting.column_alignment_request(sheet_id, 1, None, mapping.COL["Amount"], "RIGHT"),
        formatting.column_alignment_request(sheet_id, 1, None, mapping.COL["Type"], "CENTER"),
        formatting.column_alignment_request(sheet_id, 1, None, mapping.COL["Month"], "CENTER"),
        formatting.data_row_text_color_request(sheet_id, num_cols),
    ])

    # No category color-tinting - cells stay plain white. Still clears any
    # conditional format rules left over from when this tab briefly did tint
    # rows by category, so an already-synced sheet loses that coloring too,
    # not just sheets synced fresh after this change.
    sheets.clear_conditional_formats(spreadsheet_id, sheet_id)


CHART_ROWS = 20  # a 360-pixel chart covers about 18 rows


def _rewrite_tab(sheets: GoogleSheetsService, spreadsheet_id: str, tab_name: str, grid: list[list],
                  header_rows0: list[tuple[int, int]], currency_ranges: list[tuple[int, int, int, int]],
                  chart_specs: list[dict], money: str = "") -> int:
    """`money` is the number format of `currency_ranges` (Currency.sheet_pattern)."""
    sheet_id = sheets.ensure_sheet(spreadsheet_id, tab_name)
    tabs = sheets if isinstance(sheets, _ReportTabs) else None
    now = [sheet_id, hashlib.sha256(repr((LAYOUT, grid, header_rows0, currency_ranges, chart_specs, money)).encode()).hexdigest()[:24]]
    if tabs and tabs.is_written(tab_name, now):
        return sheet_id
    if tabs:
        tabs.remember(tab_name, None)  # until all of it is written
    sheets.batch_format(spreadsheet_id, [
        *({"deleteEmbeddedObject": {"objectId": i}} for i in sheets.get_chart_ids(spreadsheet_id, sheet_id)),
        formatting.clear_format_request(sheet_id),
        # Room for each chart as well, wherever it sits: Google refuses a chart
        # anchored below the last row, so a short tab with one far down failed.
        formatting.resize_request(sheet_id, max(len(grid) + 5, 40, *(s["anchor_row0"] + CHART_ROWS for s in chart_specs)),
                                  max(16, *(len(row) for row in grid))),
    ])
    sheets.clear_and_write(spreadsheet_id, tab_name, grid)

    reqs = [formatting.title_request(sheet_id, 0), formatting.freeze_row_request(sheet_id, 1)]
    for row0, ncols in header_rows0:
        reqs.append(formatting.bold_header_request(sheet_id, row0, ncols))
    for (r0, r1, c0, c1) in currency_ranges:
        reqs.append(formatting.currency_format_request(sheet_id, r0, r1, c0, c1, money))
    reqs.append(formatting.column_width_request(sheet_id, 0, 180))
    reqs.extend(formatting.basic_chart_request(sheet_id=sheet_id, **spec) for spec in chart_specs)
    sheets.batch_format(spreadsheet_id, reqs)
    if tabs:
        tabs.remember(tab_name, now)
    return sheet_id


def _trend_chart_spec(*, title: str, row_start0: int, row_end0: int, anchor_row0: int) -> dict:
    return dict(
        chart_type="LINE", title=title, domain_col0=0, series_cols0=[1, 2, 3],
        row_start0=row_start0, row_end0=row_end0, series_names=["Income", "Expenses", "Net Savings"],
        series_colors=[INCOME_COLOR, EXPENSE_COLOR, NET_COLOR], anchor_row0=anchor_row0, anchor_col0=6,
    )


def regenerate_dashboard(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str) -> None:
    today = date_type.today()
    this_month = calc.totals(session, *calc.range_this_month(today))
    this_year = calc.totals(session, *calc.range_this_year(today))
    all_time = calc.totals(session)

    kpi_header_row0 = 3
    grid: list[list] = [
        ["Finance Dashboard"],
        [NOTE],
        [],
        ["Metric", "This Month", "This Year", "All Time"],
        ["Income", this_month["income"], this_year["income"], all_time["income"]],
        ["Expenses (true spending)", this_month["expenses"], this_year["expenses"], all_time["expenses"]],
        ["Investments", this_month["sip"], this_year["sip"], all_time["sip"]],
        ["Savings", this_month["cash_savings"], this_year["cash_savings"], all_time["cash_savings"]],
        ["Net Savings", this_month["net"], this_year["net"], all_time["net"]],
        ["Savings Rate", this_month["savings_rate"], this_year["savings_rate"], all_time["savings_rate"]],
        [],
    ]
    kpi_data_end0 = len(grid) - 1  # trailing blank row not part of the currency range
    header_rows0 = [(kpi_header_row0, 4)]
    currency_ranges = [(kpi_header_row0 + 1, kpi_data_end0, 1, 4)]

    trend_header_row0 = len(grid)
    grid.append(["Monthly Trend"])
    grid.append(["Month", "Income", "Expenses", "Net Savings"])
    header_rows0.append((trend_header_row0 + 1, 4))
    trend_data_start0 = len(grid)
    for row in calc.monthly_trend(session):
        grid.append([row["period_key"], row["income"], row["expenses"], row["net"]])
    trend_data_end0 = len(grid)
    currency_ranges.append((trend_data_start0, trend_data_end0, 1, 4))
    grid.append([])

    cat_header_row0 = len(grid)
    grid.append(["Category Breakdown (All Time)"])
    grid.append(["Category", "Total"])
    header_rows0.append((cat_header_row0 + 1, 2))
    cat_data_start0 = len(grid)
    for row in calc.by_category(session):
        grid.append([row["category"], row["total"]])
    cat_data_end0 = len(grid)
    currency_ranges.append((cat_data_start0, cat_data_end0, 1, 2))
    grid.append([])

    budget_rows = calc.budget_vs_actual(session, period_key_for(today))
    chart_specs = [_trend_chart_spec(title="Monthly Trend: Income vs Expenses vs Net Savings",
                                      row_start0=trend_header_row0 + 1, row_end0=trend_data_end0, anchor_row0=3)]
    if cat_data_end0 > cat_data_start0:
        chart_specs.append(dict(
            chart_type="COLUMN", title="Total Spend by Category (All Time)", domain_col0=0, series_cols0=[1],
            row_start0=cat_header_row0 + 1, row_end0=cat_data_end0, series_names=["Total"],
            series_colors=[MAGNITUDE_COLOR], anchor_row0=27, anchor_col0=6,
        ))
    if budget_rows:
        budget_header_row0 = len(grid)
        grid.append([f"{period_key_for(today)}: Budget Goal vs Actual"])
        grid.append(["Category", "Goal", "Actual"])
        header_rows0.append((budget_header_row0 + 1, 3))
        budget_data_start0 = len(grid)
        for row in budget_rows:
            grid.append([row["category"], row["goal"], row["actual"]])
        budget_data_end0 = len(grid)
        currency_ranges.append((budget_data_start0, budget_data_end0, 1, 3))
        chart_specs.append(dict(
            chart_type="COLUMN", title="Budget Goal vs Actual", domain_col0=0, series_cols0=[1, 2],
            row_start0=budget_header_row0 + 1, row_end0=budget_data_end0, series_names=["Goal", "Actual"],
            series_colors=[GOAL_COLOR, INCOME_COLOR], anchor_row0=49, anchor_col0=6,
        ))

    _rewrite_tab(sheets, spreadsheet_id, "Dashboard", grid, header_rows0, currency_ranges, chart_specs,
                 currency.get(session).sheet_pattern)


def regenerate_month_tab(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str,
                          period: MonthlyPeriod) -> None:
    start = date_type(*[int(x) for x in period.period_key.split("-")], 1)
    end = calc.period_end(period.period_key)
    month_totals = calc.totals(session, start, end)
    cat_rows = calc.by_category(session, start, end)

    grid: list[list] = [
        [period.label],
        [NOTE],
        [],
        ["Income", "Expenses", "Investments", "Savings", "Net Savings", "Savings Rate"],
        [month_totals["income"], month_totals["expenses"], month_totals["sip"], month_totals["cash_savings"],
         month_totals["net"], month_totals["savings_rate"]],
        [],
    ]
    header_rows0 = [(3, 6)]
    currency_ranges = [(4, 5, 0, 5)]

    cat_header_row0 = len(grid)
    grid.append(["Category Breakdown"])
    grid.append(["Category", "Total"])
    header_rows0.append((cat_header_row0 + 1, 2))
    cat_data_start0 = len(grid)
    for row in cat_rows:
        grid.append([row["category"], row["total"]])
    cat_data_end0 = len(grid)
    currency_ranges.append((cat_data_start0, cat_data_end0, 1, 2))
    grid.append([])

    chart_specs = []
    if cat_data_end0 > cat_data_start0:
        chart_specs.append(dict(
            chart_type="COLUMN", title=f"{period.label}: Spend by Category", domain_col0=0, series_cols0=[1],
            row_start0=cat_header_row0 + 1, row_end0=cat_data_end0, series_names=["Total"],
            series_colors=[MAGNITUDE_COLOR], anchor_row0=4, anchor_col0=7,
        ))

    tx_header_row0 = len(grid)
    grid.append(["Transactions"])
    grid.append(["Date", "Description", "Category", "Type", "Amount"])
    header_rows0.append((tx_header_row0 + 1, 5))
    tx_data_start0 = len(grid)
    repo = TransactionRepository(session)
    for txn in sorted(repo.filter(period_key=period.period_key), key=lambda t: t.date):
        ttype = txn.transaction_type.value if hasattr(txn.transaction_type, "value") else txn.transaction_type
        grid.append([txn.date.isoformat(), txn.description, txn.category.name, ttype, txn.amount])
    tx_data_end0 = len(grid)
    currency_ranges.append((tx_data_start0, tx_data_end0, 4, 5))

    _rewrite_tab(sheets, spreadsheet_id, period.period_key, grid, header_rows0, currency_ranges, chart_specs,
                 currency.get(session).sheet_pattern)


def regenerate_year_tab(session: Session, sheets: _ReportTabs, spreadsheet_id: str, year: str, months: list[str]) -> None:
    """The months of a year that no longer have their own tab, in one: month by
    month, categories by month, and all their transactions. Then their tabs go."""
    start, end = calc.period_start(months[0]), calc.period_end(months[-1])
    name = [month_label_for(m).split()[0] for m in months]
    grid: list[list] = [[year if len(months) == 12 else f"{year}, {name[0]}" + (f" to {name[-1]}" if len(months) > 1 else "")], [NOTE], []]

    header_rows0 = [(3, 7)]
    grid.append(["Month", "Income", "Expenses", "Investments", "Savings", "Net Savings", "Savings Rate"])
    rows = [r for r in calc.monthly_breakdown(session) if months[0] <= r["period_key"] <= months[-1]]
    for r in rows:
        grid.append([month_label_for(r["period_key"]).split()[0], r["income"], r["expenses"], r["sip"], r["cash_savings"], r["net"], r["savings_rate"]])
    chart_end0 = len(grid)
    total = {k: round(sum(r[k] for r in rows), 2) for k in ("income", "expenses", "sip", "cash_savings", "net")}
    grid.append(["Total", *total.values(), round(total["net"] / total["income"], 4) if total["income"] else 0.0])
    currency_ranges = [(4, len(grid), 1, 6)]
    chart_specs = [dict(
        chart_type="COLUMN", title=f"{year}: Income, Expenses, Net Savings", domain_col0=0, series_cols0=[1, 2, 5],
        row_start0=3, row_end0=chart_end0, series_names=["Income", "Expenses", "Net Savings"],
        series_colors=[INCOME_COLOR, EXPENSE_COLOR, NET_COLOR], anchor_row0=3, anchor_col0=8,
    )] if rows else []
    grid.extend([] for _ in range(max(2, 23 - len(grid))))  # below the chart

    grid.append(["Categories by Month"])
    header_rows0.append((len(grid), len(months) + 2))
    grid.append(["Category", *(n[:3] for n in name), "Total"])
    first0 = len(grid)
    for c in calc.by_category_and_month(session, start, end):
        grid.append([c["category"], *(c["months"].get(m, 0.0) for m in months), c["total"]])
    currency_ranges.append((first0, len(grid), 1, len(months) + 2))
    grid.append([])

    grid.append(["Transactions"])
    header_rows0.append((len(grid), 5))
    grid.append(["Date", "Description", "Category", "Type", "Amount"])
    first0 = len(grid)
    stmt = (select(Transaction.date, Transaction.description, Category.name, Transaction.transaction_type, Transaction.amount)
            .join(Category).where(Transaction.deleted_at.is_(None), Transaction.date >= start, Transaction.date <= end)
            .order_by(Transaction.date, Transaction.id))
    for day, description, category, kind, amount in session.execute(stmt):
        grid.append([day.isoformat(), description, category, kind.value, amount])
    currency_ranges.append((first0, len(grid), 4, 5))

    _rewrite_tab(sheets, spreadsheet_id, year, grid, header_rows0, [r for r in currency_ranges if r[0] < r[1]], chart_specs,
                 currency.get(session).sheet_pattern)
    sheets.merge_months(year, months, len(grid))


def regenerate_monthly_breakdown(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str) -> None:
    """One row per month, every month side by side - unlike the per-month tabs
    (one tab each) or the Dashboard's 3-column trend table, this breaks SIP and
    Cash Savings (household/family transfers) out as their own columns instead of
    folding them into Net Savings, while still counting both toward Net Savings
    and the savings rate (spec feedback: 'keep sip and pure cash savings separate
    but count them in savings rate')."""
    headers = ["Month", "Income", "Expenses", "Investments", "Savings", "Net Savings", "Savings Rate"]
    grid: list[list] = [["Monthly Breakdown"], [NOTE], [], headers]
    header_rows0 = [(3, len(headers))]
    data_start0 = len(grid)
    for row in calc.monthly_breakdown(session):
        grid.append([row["period_key"], row["income"], row["expenses"], row["sip"], row["cash_savings"],
                     row["net"], row["savings_rate"]])
    data_end0 = len(grid)
    currency_ranges = [(data_start0, data_end0, 1, 6)]
    chart_specs = []
    if data_end0 > data_start0:
        chart_specs.append(dict(
            chart_type="LINE", title="Monthly Breakdown: Income, Expenses, SIP, Cash Savings, Net Savings",
            domain_col0=0, series_cols0=[1, 2, 3, 4, 5], row_start0=3, row_end0=data_end0,
            series_names=["Income", "Expenses", "SIP", "Cash Savings", "Net Savings"],
            series_colors=[INCOME_COLOR, EXPENSE_COLOR, SIP_COLOR, CASH_SAVINGS_COLOR, NET_COLOR],
            anchor_row0=3, anchor_col0=8,
        ))
    _rewrite_tab(sheets, spreadsheet_id, "Monthly Breakdown", grid, header_rows0, currency_ranges, chart_specs,
                 currency.get(session).sheet_pattern)


def regenerate_weekly_summary(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str) -> None:
    grid: list[list] = [["Weekly Summary"], [NOTE], [], ["Week", "Income", "Expenses", "Net Savings"]]
    header_rows0 = [(3, 4)]
    data_start0 = len(grid)
    for row in calc.weekly_trend(session, limit=26):
        grid.append([row["week_key"], row["income"], row["expenses"], row["net"]])
    data_end0 = len(grid)
    currency_ranges = [(data_start0, data_end0, 1, 4)]
    chart_specs = []
    if data_end0 > data_start0:
        chart_specs.append(_trend_chart_spec(title="Weekly Trend (last 26 weeks)",
                                              row_start0=3, row_end0=data_end0, anchor_row0=3))
    _rewrite_tab(sheets, spreadsheet_id, "Weekly Summary", grid, header_rows0, currency_ranges, chart_specs,
                 currency.get(session).sheet_pattern)


def regenerate_yearly_summary(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str) -> None:
    grid: list[list] = [["Yearly Summary"], [NOTE], [], ["Year", "Income", "Expenses", "Net Savings"]]
    header_rows0 = [(3, 4)]
    data_start0 = len(grid)
    for row in calc.yearly_trend(session):
        grid.append([row["year"], row["income"], row["expenses"], row["net"]])
    data_end0 = len(grid)
    currency_ranges = [(data_start0, data_end0, 1, 4)]
    chart_specs = []
    if data_end0 > data_start0:
        chart_specs.append(_trend_chart_spec(title="Yearly Trend", row_start0=3, row_end0=data_end0, anchor_row0=3))
    _rewrite_tab(sheets, spreadsheet_id, "Yearly Summary", grid, header_rows0, currency_ranges, chart_specs,
                 currency.get(session).sheet_pattern)


def _saved_view_transactions(session: Session, filters: dict) -> list[Transaction]:
    """Every non-deleted transaction matching a saved view's filter, across
    ALL time - the view's own year/month scoping (if it has one) is
    deliberately ignored here, since the whole point of this tab is the
    multi-period trend for that filter, not one single period."""
    category_ids = None
    if filters.get("category"):
        cat_repo = CategoryRepository(session)
        category_ids = [c.id for c in (cat_repo.get_by_name(n) for n in filters["category"]) if c]
    account_ids = None
    if filters.get("account"):
        acct_repo = AccountRepository(session)
        account_ids = [a.id for a in (acct_repo.get_by_name(n) for n in filters["account"]) if a]
    return TransactionRepository(session).filter(
        category_ids=category_ids, category_exclude=bool(filters.get("categoryExclude")),
        account_ids=account_ids, account_exclude=bool(filters.get("accountExclude")),
        transaction_type=filters.get("type") or None,
        amount_min=float(filters["amountMin"]) if filters.get("amountMin") else None,
        amount_max=float(filters["amountMax"]) if filters.get("amountMax") else None,
        search=filters.get("search") or None,
    )


def _bucket_totals(txns: list[Transaction], key_fn) -> dict[str, dict[str, float]]:
    buckets: dict[str, dict[str, float]] = {}
    for t in txns:
        if t.category.is_transfer:
            continue  # neither income nor spending
        bucket = buckets.setdefault(key_fn(t.date), {"income": 0.0, "expenses": 0.0})
        if t.transaction_type == TransactionType.income:
            bucket["income"] += t.amount
        else:
            bucket["expenses"] += t.amount
    return buckets


def regenerate_saved_view_tab(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str,
                               view: SavedView) -> int:
    """One tab per saved view (e.g. "Personal Expenses"), named after it -
    Monthly/Yearly/Weekly breakdowns of whatever matches that view's filter.
    Reports plain Income/Expenses/Net per bucket rather than the fuller SIP/
    cash-savings split the whole-dataset monthly tabs use - a filtered
    subset (e.g. one category) doesn't cleanly map onto that breakdown."""
    filters = json.loads(view.filters)
    txns = _saved_view_transactions(session, filters)
    monthly = _bucket_totals(txns, period_key_for)
    yearly = _bucket_totals(txns, year_key_for)
    weekly = _bucket_totals(txns, week_key_for)

    grid: list[list] = [[view.name], [NOTE], []]
    header_rows0: list[tuple[int, int]] = []
    currency_ranges: list[tuple[int, int, int, int]] = []

    def _add_section(title: str, buckets: dict[str, dict[str, float]], limit: Optional[int] = None) -> None:
        grid.append([title])
        header_rows0.append((len(grid), 4))
        grid.append(["Period", "Income", "Expenses", "Net"])
        data_start0 = len(grid)
        keys = sorted(buckets)[-limit:] if limit else sorted(buckets)
        for key in keys:
            b = buckets[key]
            grid.append([key, round(b["income"], 2), round(b["expenses"], 2), round(b["income"] - b["expenses"], 2)])
        currency_ranges.append((data_start0, len(grid), 1, 4))
        grid.append([])

    _add_section("Monthly", monthly)
    _add_section("Yearly", yearly)
    _add_section("Weekly (last 26)", weekly, limit=26)

    return _rewrite_tab(sheets, spreadsheet_id, view.name, grid, header_rows0, currency_ranges, [],
                 currency.get(session).sheet_pattern)


# The Sheets whose Config tab this run of the app has written. The first one
# is written whatever the app remembers: someone, or an older version of the
# app, may have changed the tab since, and remembering what was written
# can't notice that.
_config_written_this_run: set[str] = set()


def regenerate_config_tab(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str) -> None:
    grid, header_rows0, currency_ranges = _config_grid(session)
    if isinstance(sheets, _ReportTabs) and spreadsheet_id not in _config_written_this_run:
        sheets.remember("Config", None)
    _rewrite_tab(sheets, spreadsheet_id, "Config", grid, header_rows0, currency_ranges, [],
                 currency.get(session).sheet_pattern)
    AppSettingRepository(session).set(CONFIG_WRITTEN_KEY, _config_fingerprint(spreadsheet_id, session, grid))
    session.commit()
    _config_written_this_run.add(spreadsheet_id)  # as each report tab: held open, it would lock out a change made meanwhile


def _config_fingerprint(spreadsheet_id: str, session: Session, grid: list[list]) -> str:
    return spreadsheet_id + " " + hashlib.sha256(
        repr((LAYOUT, grid, currency.get(session).sheet_pattern)).encode()).hexdigest()[:24]


def config_tab_if_changed(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str) -> bool:
    """The Config tab alone, when what it holds changed since it was written:
    a category colour, a budget, the chart colours, a balance... The report
    tabs only follow changed transactions, so without this a settings change
    reached the Sheet, and the phone, only with the next changed transaction.
    Compared here first, so a quiet sync costs no Google call."""
    grid, _, _ = _config_grid(session)
    if spreadsheet_id in _config_written_this_run and \
            AppSettingRepository(session).get(CONFIG_WRITTEN_KEY) == _config_fingerprint(spreadsheet_id, session, grid):
        return False
    regenerate_config_tab(session, _ReportTabs(sheets, spreadsheet_id, session), spreadsheet_id)
    return True


def _config_grid(session: Session) -> tuple[list[list], list[tuple[int, int]], list[tuple[int, int, int, int]]]:
    """Exports the config that otherwise only lives in the local database -
    each category's color/counts_as_expense/is_essential flags, per-category
    budget goals, and the Net Savings goal - so nothing needed to reproduce
    the Dashboard's numbers is local-only. Written here rather than left for
    a read-only consumer (e.g. a phone-only viewer with no database of its
    own) to have to guess at defaults for data it has no other way to see."""
    categories = CategoryRepository(session).list(include_inactive=True)
    budgets = BudgetRepository(session).list()
    savings_goals = list(session.scalars(select(SavingsGoal)))

    # These come before any section: an older phone skips what it finds there.
    grid: list[list] = [["App Configuration"], [NOTE], ["Currency", currency.get(session).code],
                        ["Not Recurring", json.dumps(recurring.ignored(session), ensure_ascii=False)], []]
    header_rows0: list[tuple[int, int]] = []

    # Sections before Category Groups: an older phone skips everything up to
    # there (it would read a section after Saved Views as more saved views).
    # The phone replaces each of these tables whole with what is here.
    def section(title: str, header: list[str], rows) -> None:
        grid.append([title])
        header_rows0.append((len(grid), len(header)))
        grid.append(header)
        grid.extend(rows)
        grid.append([])

    from app.api.appearance import PALETTE_SETTING_KEYS
    from app.dashboard.unusual import dismissed
    settings_repo = AppSettingRepository(session)
    section("Chart Colors", ["Key", "Color"],
            ([name, settings_repo.get(key)] for name, key in PALETTE_SETTING_KEYS.items() if settings_repo.get(key)))
    section("Unusual Dismissed", ["Transaction ID"], ([t] for t in dismissed(session)))
    section("Balance Checks", ["Account", "Date", "Balance"],
            ([name, day.isoformat(), balance] for name, day, balance in session.execute(
                select(Account.name, BalanceCheck.date, BalanceCheck.balance).join(Account, Account.id == BalanceCheck.account_id)
                .order_by(Account.name, BalanceCheck.date))))
    section("Transfer Links", ["Transaction ID", "Other Profile", "Other Transaction ID", "Previous Category"],
            ([t.transaction_id, t.other_profile, t.other_transaction_id, t.previous_category or ""]
             for t in session.scalars(select(TransferLink).order_by(TransferLink.transaction_id))))
    section("Dismissed Recurring Income", ["Amount", "Period"],
            ([d.amount, d.period_key] for d in session.scalars(
                select(DismissedRecurringIncome).order_by(DismissedRecurringIncome.period_key, DismissedRecurringIncome.amount))))

    # Groups come before Categories so a reader (the phone) has every group
    # in place before it assigns categories to them.
    grid.append(["Category Groups"])
    header_rows0.append((len(grid), 4))
    grid.append(["Key", "Name", "Color", "Counts As Expense"])
    for g in CategoryGroupRepository(session).list():
        grid.append([g.key, g.name, g.color_hex, str(g.counts_as_expense)])
    grid.append([])

    grid.append(["Categories"])
    header_rows0.append((len(grid), 6))
    grid.append(["Category", "Color", "Counts As Expense", "Is Essential", "Group", "Transfer"])
    for c in categories:
        grid.append([c.name, c.color_hex, str(c.counts_as_expense), str(c.is_essential), c.group.key if c.group else "",
                     str(c.is_transfer)])
    grid.append([])

    grid.append(["KPIs"])
    header_rows0.append((len(grid), 4))
    grid.append(["Name", "Formula", "Format", "Description"])
    for k in KpiRepository(session).list():
        grid.append([k.name, k.formula, k.format, k.description or ""])
    grid.append([])

    grid.append(["Budgets (blank Period = recurring monthly default)"])
    header_rows0.append((len(grid), 3))
    grid.append(["Category", "Period", "Goal Amount"])
    currency_ranges: list[tuple[int, int, int, int]] = []
    budgets_start0 = len(grid)
    for b in budgets:
        grid.append([b.category.name, b.period_key or "", b.goal_amount])
    currency_ranges.append((budgets_start0, len(grid), 2, 3))
    grid.append([])

    grid.append(["Savings Goal (blank Period = recurring monthly default)"])
    header_rows0.append((len(grid), 2))
    grid.append(["Period", "Goal Amount"])
    goals_start0 = len(grid)
    for g in savings_goals:
        grid.append([g.period_key or "", g.goal_amount])
    currency_ranges.append((goals_start0, len(grid), 1, 2))
    grid.append([])

    # Just name + the raw filters JSON (category/account ids, search, type -
    # see SavedViewRepository) - a read-only consumer with no database of
    # its own (the Android host) applies these exactly like the desktop
    # Transactions page does, and the export/import bundle carries the same
    # shape (see app/imports/export_import.py).
    grid.append(["Saved Views"])
    header_rows0.append((len(grid), 2))
    grid.append(["Name", "Filters (JSON)"])
    for v in session.scalars(select(SavedView)):
        grid.append([v.name, v.filters])
    return grid, header_rows0, currency_ranges


def regenerate_viewer_manifest(sheets: GoogleSheetsService, manifest_spreadsheet_id: str) -> None:
    """Publishes every onboarded user's name + spreadsheet_id + password hash
    to a dedicated tab in a SEPARATE spreadsheet
    (settings.viewer_manifest_spreadsheet_id) - the only way the Android
    read-only host learns which viewers exist (see android/app/src/main/
    python/viewers.py's refresh_manifest()); the phone has no "add viewer"
    UI of its own, onboarding a person only ever happens here on desktop.
    Excludes the admin profile (no financial data of its own, nothing to
    view) and anyone without a spreadsheet_id set yet (nothing to pull).
    Takes no `session`/user-database `spreadsheet_id` - this reads the
    registry (all users), not one user's own database.

    The password hash (PBKDF2-HMAC-SHA256, salted - see
    user_registry.py's _hash_password) is published as-is, never the
    plaintext - same reasoning as storing it in the registry in the first
    place. The Account column lets the phone show the same account login
    the desktop has; phones built before it existed ignore it and use the
    hash per profile. A profile whose account is in the trash is left out
    entirely, matching the desktop, where that account can't be logged into.

    A tenant that belongs to an Account (see UserRegistry.
    set_tenant_account) has no password_hash of its OWN anymore - its own
    account's login replaces it on desktop (app/api/users.py's
    activate_user) - so it is published with that ACCOUNT's password hash
    instead, applied uniformly to every tenant it owns. A tenant with neither (account-less, no password, or an account
    with no password of its own yet) published an empty string, and the
    phone then requires none to switch to them either, mirroring
    UserRegistry.verify_password's own "no password = open" behavior."""
    grid: list[list] = []
    header_rows0 = [(len(grid), 4)]
    grid.append(["Name", "Spreadsheet ID", "Password Hash", "Account"])
    for u in registry.list_users():
        if u["username"] == ADMIN_USERNAME:
            continue
        account = registry.get_account(u["account"]) if u.get("account") else None
        if u.get("account") and account is None:
            continue
        spreadsheet_id = u.get("spreadsheet_id") or _recover_spreadsheet_id_from_own_db(u)
        if not spreadsheet_id:
            continue
        password_hash = u.get("password_hash", "")
        if account is not None:
            password_hash = account.get("password_hash", "")
        grid.append([u["username"], spreadsheet_id, password_hash, u.get("account") or ""])
    _rewrite_tab(sheets, manifest_spreadsheet_id, "Viewers", grid, header_rows0, [], [])


def _recover_spreadsheet_id_from_own_db(user_entry: dict) -> Optional[str]:
    """This denormalized copy (see UserRegistry.set_spreadsheet_id's
    docstring) exists purely so regenerate_viewer_manifest doesn't have to
    open every user's own database - but it CAN drift out of sync with the
    real source of truth (that user's own app_settings row), silently
    dropping them from the Viewers tab even though sync works fine for them
    on desktop (a real incident, not hypothetical - this is what fixed
    "Android only showing one viewer" once already). Falls back to reading
    their own database directly, and heals the registry so this doesn't
    have to run again for them."""
    from app.core.db import session_for
    from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository

    db_file = user_entry.get("db_file")
    if not db_file:
        return None
    try:
        with session_for(db_file) as session:
            spreadsheet_id = AppSettingRepository(session).get(SPREADSHEET_ID_KEY)
    except Exception:
        return None
    if spreadsheet_id:
        registry.set_spreadsheet_id(user_entry["username"], spreadsheet_id)
    return spreadsheet_id


def _tags_cell(row: list) -> list[str]:
    """The Tags column of a Registry Backup row: a JSON list, or nothing."""
    try:
        tags = json.loads(row[5]) if len(row) >= 6 and row[5] else []
    except ValueError:
        return []
    return [t for t in tags if isinstance(t, str) and t.strip()] if isinstance(tags, list) else []


def regenerate_registry_backup(sheets: GoogleSheetsService, manifest_spreadsheet_id: str) -> None:
    """A disaster-recovery backup of the WHOLE registry (users_registry.yaml)
    to a second tab in the same manifest spreadsheet - unlike the "Viewers"
    tab above, this includes EVERY user (admin included) and every field
    needed to reconstruct a working registry entry (db_file, password_hash),
    not just who's Android-viewable. users_registry.yaml is the one piece
    of desktop state with no other backup: each user's own .db file
    functions as its own Sheets-backed backup (see restore_registry_from_
    backup()'s docstring for why that's NOT true of the registry itself).
    Called from the same trigger points as regenerate_viewer_manifest()
    (see app/sync/scheduler.py's publish_viewer_manifest())."""
    grid: list[list] = []
    header_rows0 = [(len(grid), 6)]
    # Also where the phone takes each profile's colour and tags from.
    grid.append(["Username", "DB File", "Password Hash", "Spreadsheet ID", "Color", "Tags"])
    for u in registry.list_users():
        grid.append([u["username"], u["db_file"], u.get("password_hash", ""), u.get("spreadsheet_id", ""), u.get("color", ""),
                     json.dumps(u["tags"], ensure_ascii=False) if u.get("tags") else ""])
    _rewrite_tab(sheets, manifest_spreadsheet_id, "Registry Backup", grid, header_rows0, [], [])


def restore_registry_from_backup(sheets: GoogleSheetsService, manifest_spreadsheet_id: str) -> list[str]:
    """Disaster recovery for a lost/corrupted users_registry.yaml: reads
    the "Registry Backup" tab (see regenerate_registry_backup() above) and
    re-adds any username missing from the CURRENT registry, pointing at
    their ORIGINAL db_file - this reattaches an orphaned .db file (which
    survives on disk even when the registry listing it is gone) rather
    than creating a new empty one, and restores their password hash as-is
    (never re-hashed - see UserRegistry.restore_entry()). Never touches or
    overwrites an entry that already exists. Returns the usernames it
    actually restored, so a caller (e.g. the CLI) can report what happened.

    This is the backup users_registry.yaml itself has never had: each
    user's OWN data is already safe (it's just a mirror of their Google
    Sheet, re-pullable), but the registry mapping "which username owns
    which .db file, with which password" exists ONLY in that one local
    JSON file until this backup existed."""
    rows = sheets.get_rows(manifest_spreadsheet_id, "Registry Backup")
    restored = []
    for row in rows[1:]:  # row 0 is the header
        if len(row) < 2 or not row[0] or not row[1]:
            continue
        username, db_file = row[0], row[1]
        if registry.exists(username):
            continue
        entry = {"username": username, "db_file": db_file}
        if len(row) >= 3 and row[2]:
            entry["password_hash"] = row[2]
        if len(row) >= 4 and row[3]:
            entry["spreadsheet_id"] = row[3]
        if len(row) >= 5 and re.fullmatch(r"#[0-9A-Fa-f]{6}", row[4] or ""):
            entry["color"] = row[4].upper()
        tags = _tags_cell(row)
        if tags:
            entry["tags"] = tags
        registry.restore_entry(entry)
        restored.append(username)
    return restored


def recover_registry_after_fresh_bootstrap(sheets: GoogleSheetsService, manifest_spreadsheet_id: str) -> list[str]:
    """Called once, only by app/main.py's on_startup() when app/core/db.py's
    REGISTRY_WAS_BOOTSTRAPPED is True - i.e. users_registry.yaml was missing
    ENTIRELY this run (UserRegistry.ensure_admin_exists() just created a
    bare placeholder), not merely missing a few users (that's
    restore_registry_from_backup()'s job as-is, already safe to call
    anytime since it never touches an existing entry).

    That placeholder's own bare "admin" entry (no password, no spreadsheet)
    would otherwise block restoring the REAL admin row from the backup -
    restore_registry_from_backup() never overwrites an existing entry - so
    it's removed first, but ONLY if it's still in that exact just-
    bootstrapped shape (the only user, no password, no spreadsheet) AND the
    Sheets backup actually has its own admin row to replace it with. A
    deliberately-configured admin with no password by choice is never at
    risk: this only ever runs once, in the same startup tick the bare
    placeholder was created.

    Returns the usernames restored - app/main.py checks this to decide
    whether the engine needs rebinding, since removing admin here can
    change which user restore_registry_from_backup() lands on as active."""
    rows = sheets.get_rows(manifest_spreadsheet_id, "Registry Backup")
    sheet_has_admin_row = any(row and row[0] == ADMIN_USERNAME and len(row) >= 2 and row[1] for row in rows[1:])
    admin = registry.get_user(ADMIN_USERNAME)
    is_bare_bootstrap_admin = (
        admin is not None and not admin.get("password_hash") and not admin.get("spreadsheet_id")
        and len(registry.list_users()) == 1
    )
    if sheet_has_admin_row and is_bare_bootstrap_admin:
        registry.remove_user(ADMIN_USERNAME)
    return restore_registry_from_backup(sheets, manifest_spreadsheet_id)


def apply_password_resets_from_backup(sheets: GoogleSheetsService, manifest_spreadsheet_id: str) -> list[str]:
    """Password reset via the Sheet, not a local file edit: clear a user's
    Password Hash cell in the "Registry Backup" tab (by hand, in Sheets) and
    run this to clear it locally too - the profile goes back to the open
    "no password set" state (see UserRegistry.verify_password's docstring),
    same as any profile that's never had one, and a new password can be set
    through Settings as usual. Deliberately the opposite of
    restore_registry_from_backup()'s "never touch an existing entry" rule -
    that one is disaster recovery for a LOST registry; this one is a
    deliberate, explicit action gated by nothing but edit access to the
    backup sheet, so it only ever acts on an explicit blank cell, never on
    a missing row or a sheet read/parse failure.

    Local-only: does NOT republish the backup tab afterward - it already
    shows no password for this user (that's what triggered the reset), so
    there's nothing to push back. Returns the usernames actually reset."""
    rows = sheets.get_rows(manifest_spreadsheet_id, "Registry Backup")
    reset = []
    for row in rows[1:]:  # row 0 is the header
        if not row or not row[0]:
            continue
        username = row[0]
        sheet_hash = row[2] if len(row) >= 3 else ""
        if sheet_hash or not registry.exists(username) or not registry.has_password(username):
            continue
        registry.clear_password(username)
        reset.append(username)
    return reset


def regenerate_all(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str,
                   on_tab: Callable[[int, int], None] = lambda done, total: None,
                   should_stop: Callable[[], bool] = lambda: False) -> Optional[dict]:
    """`on_tab(done, total)` is called before the first tab and after each one:
    with Google's calls-per-minute limit a full round takes minutes. Returns
    None if `should_stop` ended it early; the next round skips what's done."""
    sheets = _ReportTabs(sheets, spreadsheet_id, session)
    periods = list(session.scalars(select(MonthlyPeriod).order_by(MonthlyPeriod.period_key)))
    views = list(session.scalars(select(SavedView)))
    separate_from, years = periods_mod.first_separate_month(), {}
    for p in periods:
        if p.period_key < separate_from:
            years.setdefault(p.period_key[:4], []).append(p.period_key)
    # Someone's own tab with a year for a name is not ours to write in.
    taken = sheets.not_ours(list(years)) | {v.name for v in views if v.name in years}
    for year in taken:
        del years[year]
    months = [p for p in periods if p.period_key >= separate_from or p.period_key[:4] in taken]

    def saved_view(view: SavedView) -> None:
        gid = regenerate_saved_view_tab(session, sheets, spreadsheet_id, view)
        if view.sheet_gid != gid:
            view.sheet_gid = gid

    tabs = [
        lambda: regenerate_dashboard(session, sheets, spreadsheet_id),
        lambda: regenerate_config_tab(session, sheets, spreadsheet_id),
        *(partial(regenerate_month_tab, session, sheets, spreadsheet_id, p) for p in months),
        *(partial(regenerate_year_tab, session, sheets, spreadsheet_id, year, years[year]) for year in years),
        lambda: regenerate_monthly_breakdown(session, sheets, spreadsheet_id),
        lambda: regenerate_weekly_summary(session, sheets, spreadsheet_id),
        lambda: regenerate_yearly_summary(session, sheets, spreadsheet_id),
        *(partial(saved_view, v) for v in views),
    ]
    on_tab(0, len(tabs))
    for done, regenerate in enumerate(tabs, start=1):
        if should_stop():
            return None
        regenerate()
        on_tab(done, len(tabs))

    return {
        "dashboard": True, "months": len(months), "years": len(years), "years_not_merged": sorted(taken), "monthly_breakdown": True, "weekly": True, "yearly": True,
        "saved_views": len(views),
    }
