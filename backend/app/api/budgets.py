from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Optional

from app.core.config import settings
from app.core.db import get_session
from app.dashboard import calculations as calc
from app.dashboard import envelopes
from app.dashboard.calculations import period_key_for
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.schemas import BudgetIn

router = APIRouter(prefix="/api/budgets", tags=["budgets"])


def _adopt(session: Session) -> None:
    """Goals saved as amounts become percents once (envelopes.adopt_percents).
    Not on the phone: it only reads what the desktop wrote."""
    if not settings.read_only_mode and envelopes.adopt_percents(session):
        session.commit()


@router.get("")
def list_budgets(session: Session = Depends(get_session)):
    """Each goal as saved, with what it comes to this month and the budget."""
    _adopt(session)
    this = period_key_for(date.today())
    base = calc.income_base(session, this)
    median = base["median"] if base else None
    return {"base": base, "goals": [
        {"category": b.category.name, "period_key": b.period_key, "goal_percent": b.goal_percent,
         "goal_amount": calc.goal_amount(b, median if b.period_key in (None, this) else None)}
        for b in BudgetRepository(session).list()]}


@router.get("/envelopes")
def envelope_view(session: Session = Depends(get_session)):
    """This month's envelopes, what's safe to spend, and what was left unspent
    each of the last 12 months."""
    _adopt(session)
    return envelopes.view(session)


@router.get("/suggestions")
def budget_suggestions(session: Session = Depends(get_session)):
    """A monthly budget per spending category from its last 6 full months."""
    return calc.budget_suggestions(session)


@router.post("")
def set_budget(payload: BudgetIn, session: Session = Depends(get_session)):
    cat_repo = CategoryRepository(session)
    category = cat_repo.get_by_name(payload.category)
    if not category:
        raise HTTPException(404, f"Category {payload.category!r} not found")
    if (payload.goal_percent is None) == (payload.goal_amount is None):
        raise HTTPException(422, "Give the goal as a percent or as an amount.")
    base = calc.income_base(session, payload.period_key or period_key_for(date.today()))
    median = base["median"] if base else None
    if payload.goal_percent is not None:
        if not 0 < payload.goal_percent <= 100:
            raise HTTPException(422, "A goal is more than 0% and at most 100% of the monthly budget.")
        if not median:
            raise HTTPException(409, f"There's no monthly budget yet: it needs income in {calc.BASE_MIN_MONTHS} of the "
                                     f"last {calc.BASE_MONTHS} months. Set the goal as an amount for now.")
        percent, amount = payload.goal_percent, round(median * payload.goal_percent / 100, 2)
    else:
        if payload.goal_amount <= 0:
            raise HTTPException(422, "Enter a goal greater than 0.")
        # Kept as a percent whenever there's a budget, so it follows income.
        amount, percent = payload.goal_amount, round(payload.goal_amount / median * 100, 4) if median else None
    budget = BudgetRepository(session).set_goal(category, amount, payload.period_key, percent)
    session.commit()
    return {"category": category.name, "period_key": budget.period_key, "goal_amount": budget.goal_amount,
            "goal_percent": budget.goal_percent}


@router.delete("/{category_name}")
def clear_budget(category_name: str, period_key: Optional[str] = None, session: Session = Depends(get_session)):
    cat_repo = CategoryRepository(session)
    category = cat_repo.get_by_name(category_name)
    if not category:
        raise HTTPException(404, f"Category {category_name!r} not found")
    cleared = BudgetRepository(session).clear_goal(category, period_key)
    session.commit()
    return {"ok": True, "cleared": cleared}
