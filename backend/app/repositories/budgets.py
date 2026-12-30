from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Budget, Category
from typing import Optional


class BudgetRepository:
    def __init__(self, session: Session):
        self.session = session

    def list(self) -> list[Budget]:
        return list(self.session.scalars(select(Budget)))

    def rows_for_period(self, period_key: str) -> dict[str, Budget]:
        """{category_name: Budget} in force for a period: its own goal, else the
        recurring monthly default (period_key IS NULL). What they come to in
        money: calculations.budget_goals."""
        defaults = {b.category.name: b for b in self.session.scalars(select(Budget).where(Budget.period_key.is_(None)))}
        specific = {b.category.name: b for b in self.session.scalars(select(Budget).where(Budget.period_key == period_key))}
        return {**defaults, **specific}

    def for_period(self, period_key: str) -> dict[str, float]:
        """The amounts as saved, without following income (see rows_for_period)."""
        return {name: b.goal_amount for name, b in self.rows_for_period(period_key).items()}

    def set_goal(self, category: Category, goal_amount: float, period_key: Optional[str] = None,
                 goal_percent: Optional[float] = None, fixed: bool = False) -> Budget:
        """`fixed`: the amount stays whatever the income (goal_percent is then None)."""
        existing = self.session.scalar(
            select(Budget).where(Budget.category_id == category.id, Budget.period_key == period_key)
        )
        if existing:
            existing.goal_amount, existing.goal_percent, existing.fixed = goal_amount, None if fixed else goal_percent, fixed
            self.session.flush()
            return existing
        budget = Budget(category_id=category.id, period_key=period_key, goal_amount=goal_amount,
                        goal_percent=None if fixed else goal_percent, fixed=fixed)
        self.session.add(budget)
        self.session.flush()
        return budget

    def clear_goal(self, category: Category, period_key: Optional[str] = None) -> bool:
        existing = self.session.scalar(
            select(Budget).where(Budget.category_id == category.id, Budget.period_key == period_key)
        )
        if not existing:
            return False
        self.session.delete(existing)
        self.session.flush()
        return True
