import enum
from datetime import date as date_type, datetime

from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.money.paise import MoneyPaise


class TransactionType(str, enum.Enum):
    income = "Income"
    expense = "Expense"


class TransactionSource(str, enum.Enum):
    app = "app"
    google_sheets = "google_sheets"
    legacy_import = "legacy_import"


class SyncStatus(str, enum.Enum):
    pending = "pending"
    synced = "synced"
    conflict = "conflict"
    error = "error"


class LogLevel(str, enum.Enum):
    info = "info"
    warn = "warn"
    error = "error"


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    color_hex: Mapped[str] = mapped_column(String(7), default="#898781")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    # False for categories that are savings/investment/transfers rather than true
    # consumption (SIP, Savings) - excluded from the Expenses/Net Savings KPI so
    # "Net Savings" reflects money not consumed, not just cash sitting idle.
    counts_as_expense: Mapped[bool] = mapped_column(Boolean, default=True)
    # True for a category that's a fixed/unavoidable obligation (Rent, Utilities,
    # Transport) vs one that's flexible spending (Shopping, Food-Order, Travel) -
    # purely a labeling choice for the essential/discretionary split, independent
    # of counts_as_expense (SIP/Savings aren't "expenses" at all either way).
    # Defaults to True so a brand-new category doesn't silently get lumped into
    # "discretionary" - the user decides otherwise via Settings.
    is_essential: Mapped[bool] = mapped_column(Boolean, default=True)
    # Which money bucket this category's spending lands in (see CategoryGroup).
    # counts_as_expense above is kept as a copy of the group's own flag -
    # CategoryGroupRepository keeps the two in step - so the many calculations
    # that only ask "is this real spending?" don't need to know about groups.
    group_id: Mapped[Optional[int]] = mapped_column(ForeignKey("category_groups.id"), nullable=True)
    # The category income lands in (imports, the Income row on Settings). A
    # flag, not the name "Income", so the category can be renamed freely.
    is_income: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    transactions: Mapped[list["Transaction"]] = relationship(back_populates="category")
    group: Mapped[Optional["CategoryGroup"]] = relationship()


class CategoryGroup(Base):
    """A money bucket categories belong to - the three built-ins (expense,
    savings, investment) plus any the user adds in Settings (insurance, loan
    EMI, gold, ...). Every group except expense gets its own dashboard tile,
    and its key is usable as a variable in custom KPI formulas, so a new
    bucket needs no code change."""
    __tablename__ = "category_groups"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Stable identifier: the formula variable name and the Sheets/export key.
    # Never changes after creation, even if the display name does.
    key: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    color_hex: Mapped[str] = mapped_column(String(7), default="#898781")
    # True = money in this group is real spending (counted in Expenses);
    # False = still yours, set aside (counted in Net Savings, not Expenses).
    counts_as_expense: Mapped[bool] = mapped_column(Boolean, default=False)
    built_in: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class KpiDefinition(Base):
    """A dashboard tile the user defined as a formula over the period's totals
    and group totals (see app/dashboard/kpi_formula.py for what a formula may contain)."""
    __tablename__ = "kpi_definitions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    formula: Mapped[str] = mapped_column(String(300), nullable=False)
    # "money" shows the value as currency; "pct_of_income" divides it by income
    # and shows a percentage; "percent" shows a formula that is a share already,
    # like savings / expenses.
    format: Mapped[str] = mapped_column(String(20), default="money")
    description: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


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


