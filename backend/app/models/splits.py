"""One transaction split into parts with their own categories (app/money/splits.py).
Kept in the profile's database on the desktop only: the Sheet and the phone
just see the parts as ordinary rows."""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.money.paise import MoneyPaise


class SplitLink(Base):
    """One part of a split. The first part is the original row itself."""
    __tablename__ = "split_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    # The original row's transaction id: the same for every part of one split.
    split_of: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # What Unsplit puts back, and what the bank's statement still says.
    original_amount: Mapped[float] = mapped_column(MoneyPaise, nullable=False)
    original_category: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
