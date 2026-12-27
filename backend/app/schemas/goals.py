"""Budgets and the savings goal."""
from typing import Optional

from pydantic import BaseModel

from app.core.pydantic_compat import field_validator
from app.schemas.transactions import finite


class BudgetIn(BaseModel):
    category: str
    period_key: Optional[str] = None  # None = recurring monthly default
    goal_amount: float

    @field_validator("goal_amount")
    @classmethod
    def _a_number(cls, v: float) -> float:
        return finite(v)


class SavingsGoalIn(BaseModel):
    period_key: Optional[str] = None  # None = recurring monthly default
    goal_amount: float

    @field_validator("goal_amount")
    @classmethod
    def _a_number(cls, v: float) -> float:
        return finite(v)
