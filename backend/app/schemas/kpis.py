"""The user's own KPIs."""
from typing import Optional

from pydantic import BaseModel, Field

from app.core.pydantic_compat import FromAttributes


class KpiIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    formula: str = Field(min_length=1, max_length=300)
    format: str = "money"
    description: Optional[str] = Field(default=None, max_length=300)


class KpiOut(FromAttributes):
    id: int
    name: str
    formula: str
    format: str
    description: Optional[str] = None


class KpiValueOut(BaseModel):
    id: int
    name: str
    formula: str
    format: str
    description: Optional[str] = None
    value: Optional[float] = None
    error: Optional[str] = None


class KpiResult(BaseModel):
    value: Optional[float] = None
    error: Optional[str] = None


class KpiPreviewOut(BaseModel):
    is_share: bool
    this_month: KpiResult
    last_month: KpiResult
