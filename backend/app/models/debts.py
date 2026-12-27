"""Money owed: a loan or a card, and what was owed on a day (app/money/networth.py).
Kept in the profile's database on the desktop only, like balance checks."""
from datetime import date as date_type, datetime
from typing import Optional

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.money.paise import MoneyPaise


class Debt(Base):
    """A loan or a card. Expense rows in `category` (an EMI, the card's bill)
    pay it down between the days its amount is typed in."""
    __tablename__ = "debts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    category: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DebtCheck(Base):
    """What was owed at the end of `date`, typed in from the lender's statement."""
    __tablename__ = "debt_checks"
    __table_args__ = (UniqueConstraint("debt_id", "date", name="uq_debt_check_debt_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    debt_id: Mapped[int] = mapped_column(ForeignKey("debts.id"), nullable=False, index=True)
    date: Mapped[date_type] = mapped_column(Date, nullable=False)
    owed: Mapped[float] = mapped_column(MoneyPaise, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
