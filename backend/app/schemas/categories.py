"""Categories and their groups."""
from typing import Optional

from pydantic import BaseModel, Field

from app.core.pydantic_compat import FromAttributes


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    color_hex: str = "#898781"


class CategoryOut(FromAttributes):
    id: int
    name: str
    color_hex: str
    is_active: bool
    counts_as_expense: bool
    is_essential: bool
    is_income: bool = False
    is_transfer: bool = False
    group_id: Optional[int] = None
    # Money in under it is a refund, taken off its spending (calculations.refund_categories).
    refunds: bool = False


class CategoryGroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    color_hex: str = "#898781"
    counts_as_expense: bool = False


class CategoryGroupUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=64)
    color_hex: Optional[str] = None
    counts_as_expense: Optional[bool] = None


class CategoryGroupOut(FromAttributes):
    id: int
    key: str
    name: str
    color_hex: str
    counts_as_expense: bool
    built_in: bool
    category_count: int = 0