class MonthlyPeriod(Base):
    __tablename__ = "monthly_periods"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    period_key: Mapped[str] = mapped_column(String(7), unique=True, nullable=False)  # "2026-04"
    label: Mapped[str] = mapped_column(String(32), nullable=False)  # "April 2026"
    sheet_gid: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    discovered_from_sheet: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Budget(Base):
    __tablename__ = "budgets"
    __table_args__ = (UniqueConstraint("category_id", "period_key", name="uq_budget_category_period"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    period_key: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)  # None = recurring monthly default
    goal_amount: Mapped[float] = mapped_column(MoneyPaise, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    category: Mapped["Category"] = relationship()


class SavingsGoal(Base):
    """A goal on Net Savings (Income - true Expenses) itself, not tied to any one
    category - distinct from Budget, which caps spend per category."""
    __tablename__ = "savings_goals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    period_key: Mapped[Optional[str]] = mapped_column(String(7), nullable=True)  # None = recurring monthly default
    goal_amount: Mapped[float] = mapped_column(MoneyPaise, nullable=False)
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


class AppSetting(Base):
    """Generic runtime-editable key/value store - e.g. a sync interval override
    from the UI - that takes effect immediately and survives restarts, unlike
    .env (which needs a restart to pick up). Not for secrets - those stay in .env."""
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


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


class SyncMeta(Base):
    __tablename__ = "sync_meta"
    __table_args__ = (UniqueConstraint("spreadsheet_id", "sheet_name", name="uq_sync_meta_sheet"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    spreadsheet_id: Mapped[str] = mapped_column(String(64), nullable=False)
    sheet_name: Mapped[str] = mapped_column(String(64), nullable=False)
    sheet_gid: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    last_row_count: Mapped[int] = mapped_column(Integer, default=0)


class SavedView(Base):
    """A named combination of Transactions-page filters (e.g. "Personal
    Expenses") - previously kept only in the browser's localStorage, so it
    never survived a different browser/device and nothing server-side (Ask
    included) could reference it by name."""
    __tablename__ = "saved_views"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    filters: Mapped[str] = mapped_column(Text, nullable=False)  # JSON-encoded ViewFilters
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # The Sheets tab (named after this view) that mirrors it - see
    # app/sync/reports.py's regenerate_saved_view_tab. None until the first
    # successful sync, same pattern as MonthlyPeriod.sheet_gid above.
    sheet_gid: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class ChatThread(Base):
    """One tab in the Ask page - a running conversation of question/answer
    exchanges, kept so history survives a page reload and old threads can be
    deleted individually rather than losing everything at once."""
    __tablename__ = "chat_threads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(120), default="New chat")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="thread", cascade="all, delete-orphan", order_by="ChatMessage.id",
    )


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    thread_id: Mapped[int] = mapped_column(ForeignKey("chat_threads.id"), nullable=False, index=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    duration_sec: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # The structured query actually extracted for this question (JSON) - kept
    # so a later thumbs-down has something concrete to correct, instead of
    # only the free-text question and answer.
    query_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    feedback: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)  # "up" / "down" / null
    feedback_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    thread: Mapped["ChatThread"] = relationship(back_populates="messages")


class AskCorrection(Base):
    """A confirmed correction learned from a thumbs-down on an Ask answer -
    not model fine-tuning (not practical for a small local quantized model),
    but a growing memory of past mistakes: recent corrections are fed back
    into the extraction prompt for future questions as "don't repeat this"
    examples, which is the realistic form "learning from feedback" can take
    here."""
    __tablename__ = "ask_corrections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    wrong_query_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AiRule(Base):
    """What a word means in this profile (app/llm/rules.py), with the evidence
    its weight is worked out from."""
    __tablename__ = "ai_rules"
    __table_args__ = (UniqueConstraint("phrase", "category_id", name="uq_ai_rule"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    phrase: Mapped[str] = mapped_column(String(80), nullable=False, index=True)  # rules.key() of the words
    text: Mapped[str] = mapped_column(String(80), nullable=False)  # as first written
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id"), nullable=False)
    model_right: Mapped[int] = mapped_column(Integer, default=0)
    model_wrong: Mapped[int] = mapped_column(Integer, default=0)
    data_right: Mapped[int] = mapped_column(Integer, default=0)  # transactions with these words in this category
    data_wrong: Mapped[int] = mapped_column(Integer, default=0)  # and in others
    said: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)  # the user's answer, which is final
    uses: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AiRound(Base):
    """One training round: how many of its words were understood without the
    model before it, and after."""
    __tablename__ = "ai_rounds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    words: Mapped[int] = mapped_column(Integer, nullable=False)
    before: Mapped[int] = mapped_column(Integer, nullable=False)
    after: Mapped[int] = mapped_column(Integer, nullable=False)
    seconds: Mapped[float] = mapped_column(Float, nullable=False)
    detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON, the words
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SyncLog(Base):
    __tablename__ = "sync_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    level: Mapped[LogLevel] = mapped_column(Enum(LogLevel), default=LogLevel.info)
    message: Mapped[str] = mapped_column(String(500), nullable=False)
    details: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON blob
