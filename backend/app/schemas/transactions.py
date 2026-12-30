"""Transactions, one or many, and income found by itself."""
import math
from datetime import date as date_type, datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.core.pydantic_compat import FromAttributes, field_validator, list_field


def positive_amount(v: float) -> float:
    """Above zero, and a real number: JSON's NaN and Infinity get past `v <= 0`,
    and one stored breaks every total and the Sheet's sync."""
    if not 0 < v < math.inf:
        raise ValueError("amount must be a positive number (sign is derived from transaction_type)")
    return v


def finite(v: float) -> float:
    if not math.isfinite(v):
        raise ValueError("must be a number")
    return v


class TransactionIn(BaseModel):
    date: date_type
    description: str = Field(min_length=1, max_length=255)
    amount: float
    transaction_type: str  # "Income" | "Expense"
    category: str
    account: Optional[str] = None  # None or blank -> the default account
    notes: Optional[str] = None

    @field_validator("transaction_type")
    @classmethod
    def _valid_type(cls, v: str) -> str:
        if v not in ("Income", "Expense"):
            raise ValueError('transaction_type must be "Income" or "Expense"')
        return v

    @field_validator("amount")
    @classmethod
    def _positive_amount(cls, v: float) -> float:
        return positive_amount(v)


class TransactionOut(FromAttributes):
    transaction_id: str
    date: date_type
    description: str
    # The bank's narration shortened ("UPI to Ravi Kumar"); "" when it can't be.
    short_description: str = ""
    amount: float
    transaction_type: str
    category: str
    account: str
    period_key: str
    notes: Optional[str]
    source: str
    sync_status: str
    created_at: datetime
    updated_at: datetime
    # The other profile, when this is one side of a transfer.
    transfer_profile: Optional[str] = None
    # When this is part of a split: the original row's id, which part, how
    # many parts there are now and what they add up to.
    split_of: Optional[str] = None
    split_part: Optional[int] = None
    split_parts: Optional[int] = None
    split_total: Optional[float] = None


class SplitPartIn(BaseModel):
    category: str = Field(min_length=1, max_length=64)
    amount: float

    @field_validator("amount")
    @classmethod
    def _positive_amount(cls, v: float) -> float:
        return positive_amount(v)


class SplitIn(BaseModel):
    parts: list[SplitPartIn] = list_field(min_len=2, max_len=10)


class TransactionTrashOut(TransactionOut):
    deleted_at: datetime
    can_permanently_delete: bool


class BulkCreateIn(BaseModel):
    transactions: list[TransactionIn] = list_field(min_len=1, max_len=200)


class BulkDeleteIn(BaseModel):
    transaction_ids: list[str] = list_field(min_len=1)


class BulkRenameIn(BaseModel):
    transaction_ids: list[str] = list_field(min_len=1, max_len=5000)
    description: str = Field(min_length=1, max_length=255)
    # Later rows with any of their old names get this name too (app/money/renames.py).
    remember: bool = False


class RecurringIncomeSuggestion(BaseModel):
    amount: float
    description: str
    category: str
    account: str
    last_date: date_type
    occurrences: int


class DismissRecurringIncomeIn(BaseModel):
    amount: float
