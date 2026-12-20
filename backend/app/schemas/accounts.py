"""Bank accounts."""
from pydantic import BaseModel, Field

from app.core.pydantic_compat import FromAttributes


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=64)
    account_type: str = "General"


class AccountOut(FromAttributes):
    id: int
    name: str
    account_type: str
    is_active: bool
    is_default: bool = False
