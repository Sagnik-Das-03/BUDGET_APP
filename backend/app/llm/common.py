"""What Ask and the period explanation both need."""
from datetime import date, timedelta
from typing import Optional

from app.dashboard import calculations as calc
from app.security.user_registry import registry

RANGE_LABELS = {
    "this_week": "this week", "this_month": "this month", "last_month": "last month",
    "last_3_months": "the last 3 months", "this_year": "this year", "all_time": "all time",
}


def active_username() -> str:
    """Whose data this request runs on. Given to the model as a plain fact, so
    it can use the name instead of guessing one."""
    return registry.get_active() or "the user"


def resolve_named_range(range_key: str, date_from: Optional[date] = None,
                        date_to: Optional[date] = None) -> tuple[Optional[date], Optional[date]]:
    """The dashboard's ranges, plus two it doesn't have but questions do."""
    if range_key == "last_month":
        return calc._range_previous_month(calc.range_this_month()[0])
    if range_key == "last_3_months":
        today = date.today()
        return today - timedelta(days=90), today
    return calc.resolve_range(range_key, date_from, date_to)
