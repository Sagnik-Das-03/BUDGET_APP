import re
from datetime import date as date_type

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import MonthlyPeriod, SavedView, Transaction
from app.sheets.adapter import GoogleSheetsService
from app.utils import month_label_for, period_key_for, shift_period_key
from typing import Optional

PERIOD_RE = re.compile(r"^\d{4}-\d{2}$")
YEAR_RE = re.compile(r"^\d{4}$")
SEPARATE_MONTHS = 3

RESERVED_SHEET_NAMES = {"Transactions", "Dashboard", "Config", "Monthly Breakdown", "Weekly Summary", "Yearly Summary"}


def first_separate_month() -> str:
    """This month and the two before it have a tab each. Anything older is
    merged into one tab per year: a tab per month would reach Google's limits,
    and take minutes to write."""
    return shift_period_key(period_key_for(date_type.today()), 1 - SEPARATE_MONTHS)


def ensure_period(session: Session, period_key: str, *, discovered_from_sheet: bool = False,
                   sheet_gid: Optional[int] = None) -> MonthlyPeriod:
    existing = session.scalar(select(MonthlyPeriod).where(MonthlyPeriod.period_key == period_key))
    if existing:
        if sheet_gid is not None:
            existing.sheet_gid = sheet_gid
        return existing
    period = MonthlyPeriod(
        period_key=period_key, label=month_label_for(period_key),
        discovered_from_sheet=discovered_from_sheet, sheet_gid=sheet_gid,
    )
    session.add(period)
    session.flush()
    return period


def ensure_periods_for_transactions(session: Session) -> list[str]:
    """Registers a MonthlyPeriod for every period_key present in the transaction data
    (any year, past or future) - satisfies 'works indefinitely across years' (spec section 7)."""
    period_keys = sorted({p for p, in session.execute(select(Transaction.period_key).distinct())})
    for pk in period_keys:
        ensure_period(session, pk)
    return period_keys


def reorder_period_tabs(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str,
                         descending: bool = True) -> dict:
    """Re-sorts the dated (YYYY-MM and YYYY) tabs left to right by period -
    newest first by default (descending=True), oldest first if False (see
    Settings' tab order control). A new period tab is always just appended
    wherever the tab bar happens to end at creation time, so left alone
    they drift into a jumbled, non-chronological order over time.

    Final layout: Transactions, Dashboard, Config, Yearly Summary, Monthly
    Breakdown, Weekly Summary, then each saved view's own tab (see
    app/sync/reports.py's regenerate_saved_view_tab) in whatever order
    SavedView rows come back in, then every dated tab in the chosen order.
    Any other, unrecognized tab (a user's own custom sheet) is left in its
    current relative position, appended after all of the above rather than
    disturbed."""
    all_sheets = sheets.get_sheets(spreadsheet_id)
    by_title = {s.title: s.sheet_id for s in all_sheets}

    # A year's tab holds the months before the separate ones, so it sorts below them.
    dated_titles = sorted((t for t in by_title if PERIOD_RE.match(t) or YEAR_RE.match(t)), reverse=descending)
    front = [t for t in ("Transactions", "Dashboard", "Config", "Yearly Summary", "Monthly Breakdown", "Weekly Summary")
             if t in by_title]
    saved_view_titles = [v.name for v in session.scalars(select(SavedView)) if v.name in by_title]
    placed = set(front) | set(saved_view_titles) | set(dated_titles)
    other = [s.title for s in all_sheets if s.title not in placed]

    target_titles = front + saved_view_titles + dated_titles + other
    target_ids = [by_title[t] for t in target_titles]
    current_ids = [s.sheet_id for s in all_sheets]

    if target_ids == current_ids:
        return {"reordered": False}
    sheets.reorder_sheets(spreadsheet_id, target_ids)
    return {"reordered": True}


def discover_sheet_periods(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str) -> list[str]:
    """Registers any YYYY-MM tab a user created by hand directly in Sheets, so the app
    doesn't try to (re-)create a duplicate for it (spec section 8)."""
    discovered = []
    for sheet_info in sheets.get_sheets(spreadsheet_id):
        title = sheet_info.title
        if title in RESERVED_SHEET_NAMES or not PERIOD_RE.match(title):
            continue
        existing = session.scalar(select(MonthlyPeriod).where(MonthlyPeriod.period_key == title))
        if not existing:
            ensure_period(session, title, discovered_from_sheet=True, sheet_gid=sheet_info.sheet_id)
            discovered.append(title)
        elif existing.sheet_gid != sheet_info.sheet_id:
            existing.sheet_gid = sheet_info.sheet_id
    return discovered
