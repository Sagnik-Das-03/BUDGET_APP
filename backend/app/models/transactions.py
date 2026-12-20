"""Transactions and the bank accounts they are in."""
from datetime import date as date_type, datetime
from typing import Optional, TYPE_CHECKING

from sqlalchemy import Boolean, Date, DateTime, Enum, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base
from app.money.paise import MoneyPaise
from app.models.choices import TransactionType, TransactionSource, SyncStatus

if TYPE_CHECKING:
    from app.models.categories import Category


class Account(Base):
    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    account_type: Mapped[str] = mapped_column(String(32), default="General")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # Where a transaction goes when it names no account (a blank Sheet cell,
    # Quick add, an import). A flag rather than the name "Primary", so the
    # account can be renamed without new rows recreating a "Primary".
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    transactions: Mapped[list["Transaction"]] = relationship(back_populates="account")


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    transaction_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)

    date: Mapped[date_type] = mapped_column(Date, nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    amount: Mapped[float] = mapped_column(MoneyPaise, nullable=False)
    transaction_type: Mapped[TransactionType] = mapped_column(Enum(TransactionType), nullable=False)

    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"), nullable=False)

    period_key: Mapped[str] = mapped_column(String(7), nullable=False, index=True)  # "2026-04", derived from date
    raw_category: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)  # original text, audit trail
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    source: Mapped[TransactionSource] = mapped_column(Enum(TransactionSource), default=TransactionSource.app)
    # The phone queue entry this was added from, so approving it twice adds it once.
    phone_queue_id: Mapped[Optional[str]] = mapped_column(String(32), nullable=True, index=True)
    row_hint: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)  # last known sheet row, perf hint only
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    last_synced_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    conflict_sheet_snapshot: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON, set only on conflict
    sync_status: Mapped[SyncStatus] = mapped_column(Enum(SyncStatus), default=SyncStatus.pending, index=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    category: Mapped["Category"] = relationship(back_populates="transactions")
    account: Mapped["Account"] = relationship(back_populates="transactions")


class MonthlyPeriod(Base):
    __tablename__ = "monthly_periods"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    period_key: Mapped[str] = mapped_column(String(7), unique=True, nullable=False)  # "2026-04"
    label: Mapped[str] = mapped_column(String(32), nullable=False)  # "April 2026"
    sheet_gid: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    discovered_from_sheet: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class DismissedRecurringIncome(Base):
    """A recurring-income suggestion the user explicitly dismissed for one
    specific month - see TransactionRepository.missing_recurring_income's
    docstring for how the suggestion itself is computed. Keyed by (amount,
    period_key), not dismissed globally - skipping "already got this one"
    for THIS month doesn't suppress it forever; it suggests again next
    month if the same amount keeps recurring."""
    __tablename__ = "dismissed_recurring_incomes"
    __table_args__ = (UniqueConstraint("amount", "period_key", name="uq_dismissed_recurring_income"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    amount: Mapped[float] = mapped_column(MoneyPaise, nullable=False)
    period_key: Mapped[str] = mapped_column(String(7), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
