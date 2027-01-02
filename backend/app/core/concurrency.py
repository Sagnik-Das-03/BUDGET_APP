"""Several things use a profile's database at once: a page loading, the Sheets
sync, an AI answer taking its seconds. Two rules keep them from blocking each
other, on every SQLite connection this app opens:

- WAL: reading never waits for a write and a write never waits for readers;
  only two writes at the same moment take turns (a write waits up to
  WAIT_FOR_WRITE_MS for the other, not the 5 s default).
- Nothing held while an AI model works: a write not yet committed locks the
  file for every other writer until it is, and a model takes seconds (and an
  answer left unfinished, for good). A model call made while this request
  holds one is an error: raised in the tests (STRICT), logged in the app."""
import logging
import sqlite3
import weakref
from contextvars import ContextVar
from typing import Optional

from sqlalchemy import event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import Pool

logger = logging.getLogger("budget_tracker.db")

WAIT_FOR_WRITE_MS = 15_000
STRICT = False  # the tests set it: a held write before a model call fails the test

# This request's (context's) checked-out connections. A streamed answer runs
# each step in the request's own copied context, so its steps share this.
_mine: ContextVar[Optional[list]] = ContextVar("connections_in_use", default=None)


class HeldDuringModel(RuntimeError):
    pass


@event.listens_for(Engine, "connect")
def _every_connection(dbapi_connection, _record) -> None:
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return
    dbapi_connection.execute("PRAGMA journal_mode=WAL")  # kept in the file; ":memory:" says "memory"
    dbapi_connection.execute(f"PRAGMA busy_timeout={WAIT_FOR_WRITE_MS}")


@event.listens_for(Pool, "checkout")
def _checked_out(_dbapi_connection, _record, proxy) -> None:
    mine = _mine.get()
    if mine is None:
        mine = []
        _mine.set(mine)
    mine[:] = [p for p in mine if p() is not None and p().dbapi_connection is not None]  # returned ones
    mine.append(weakref.ref(proxy))


def holding_a_write() -> bool:
    """A connection this request has checked out holds a write not committed yet."""
    for ref in _mine.get() or ():
        proxy = ref()
        connection = proxy.dbapi_connection if proxy is not None else None
        if connection is not None and getattr(connection, "in_transaction", False):
            return True
    return False


def before_model(task: str) -> None:
    if not holding_a_write():
        return
    message = (f"An AI model ({task}) was asked while this request holds an unsaved database write: "
               "every other write waits until it's saved. Commit before asking the model.")
    if STRICT:
        raise HeldDuringModel(message)
    logger.error(message, stack_info=True)
