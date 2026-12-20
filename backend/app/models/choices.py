"""The fixed values some columns can have."""
import enum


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
