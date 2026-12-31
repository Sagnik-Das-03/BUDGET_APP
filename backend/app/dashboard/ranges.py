"""Date ranges the pages know by name, and the first and last day of a month.
Pure dates: nothing here reads the database."""
from datetime import date as date_type, timedelta
from typing import Optional

from app.core.utils import period_key_for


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


def previous_range(range_: str, date_from: Optional[date_type],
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
        "this_month": lambda: previous_month(date_from),
        "this_year": lambda: range_previous_year(date_from),
        "this_fy": lambda: range_this_fy(date_from - timedelta(days=1)),
    }.get(range_)
    return fn() if fn else None


def previous_month(current_start: date_type) -> tuple[date_type, date_type]:
    prev_last_day = current_start - timedelta(days=1)
    return period_start(period_key_for(prev_last_day)), prev_last_day
