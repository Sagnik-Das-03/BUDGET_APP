"""Budgets and the savings goal."""
from typing import Optional

from pydantic import BaseModel

from app.core.pydantic_compat import field_validator
from app.schemas.transactions import finite


class BudgetIn(BaseModel):
    """A goal as a percent of the monthly budget, or as an amount (needed
    while there isn't enough history for a budget). One of the two."""
    category: str
    period_key: Optional[str] = None  # None = recurring monthly default
    goal_amount: Optional[float] = None
    goal_percent: Optional[float] = None
    # With goal_amount: keep that amount whatever the income, not a percent.
    fixed: bool = False

    @field_validator("goal_amount", "goal_percent")
    @classmethod
    def _a_number(cls, v: Optional[float]) -> Optional[float]:
        return None if v is None else finite(v)


class SavingsGoalIn(BaseModel):
    period_key: Optional[str] = None  # None = recurring monthly default
    goal_amount: float

    @field_validator("goal_amount")
    @classmethod
    def _a_number(cls, v: float) -> float:
        return finite(v)
