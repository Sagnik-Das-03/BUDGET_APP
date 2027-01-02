"""Everything the local AI is asked and answers."""
from datetime import date as date_type, datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.core.pydantic_compat import FromAttributes


class AutocompleteIn(BaseModel):
    text: str = Field(min_length=1, max_length=200)
    date: Optional[date_type] = None


class AutocompleteOut(BaseModel):
    suggestion: str


class CategorizeIn(BaseModel):
    description: str = Field(min_length=1, max_length=255)


class CategorizeOut(BaseModel):
    category: str
    # Only set when a recurring-transaction rule found a FIXED amount too
    # (e.g. rent, a subscription) - see TransactionRepository.suggest_from_rules.
    amount: Optional[float] = None


class InsightOut(BaseModel):
    insight: str
    range: str


class QuickAddIn(BaseModel):
    text: str = Field(min_length=1, max_length=200)


class QuickAddOut(BaseModel):
    date: date_type
    description: str
    amount: float
    transaction_type: str
    category: str
    account: str


class SearchParseIn(BaseModel):
    text: str = Field(min_length=1, max_length=200)


class SearchParseOut(BaseModel):
    """The Transactions page's own filters (app/llm/search.py), so applying
    it is just setting each of them."""
    date_from: Optional[date_type] = None
    date_to: Optional[date_type] = None
    amount_min: Optional[float] = None
    amount_max: Optional[float] = None
    used_model: bool = False  # false: no waiting for it was needed
    read_as: dict[str, str] = {}  # spelling slips: "zomto" -> "zomato"
    category: list[str]
    category_exclude: bool
    account: list[str]
    account_exclude: bool
    type: str
    search: str


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=300)
    thread_id: Optional[int] = None  # None = start a new chat thread


class AskRowOut(BaseModel):
    date: date_type
    description: str
    amount: float
    transaction_type: str
    category: str


class AskOut(BaseModel):
    answer: str
    amount: Optional[float] = None
    count: Optional[int] = None
    category: Optional[str] = None
    transaction_type: Optional[str] = None
    range: str
    thread_id: Optional[int] = None
    duration_sec: Optional[float] = None
    # The actual matching rows behind the answer, IN FULL - lets you see
    # exactly what was found and catch a bad extraction yourself, e.g. the
    # wrong category or date range, instead of only trusting the phrased text.
    rows: list[AskRowOut] = []
    message_id: Optional[int] = None
    # A deterministic heuristic ("high"/"medium"/"low"), never a model-
    # reported self-assessment - see the "confidence_reasons" comment in
    # ask() for why. confidence_reasons lists the concrete, human-readable
    # facts that justify anything less than "high".
    confidence: str = "high"
    confidence_reasons: list[str] = []


class ChatThreadOut(FromAttributes):
    id: int
    title: str
    updated_at: datetime


class ChatMessageOut(FromAttributes):
    id: int
    question: str
    answer: str
    duration_sec: Optional[float] = None
    feedback: Optional[str] = None
    # The answer's card: figures, chart points and the search (app/llm/ask.py
    # steps, "found" without its rows). None for answers from before it was kept.
    found: Optional[dict] = None
    created_at: datetime


class ChatFeedbackIn(BaseModel):
    helpful: bool
    note: Optional[str] = Field(default=None, max_length=500)
