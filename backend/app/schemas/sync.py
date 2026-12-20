"""Conflicts and faulty rows found by a sync."""
from typing import Optional

from pydantic import BaseModel


class ConflictResolution(BaseModel):
    keep: str  # "app" | "sheets" | "both"


class SheetRowValidationError(BaseModel):
    row_number: int
    transaction_id: Optional[str]
    reason: str
