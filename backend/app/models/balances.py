"""What the bank said an account held on a day (app/money/balances.py). Kept in
the profile's database on the desktop only."""
from datetime import date as date_type, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.money.paise import MoneyPaise


class BalanceCheck(Base):
    """The balance at the end of `date`, typed in from the bank's app or statement."""
    __tablename__ = "balance_checks"
    __table_args__ = (UniqueConstraint("account_id", "date", name="uq_balance_check_account_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), nullable=False, index=True)
    date: Mapped[date_type] = mapped_column(Date, nullable=False)
    balance: Mapped[float] = mapped_column(MoneyPaise, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
