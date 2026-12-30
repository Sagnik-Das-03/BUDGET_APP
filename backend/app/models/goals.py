"""Budgets per category and the savings goal."""
from datetime import datetime
from typing import Optional, TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.money.paise import MoneyPaise

if TYPE_CHECKING:
    from app.models.categories import Category


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (UniqueConstraint("category_id", "period_key", name="uq_budget_category_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    period_key: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)  # None = recurring monthly default
    goal_amount: Mapped[float] = mapped_column(MoneyPaise, nullable=False)
    # The goal as a percent of the monthly budget (the median income of the 6
    # full months before, calculations.income_base), so it follows income.
    # goal_amount is then what it came to when it was set: used while there
    # isn't enough history for a budget, and by phone apps from before percents.
    goal_percent: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # A fixed amount (rent, a SIP): goal_amount whatever the income, never a
    # percent (envelopes.adopt_percents leaves it be).
    fixed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    category: Mapped["Category"] = relationship()


class SavingsGoal(Base):
    """A goal on Net Savings (Income - true Expenses) itself, not tied to any one
    category - distinct from Budget, which caps spend per category."""
    __tablename__ = "savings_goals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    period_key: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)  # None = recurring monthly default
    goal_amount: Mapped[float] = mapped_column(MoneyPaise, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
