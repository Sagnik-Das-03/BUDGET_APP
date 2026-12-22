"""Money moved between two profiles of the same account (app/money/transfers.py).
Both kept in each profile's own database, on the desktop only: the Sheet just
shows the Transfer category."""
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TransferLink(Base):
    """This profile's side of a transfer, pointing at the other side."""
    __tablename__ = "transfer_links"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    other_profile: Mapped[str] = mapped_column(String(64), nullable=False)
    other_transaction_id: Mapped[str] = mapped_column(String(32), nullable=False)
    # What "Not a transfer" puts back. Empty for a side the pairing created,
    # which goes to the Trash instead.
    previous_category: Mapped[str] = mapped_column(String(64), default="")
    created_by_pairing: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class TransferDismissal(Base):
    """A suggested pair answered "Not a transfer", so it isn't suggested again."""
    __tablename__ = "transfer_dismissals"
    __table_args__ = (UniqueConstraint("transaction_id", "other_profile", "other_transaction_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    other_profile: Mapped[str] = mapped_column(String(64), nullable=False)
    other_transaction_id: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
