"""Categories, the groups they add up to, and the user's own KPIs."""
from datetime import datetime
from typing import Optional, TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:
    from app.models.transactions import Transaction


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    color_hex: Mapped[str] = mapped_column(String(7), default="#898781")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # False for categories that are savings/investment/transfers rather than true
    # consumption (SIP, Savings) - excluded from the Expenses/Net Savings KPI so
    # "Net Savings" reflects money not consumed, not just cash sitting idle.
    counts_as_expense: Mapped[bool] = mapped_column(Boolean, default=True)
    # True for a category that's a fixed/unavoidable obligation (Rent, Utilities,
    # Transport) vs one that's flexible spending (Shopping, Food-Order, Travel) -
    # purely a labeling choice for the essential/discretionary split, independent
    # of counts_as_expense (SIP/Savings aren't "expenses" at all either way).
    # Defaults to True so a brand-new category doesn't silently get lumped into
    # "discretionary" - the user decides otherwise via Settings.
    is_essential: Mapped[bool] = mapped_column(Boolean, default=True)
    # Which money bucket this category's spending lands in (see CategoryGroup).
    # counts_as_expense above is kept as a copy of the group's own flag -
    # CategoryGroupRepository keeps the two in step - so the many calculations
    # that only ask "is this real spending?" don't need to know about groups.
    group_id: Mapped[Optional[int]] = mapped_column(ForeignKey("category_groups.id"), nullable=True)
    # The category income lands in (imports, the Income row on Settings). A
    # flag, not the name "Income", so the category can be renamed freely.
    is_income: Mapped[bool] = mapped_column(Boolean, default=False)
    # The built-in Transfer category: money moved between two profiles of the
    # same account, so neither income, spending nor saving. Every total leaves
    # it out (app/dashboard/calculations.py's _where). It has no group.
    is_transfer: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    transactions: Mapped[list["Transaction"]] = relationship(back_populates="category")
    group: Mapped[Optional["CategoryGroup"]] = relationship()


class CategoryGroup(Base):
    """A money bucket categories belong to - the three built-ins (expense,
    savings, investment) plus any the user adds in Settings (insurance, loan
    EMI, gold, ...). Every group except expense gets its own dashboard tile,
    and its key is usable as a variable in custom KPI formulas, so a new
    bucket needs no code change."""
    __tablename__ = "category_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Stable identifier: the formula variable name and the Sheets/export key.
    # Never changes after creation, even if the display name does.
    key: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    color_hex: Mapped[str] = mapped_column(String(7), default="#898781")
    # True = money in this group is real spending (counted in Expenses);
    # False = still yours, set aside (counted in Net Savings, not Expenses).
    counts_as_expense: Mapped[bool] = mapped_column(Boolean, default=False)
    built_in: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class KpiDefinition(Base):
    """A dashboard tile the user defined as a formula over the period's totals
    and group totals (see app/dashboard/kpi_formula.py for what a formula may contain)."""
    __tablename__ = "kpi_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    formula: Mapped[str] = mapped_column(String(300), nullable=False)
    # "money" shows the value as currency; "pct_of_income" divides it by income
    # and shows a percentage; "percent" shows a formula that is a share already,
    # like savings / expenses.
    format: Mapped[str] = mapped_column(String(20), default="money")
    description: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
