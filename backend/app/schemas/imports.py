"""Bank files: what was read, and what to add."""
from datetime import date as date_type
from typing import Optional

from pydantic import BaseModel, Field

from app.core.pydantic_compat import field_validator


class ImportRowOut(BaseModel):
    row_key: str
    date: date_type
    description: str
    short_description: str = ""
    amount: float
    transaction_type: str
    category_guess: str
    is_duplicate: bool
    duplicate_of: Optional[str] = None
    leave_out: str = ""


class ImportPreviewOut(BaseModel):
    rows: list[ImportRowOut]
    skipped_rows: int
    detected_columns: dict[str, int]
    kind: str = ""
    # The account the last statement of this kind went into.
    account: Optional[str] = None


class ImportRowIn(BaseModel):
    date: date_type
    description: str = Field(min_length=1, max_length=255)
    amount: float
    transaction_type: str
    category: str
    account: Optional[str] = None  # None or blank -> the default account

    @field_validator("transaction_type")
    @classmethod
    def _valid_type(cls, v: str) -> str:
        if v not in ("Income", "Expense"):
            raise ValueError('transaction_type must be "Income" or "Expense"')
        return v

    @field_validator("amount")
    @classmethod
    def _positive_amount(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("amount must be positive (sign is derived from transaction_type)")
        return v


class ImportCommitIn(BaseModel):
    rows: list[ImportRowIn]
    kind: str = ""  # from the preview, to remember the rows' account for next time


class ImportCommitOut(BaseModel):
    created_count: int
    transaction_ids: list[str]
