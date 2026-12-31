"""Envelope sets: every envelope's goal filled in at once, instead of one by
one. A set is {category: percent of the monthly budget}, the way goals are
kept (envelopes.py). It comes from one of three places, never from figures
written into the app:

    spending    what this profile actually put in each category: the median
                of the last 6 full months, as a share of the monthly budget
    profile     another profile of the same account, its goals as they are
    saved       one saved here earlier under a name
    current     this profile's own goals now, to save as a set

Applying a set replaces the monthly goals (blank period) of this profile:
those in the set are set, the others are cleared. Goals for one month only
are left alone."""
import json
from datetime import date, timedelta
from typing import Optional

from sqlalchemy.orm import Session

from app.core.db import session_for
from app.dashboard import goal_math
from app.dashboard.calculations import MONTH, _sums, period_key_for
from app.dashboard.ranges import period_start
from app.repositories.app_settings import AppSettingRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository

SAVED_KEY = "envelope_sets"
MAX_SAVED = 20
MAX_NAME = 40
MONTHS, MIN_MONTHS = 6, 4  # like calculations.budget_suggestions: a one-off doesn't become a goal


class SetError(Exception):
    """Why a set can't be made or applied, in words for the person."""


def _percent(value: float) -> float:
    return round(value, 1)


def from_spending(session: Session, today: Optional[date] = None) -> dict[str, float]:
    """Each category's usual month (the median of the last MONTHS full months,
    a month without any counting as zero) as a percent of this month's budget.
    Spending and set-aside categories both; only those with money in at least
    MIN_MONTHS of them. SetError while there is no budget yet."""
    this = period_key_for(today or date.today())
    base = goal_math.income_base(session, this)
    if not base or not base["median"]:
        raise SetError(f"There's no monthly budget yet: it needs income in {goal_math.BASE_MIN_MONTHS} of the last "
                       f"{goal_math.BASE_MONTHS} months.")
    keys, start = [], period_start(this)
    for _ in range(MONTHS):
        start = period_start(period_key_for(start - timedelta(days=1)))
        keys.append(period_key_for(start))
    by_category: dict[str, dict[str, float]] = {}
    for s in _sums(session, start, period_start(this) - timedelta(days=1), per=MONTH):
        if not s.income and not s.category.is_transfer:
            month = by_category.setdefault(s.category.name, {})
            key = period_key_for(period_start(s.key))
            month[key] = month.get(key, 0.0) + s.total
    out = {}
    for name, months in by_category.items():
        if len([v for v in months.values() if v > 0]) < MIN_MONTHS:
            continue
        values = sorted(months.get(k, 0.0) for k in keys)
        mid = len(values) // 2
        typical = values[mid] if len(values) % 2 else (values[mid - 1] + values[mid]) / 2
        percent = _percent(typical / base["median"] * 100)
        if percent > 0:
            out[name] = min(percent, 100.0)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def goals_now(session: Session, today: Optional[date] = None) -> dict[str, float]:
    """This profile's monthly goals as percents. One kept only as an amount (no
    budget when it was set) counts by this month's budget, when there is one."""
    base = goal_math.income_base(session, period_key_for(today or date.today()))
    out = {}
    for b in BudgetRepository(session).list():
        if b.period_key is not None:
            continue
        if b.goal_percent is not None:
            out[b.category.name] = _percent(b.goal_percent)
        elif base and base["median"] and b.goal_amount > 0:
            out[b.category.name] = _percent(b.goal_amount / base["median"] * 100)
    return out


def from_profile(db_file: str) -> dict[str, float]:
    """Another profile's goals. Who may read whose is checked by the caller."""
    with session_for(db_file) as other:
        return goals_now(other)


def _saved(session: Session) -> list[dict]:
    raw = AppSettingRepository(session).get(SAVED_KEY)
    try:
        sets = json.loads(raw) if raw else []
    except ValueError:
        return []
    return [s for s in sets if isinstance(s, dict) and isinstance(s.get("name"), str) and isinstance(s.get("goals"), dict)]


def saved(session: Session) -> list[dict]:
    return _saved(session)


