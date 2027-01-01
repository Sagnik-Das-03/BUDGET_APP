from datetime import date as date_type

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.dashboard import calculations as calc, goal_math, insights, ranges
from app.dashboard import forecast as forecasting
from app.dashboard import merchants as merchant_spending
from app.dashboard import unusual as unusual_spending
from app.core.db import get_session
from app.core.utils import period_key_for
from typing import Optional

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

@router.get("/summary")
def summary(range: str = "this_month", date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
            session: Session = Depends(get_session)):
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    return calc.totals(session, d_from, d_to)


@router.get("/by_category")
def by_category(range: str = "this_month", type: str = "Expense",
                 date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
                 session: Session = Depends(get_session)):
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    return calc.by_category(session, d_from, d_to, transaction_type=type)


@router.get("/trend")
def trend(granularity: str = Query("monthly", pattern="^(weekly|monthly|yearly)$"), limit: Optional[int] = None,
          session: Session = Depends(get_session)):
    if granularity == "weekly":
        return calc.weekly_trend(session, limit=limit or 12)
    if granularity == "yearly":
        return calc.yearly_trend(session)
    return calc.monthly_trend(session, limit=limit)


@router.get("/trend_for_range")
def trend_for_range(range: str = "this_year", date_from: Optional[date_type] = None,
                     date_to: Optional[date_type] = None, session: Session = Depends(get_session)):
    """Auto-picks the breakdown granularity for the given range - This week -> daily,
    This month -> weekly, This Year -> monthly, All Time -> yearly."""
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    return calc.trend_for_range(session, range, d_from, d_to)


@router.get("/monthly_breakdown")
def monthly_breakdown(session: Session = Depends(get_session)):
    return calc.monthly_breakdown(session)


@router.get("/category_drilldown")
def category_drilldown(range: str = "this_month", type: str = Query("Expense", pattern="^(Expense|Income)$"),
                        date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
                        top: Optional[int] = Query(None, ge=1), session: Session = Depends(get_session)):
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    return calc.category_drilldown(session, d_from, d_to, transaction_type=type, top=top)


@router.get("/highlights")
def highlights(range: str = "this_month", date_from: Optional[date_type] = None,
               date_to: Optional[date_type] = None, session: Session = Depends(get_session)):
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    result = calc.highlights(session, d_from, d_to)
    result["comparison"] = calc.period_comparison(session, range, d_from, d_to, today=date_type.today())
    return result


@router.get("/category_trends")
def category_trends(range: str = "this_month", type: str = "Expense",
                     date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
                     session: Session = Depends(get_session)):
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    return calc.category_trends(session, range, d_from, d_to, transaction_type=type, today=date_type.today())


@router.get("/category_volatility")
def category_volatility(months: int = 6, session: Session = Depends(get_session)):
    return insights.category_volatility(session, months=months)


@router.get("/spending_pattern")
def spending_pattern(range: str = "this_month", date_from: Optional[date_type] = None,
                      date_to: Optional[date_type] = None, session: Session = Depends(get_session)):
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    return insights.spending_pattern(session, d_from, d_to)


@router.get("/essential_split")
def essential_split(range: str = "this_month", date_from: Optional[date_type] = None,
                     date_to: Optional[date_type] = None, session: Session = Depends(get_session)):
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    return insights.essential_vs_discretionary(session, d_from, d_to)


@router.get("/savings_streak")
def savings_streak(session: Session = Depends(get_session)):
    return insights.savings_streak(session)


@router.get("/spend_concentration")
def spend_concentration(range: str = "this_month", top_n: int = 3, date_from: Optional[date_type] = None,
                         date_to: Optional[date_type] = None, session: Session = Depends(get_session)):
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    return insights.spend_concentration(session, d_from, d_to, top_n=top_n)


@router.get("/budget_vs_actual")
def budget_vs_actual(period_key: Optional[str] = None, session: Session = Depends(get_session)):
    pk = period_key or period_key_for(date_type.today())
    return goal_math.budget_vs_actual(session, pk)


@router.get("/budget_alerts")
def budget_alerts(period_key: Optional[str] = None, threshold: float = 0.9, session: Session = Depends(get_session)):
    pk = period_key or period_key_for(date_type.today())
    return goal_math.budget_alerts(session, pk, warning_threshold=threshold)


@router.get("/forecast")
def forecast(session: Session = Depends(get_session)):
    """Where the current month is heading; `ready` is false without two full months to learn from."""
    return forecasting.month_end(session)


@router.get("/merchants")
def merchants(range: str = "this_month", date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
              by: str = Query("money", pattern="^(money|visits)$"), session: Session = Depends(get_session)):
    """The merchants most spent at, or most often, in the range."""
    d_from, d_to = ranges.resolve_range(range, date_from, date_to)
    return merchant_spending.merchants(session, d_from, d_to, by=by)


@router.get("/unusual")
def unusual(session: Session = Depends(get_session)):
    """This month's spending far above what that merchant (or category) usually costs."""
    start, end = ranges.range_this_month(date_type.today())
    return {"items": unusual_spending.unusual(session, start, end)}


class UnusualDismissIn(BaseModel):
    transaction_id: str = Field(min_length=1, max_length=32)


@router.post("/unusual/dismiss")
def dismiss_unusual(payload: UnusualDismissIn, session: Session = Depends(get_session)):
    """"Fine": that one isn't shown again."""
    unusual_spending.dismiss(session, payload.transaction_id)
    session.commit()
    return {"dismissed": True}
