"""Budgets and the savings goal."""
from typing import Optional

from pydantic import BaseModel


class BudgetIn(BaseModel):
    category: str
    period_key: Optional[str] = None  # None = recurring monthly default
    goal_amount: float


class SavingsGoalIn(BaseModel):
    period_key: Optional[str] = None  # None = recurring monthly default
    goal_amount: float