def clean(goals) -> dict[str, float]:
    """A set as sent: category names to percents above 0 and at most 100."""
    if not isinstance(goals, dict) or not goals:
        raise SetError("The set has no goals.")
    out = {}
    for name, percent in goals.items():
        try:
            value = float(percent)
        except (TypeError, ValueError):
            raise SetError(f"{name}: not a percent.") from None
        if not isinstance(name, str) or not 0 < len(name.strip()) <= 64 or not 0 < value <= 100:
            raise SetError(f"{name}: a goal is more than 0% and at most 100%.")
        out[name.strip()] = _percent(value)
    return out


def save(session: Session, name: str, goals: dict[str, float]) -> list[dict]:
    """Saves (or replaces) a set under `name`. Commits."""
    name = name.strip()
    if not 0 < len(name) <= MAX_NAME or "/" in name:
        raise SetError(f"Give the set a name of up to {MAX_NAME} characters, without /.")
    goals = clean(goals)
    sets = [s for s in _saved(session) if s["name"].casefold() != name.casefold()]
    if len(sets) >= MAX_SAVED:
        raise SetError(f"There are {MAX_SAVED} saved sets already: delete one first.")
    sets.append({"name": name, "goals": goals})
    sets.sort(key=lambda s: s["name"].casefold())
    AppSettingRepository(session).set(SAVED_KEY, json.dumps(sets, ensure_ascii=False))
    session.commit()
    return sets


def delete(session: Session, name: str) -> list[dict]:
    sets = [s for s in _saved(session) if s["name"].casefold() != name.strip().casefold()]
    AppSettingRepository(session).set(SAVED_KEY, json.dumps(sets, ensure_ascii=False))
    session.commit()
    return sets


def preview(session: Session, goals: dict[str, float], today: Optional[date] = None) -> dict:
    """What applying would do: each goal now and after, what it comes to, and
    the categories of the set this profile doesn't have (left out)."""
    goals = clean(goals)
    base = goal_math.income_base(session, period_key_for(today or date.today()))
    median = base["median"] if base else None
    here = {c.name for c in CategoryRepository(session).list()}
    now = goals_now(session, today)
    rows = [{"category": name, "now": now.get(name), "after": goals.get(name),
             "amount": round(median * goals[name] / 100, 2) if median and name in goals else None}
            for name in sorted(set(now) | (set(goals) & here), key=lambda n: (-(goals.get(n) or 0), n.casefold()))]
    return {"base": base, "rows": rows, "missing": sorted(set(goals) - here, key=str.casefold),
            "total_percent": _percent(sum(p for n, p in goals.items() if n in here))}


def apply(session: Session, goals: dict[str, float], today: Optional[date] = None) -> dict:
    """Sets the monthly goals to the set, clearing the others. Categories this
    profile doesn't have are left out. Commits. SetError while there is no
    budget yet (a percent needs one)."""
    goals = clean(goals)
    base = goal_math.income_base(session, period_key_for(today or date.today()))
    if not base or not base["median"]:
        raise SetError("There's no monthly budget yet, so a goal can't be a percent of it. Set goals as amounts for now.")
    categories = CategoryRepository(session)
    budgets = BudgetRepository(session)
    planned = sum(p for name, p in goals.items() if (c := categories.get_by_name(name)) is not None and c.is_active)
    if planned > 100.005:
        raise SetError(f"This set plans {planned:.1f}% of the monthly budget, more than comes in. "
                       f"Take {planned - 100:.1f}% off its goals first.")
    set_count, cleared = 0, 0
    for name in goals_now(session, today):
        if name not in goals:
            category = categories.get_by_name(name)
            if category and budgets.clear_goal(category, None):
                cleared += 1
    missing = []
    for name, percent in goals.items():
        category = categories.get_by_name(name)
        if category is None or not category.is_active:  # as the preview: hidden ones are left out
            missing.append(name)
            continue
        budgets.set_goal(category, round(base["median"] * percent / 100, 2), None, percent)
        set_count += 1
    session.commit()
    return {"set": set_count, "cleared": cleared, "missing": sorted(missing, key=str.casefold)}
