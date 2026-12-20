"""Saved views."""
from datetime import datetime

from pydantic import BaseModel, Field


class SavedViewIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    filters: dict


class SavedViewOut(BaseModel):
    id: int
    name: str
    filters: dict
    created_at: datetime
