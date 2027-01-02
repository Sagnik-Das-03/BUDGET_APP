"""The AI never changes your money data. Once a model has answered in a
request (or a background job, like training), that request may write only
the AI's own tables: its chats, the words it learned, its training rounds,
and the guesses an import keeps for you to check. A transaction, a category,
a budget or anything else is refused, whatever code path tries it.

What the AI suggests reaches your data only through your own next request:
you approve a guess, save a quick add, or import the rows. Those requests
never ask the model, so they write as usual.

Checked at the one place every write passes, the SQL sent to SQLite, so raw
SQL and bulk updates are caught as well as the ORM."""
import re
from contextvars import ContextVar

from sqlalchemy import event
from sqlalchemy.engine import Engine

# Its own data, and nothing that holds money or shapes what you see.
AI_TABLES = frozenset({
    "chat_threads", "chat_messages", "ask_corrections",  # Ask
    "ai_rules", "ai_rounds",  # the words it learned, and its training
    "import_drafts",  # an import's guesses, waiting for you to check them
})

_WRITE = re.compile(
    r"^\s*(?:INSERT(?:\s+OR\s+\w+)?\s+INTO|REPLACE\s+INTO|UPDATE(?:\s+OR\s+\w+)?|DELETE\s+FROM)\s+[\"`\[]?(\w+)",
    re.IGNORECASE)

_model_answered: ContextVar[bool] = ContextVar("model_answered", default=False)


class AiWriteRefused(PermissionError):
    pass


def model_answering() -> None:
    """Called where every model call starts: from here on, this context
    writes only AI_TABLES."""
    _model_answered.set(True)


def written_table(statement: str):
    match = _WRITE.match(statement)
    return match.group(1).lower() if match else None


@event.listens_for(Engine, "before_cursor_execute")
def _only_its_own(_conn, _cursor, statement, _parameters, _context, _executemany) -> None:
    if not _model_answered.get():
        return
    table = written_table(statement)
    if table is not None and table not in AI_TABLES:
        raise AiWriteRefused(f"The AI may not change {table}: after a model answers, only its own tables are written")
