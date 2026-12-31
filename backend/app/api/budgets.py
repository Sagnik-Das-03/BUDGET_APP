from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.db import get_session
from app.dashboard import goal_math
from app.dashboard import envelope_sets, envelopes
from app.dashboard.calculations import period_key_for
from app.money.transfers import other_profiles
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.schemas import BudgetIn
from app.security.user_registry import registry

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
    base = goal_math.income_base(session, this)
    median = base["median"] if base else None
    return {"base": base, "goals": [
        {"category": b.category.name, "period_key": b.period_key, "goal_percent": b.goal_percent, "fixed": b.fixed,
         "goal_amount": goal_math.goal_amount(b, median if b.period_key in (None, this) else None)}
        for b in BudgetRepository(session).list()]}


@router.get("/envelopes")
def envelope_view(session: Session = Depends(get_session)):
    """This month's envelopes, what's safe to spend, and what was left unspent
    each of the last 12 months."""
    _adopt(session)
    return envelopes.view(session)


class SetSourceIn(BaseModel):
    source: Literal["current", "spending", "profile", "saved"]
    name: str = Field(default="", max_length=64)  # the profile or the saved set


class SetIn(BaseModel):
    goals: dict[str, float]


class SaveSetIn(SetIn):
    name: str = Field(max_length=envelope_sets.MAX_NAME)


def _set_error(action, *args):
    try:
        return action(*args)
    except envelope_sets.SetError as e:
        raise HTTPException(409, str(e)) from e


@router.get("/sets")
def envelope_set_sources(session: Session = Depends(get_session)):
    """Where a set can come from: the saved sets and the account's other profiles."""
    return {"saved": envelope_sets.saved(session),
            "profiles": [u["username"] for u in other_profiles(registry.get_active() or "")]}


@router.post("/sets/source")
def envelope_set_from(payload: SetSourceIn, session: Session = Depends(get_session)):
    """A set from one of the three places, and what applying it would do."""
    if payload.source == "current":  # to save as a set
        goals = envelope_sets.goals_now(session)
    elif payload.source == "spending":
        goals = _set_error(envelope_sets.from_spending, session)
    elif payload.source == "profile":
        # Only another profile of the same account, by this computer's own list.
        other = next((u for u in other_profiles(registry.get_active() or "") if u["username"] == payload.name), None)
        if other is None:
            raise HTTPException(404, f"{payload.name} isn't another profile of your account.")
        goals = envelope_sets.from_profile(other["db_file"])
    else:
        found = next((s for s in envelope_sets.saved(session) if s["name"] == payload.name), None)
        if found is None:
            raise HTTPException(404, f"There's no saved set {payload.name!r}.")
        goals = found["goals"]
    if not goals:
        raise HTTPException(409, "That has no goals to use.")
    return {"goals": goals, **_set_error(envelope_sets.preview, session, goals)}


@router.post("/sets/preview")
def envelope_set_preview(payload: SetIn, session: Session = Depends(get_session)):
    """Each goal of the set next to the one now, and what is missing, before anything is replaced."""
    return _set_error(envelope_sets.preview, session, payload.goals)


@router.post("/sets/apply")
def envelope_set_apply(payload: SetIn, session: Session = Depends(get_session)):
    """Replaces this profile's monthly goals with the set."""
    return _set_error(envelope_sets.apply, session, payload.goals)


@router.post("/sets/save")
def envelope_set_save(payload: SaveSetIn, session: Session = Depends(get_session)):
    """Saves the set under a name in this profile, to apply again later."""
    return {"saved": _set_error(envelope_sets.save, session, payload.name, payload.goals)}


@router.delete("/sets/{name}")
def envelope_set_delete(name: str, session: Session = Depends(get_session)):
    """Forgets a saved set. The goals it filled in stay."""
    return {"saved": envelope_sets.delete(session, name)}


@router.get("/suggestions")
def budget_suggestions(session: Session = Depends(get_session)):
    """A monthly budget per spending category from its last 6 full months."""
    return goal_math.budget_suggestions(session)


@router.post("")
def set_budget(payload: BudgetIn, session: Session = Depends(get_session)):
    cat_repo = CategoryRepository(session)
    category = cat_repo.get_by_name(payload.category)
    if not category:
        raise HTTPException(404, f"Category {payload.category!r} not found")
    if (payload.goal_percent is None) == (payload.goal_amount is None):
        raise HTTPException(422, "Give the goal as a percent or as an amount.")
    if payload.fixed and payload.goal_amount is None:
        raise HTTPException(422, "A fixed goal is an amount.")
    base = goal_math.income_base(session, payload.period_key or period_key_for(date.today()))
    median = base["median"] if base else None
    if payload.goal_percent is not None:
        if not 0 < payload.goal_percent <= 100:
            raise HTTPException(422, "A goal is more than 0% and at most 100% of the monthly budget.")
        if not median:
            raise HTTPException(409, f"There's no monthly budget yet: it needs income in {goal_math.BASE_MIN_MONTHS} of the "
                                     f"last {goal_math.BASE_MONTHS} months. Set the goal as an amount for now.")
        percent, amount = payload.goal_percent, round(median * payload.goal_percent / 100, 2)
    else:
        if payload.goal_amount <= 0:
            raise HTTPException(422, "Enter a goal greater than 0.")
        # Kept as a percent whenever there's a budget, so it follows income;
        # a fixed one stays this amount.
        amount = payload.goal_amount
        percent = None if payload.fixed or not median else round(payload.goal_amount / median * 100, 4)
    if median:
        _within_budget(session, payload.period_key or period_key_for(date.today()), median, category.name, amount)
    budget = BudgetRepository(session).set_goal(category, amount, payload.period_key, percent, fixed=payload.fixed)
    session.commit()
    return {"category": category.name, "period_key": budget.period_key, "goal_amount": budget.goal_amount,
            "goal_percent": budget.goal_percent, "fixed": budget.fixed}


def _within_budget(session: Session, period_key: str, median: float, category: str, amount: float) -> None:
    """All the month's goals together stay within the monthly budget: more
    can't be planned than comes in. Refused (409) with what is left to plan.
    Lowering a goal always goes through, even while the goals are over (the
    income fell since they were set)."""
    goals = envelopes._goals(session, period_key, median)
    others = sum(goal for name, (_, goal) in goals.items() if name != category)
    now = goals[category][1] if category in goals else 0.0
    if others + amount > median + 0.5 and amount > now + 0.005:  # half a rupee: rounding of percents
        total, left = (others + amount) / median * 100, max(median - others, 0.0)
        shown = f"{total:.1f}%" if round(total, 1) > 100 else "over 100%"
        raise HTTPException(409, f"All goals together would come to {shown} of the monthly budget, more than comes in. "
                                 + ("Lower another goal first." if left <= 0.5 else
                                    f"This one can be at most {left / median * 100:.2f}".rstrip("0").rstrip(".")
                                    + f"% of it ({left:,.0f})."))


@router.delete("/{category_name}")
def clear_budget(category_name: str, period_key: Optional[str] = None, session: Session = Depends(get_session)):
    cat_repo = CategoryRepository(session)
    category = cat_repo.get_by_name(category_name)
    if not category:
        raise HTTPException(404, f"Category {category_name!r} not found")
    cleared = BudgetRepository(session).clear_goal(category, period_key)
    session.commit()
    return {"ok": True, "cleared": cleared}
