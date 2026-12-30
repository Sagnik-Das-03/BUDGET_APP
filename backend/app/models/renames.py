"""Names given to transactions in bulk, kept so later ones get them too."""
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class RenameRule(Base):
    """A description as the bank or the phone writes it -> the name it was
    given (app/money/renames.py). `match` is the description without what
    changes each time (reference numbers, dates, months), so
    "UPI-SWIGGY-12345" and "UPI-SWIGGY-67890" are one."""
    __tablename__ = "rename_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    match: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    # One of the descriptions it was made from, to show which rule it is.
    example: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
