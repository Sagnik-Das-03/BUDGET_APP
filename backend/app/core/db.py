import logging
import os
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Optional

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core import ai_writes, concurrency, paths  # noqa: F401 - concurrency: WAL on every connection
from app.core.config import settings
from app.security import registry_copy
from app.security.user_registry import ADMIN_USERNAME, registry

logger = logging.getLogger(__name__)

# Historical: the username the original single-user install's database was
# migrated under, the one time that ever happened for this install. Only
# still referenced by the one-time legacy spreadsheet-id migration gate in
# app/sync/scheduler.py - a brand new install no longer creates this user at
# all (see UserRegistry.ensure_admin_exists), so that migration simply never
# fires for anyone but the already-migrated profile it already applied to.
DEFAULT_USERNAME = "Sagnik"


class Base(DeclarativeBase):
    pass


def _db_path_for(db_file: str) -> Path:
    path = (paths.PROFILES / db_file).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def db_file_size(db_file: str) -> int:
    """Bytes on disk for a user's SQLite file - 0 if it hasn't been written
    to yet (e.g. a brand new, still-empty database)."""
    path = _db_path_for(db_file)
    return path.stat().st_size if path.exists() else 0


def delete_db_file(db_file: str) -> None:
    """Permanently removes a user's SQLite file and its WAL/SHM sidecar
    files, if any. Caller is responsible for making sure this isn't the
    currently active database first - deleting a file a live engine still
    holds open is asking for trouble on Windows (file locks) even where it
    wouldn't outright fail."""
    with _other_lock:
        other = _other_engines.pop(db_file, None)
    if other is not None:
        other.dispose()
    path = _db_path_for(db_file)
    for suffix in ("", "-wal", "-shm", "-journal"):
        candidate = path.with_name(path.name + suffix) if suffix else path
        if candidate.exists():
            candidate.unlink()



def _initial_db_path() -> Path:
    """Which SQLite file this process opens at startup: the active user from
    the registry, bootstrapping the registry with just the `admin` profile
    on a truly fresh install (no registry file yet) - see
    UserRegistry.ensure_admin_exists."""
    # Lost or broken: rebuilt from the entries each database keeps.
    restored = registry_copy.rebuild(registry.path, paths.PROFILES)
    if restored:
        logger.warning("Rebuilt the profile list from the databases: %d profiles", len(restored))
    registry.ensure_admin_exists()
    active = registry.get_active()
    db_file = registry.get_db_file(active) if active else None
    return _db_path_for(db_file or f"{ADMIN_USERNAME}.db")


engine = create_engine(f"sqlite:///{_initial_db_path()}", connect_args={"check_same_thread": False})
if not settings.read_only_mode:  # the phone's list comes from the desktop, never from these
    registry.after_save = lambda data: registry_copy.write(data, _db_path_for)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _add_missing_columns(target=None) -> None:
    """Lightweight, dependency-free migration for a single-user SQLite app: for
    each mapped table that already exists, ADD COLUMN for any column the model
    defines that the live table doesn't have yet. New tables are handled by
    create_all(); this only covers columns added to an existing table (e.g.
    Category.group_id) so the app never needs a full DB wipe just because a
    model gained a field. `target` is the engine to migrate - the active one
    by default."""
    target = target or engine
    inspector = inspect(target)
    existing_tables = set(inspector.get_table_names())
    with target.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing_tables:
                continue
            existing_cols = {c["name"] for c in inspector.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing_cols:
                    continue
                col_type = column.type.compile(dialect=target.dialect)
                default_clause = ""
                if column.default is not None and column.default.is_scalar:
                    default_clause = f" DEFAULT {column.default.arg!r}" if isinstance(column.default.arg, str) \
                        else f" DEFAULT {int(column.default.arg) if isinstance(column.default.arg, bool) else column.default.arg}"
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {col_type}{default_clause}'))
            # An index on a column added later (transactions.phone_queue_id) was
            # left out of files older than it, and lookups by it read every row.
            for index in table.indexes:
                index.create(conn, checkfirst=True)


def _run_steps(target, steps=None) -> None:
    """The numbered upgrades this file hasn't had yet (app/core/schema_steps.py)."""
    from app.core.schema_steps import STEPS
    steps = STEPS if steps is None else steps
    with target.connect() as conn:
        done = conn.exec_driver_sql("PRAGMA user_version").scalar() or 0
    if done > len(steps):
        logger.warning("%s was upgraded by a newer version of the app (%d steps, this one knows %d): left as it is",
                       target.url.database, done, len(steps))
        return
    if done == len(steps):
        return
    path = target.url.database
    if path and path != ":memory:" and os.path.exists(path):
        import sqlite3
        with sqlite3.connect(path) as source, sqlite3.connect(f"{path}.before-v{done + 1}") as copy:
            source.backup(copy)
    for number, step in enumerate(steps[done:], start=done + 1):
        with target.begin() as conn:
            # Python's sqlite3 starts no transaction before ALTER, CREATE or a
            # PRAGMA: without this, a step failing halfway would stay half done.
            conn.exec_driver_sql("BEGIN")
            step(conn)
            conn.exec_driver_sql(f"PRAGMA user_version = {number}")
        logger.info("%s: schema step %d done", path, number)


_migrated: set[tuple[str, int]] = set()
_migrate_lock = threading.Lock()


def _migrate(target) -> None:
    """Brings one SQLite file up to the current schema: missing tables, then
    missing columns. Every way of opening a profile's file comes through
    here - the open profile, another device's, a one-off session_for(), the
    phone's quick add - so none can skip it. Then the numbered steps
    (app/core/schema_steps.py) for what adding can't do. A file saved by an older version
    otherwise fails on the first query ("no such column: categories.
    is_transfer" in the phone's quick add). Once per file per process; a file
    replaced by another one (a new inode) is checked again."""
    from app import models  # noqa: F401 - ensures models are registered on Base

    path = target.url.database
    with _migrate_lock:
        if path and os.path.exists(path) and (path, os.stat(path).st_ino) in _migrated:
            return
        Base.metadata.create_all(bind=target)
        _add_missing_columns(target)
        _run_steps(target)
        if path and os.path.exists(path):
            _migrated.add((path, os.stat(path).st_ino))


def init_db() -> None:
    _migrate(engine)


def switch_active_db(db_file: str) -> None:
    """Rebinds THIS PROCESS's engine/session factory to a different user's
    SQLite file and ensures its schema exists. Every other module reaches the
    database only through get_session()/session_scope() rather than holding
    its own reference to `engine`/`SessionLocal` - both look the name up in
    this module's globals at call time, not at import time - so this
    reassignment takes effect immediately everywhere, including the
    background sync scheduler and LLM chat history, with no further wiring."""
    global engine, SessionLocal
    from app import models  # noqa: F401 - ensures models are registered on Base

    old_engine = engine
    path = _db_path_for(db_file)
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    init_db()
    # Dispose the PREVIOUS engine only after the new one is fully live - a
    # lingering pooled connection on the old file is a real Windows problem
    # (it blocks deleting that file later, e.g. an admin removing a user
    # right after someone was last active on it), not just a resource nicety.
    old_engine.dispose()

    # The sync scheduler caches per-user settings (interval, sort direction,
    # and critically the Google Sheet id) in memory - without this, switching
    # users would leave the scheduler running on the PREVIOUS user's cached
    # spreadsheet id, meaning the new user's local data could get pushed to
    # (or overwritten by) someone else's real Google Sheet. Lazy import to
    # avoid a circular import at module load time (scheduler imports this
    # module's session_scope/get_session).
    from app.sync import scheduler
    scheduler.reload_for_active_user()


def create_empty_db(db_file: str) -> None:
    """Brings a SQLite file up to the current schema - creating it if new -
    using a throwaway engine so it does NOT disturb this process's currently
    active engine/session. Adds missing columns as well as missing tables:
    the Android host opens its per-viewer files only through this (never
    init_db), and a file saved by an older version of the app otherwise
    crashed on the first query touching a newer column (a real incident:
    "no such column: categories.group_id" after category groups shipped)."""
    path = _db_path_for(db_file)
    tmp_engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    try:
        _migrate(tmp_engine)
    finally:
        tmp_engine.dispose()


@contextmanager
def session_for(db_file: str):
    """A one-off Session bound to a specific user's file, independent of the
    active engine - for reading/seeding a user's database without switching
    into it. The engine is disposed on exit so the file isn't left with a
    lingering pooled connection - on Windows in particular, that connection
    holding the file open blocks deleting it immediately afterward, which is
    exactly what this is used for (admin: create/inspect/delete a user)."""
    path = _db_path_for(db_file)
    tmp_engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    session = None
    try:
        _migrate(tmp_engine)
        session = sessionmaker(bind=tmp_engine, autoflush=False, expire_on_commit=False)()
        yield session
    finally:
        if session is not None:
            session.close()
        tmp_engine.dispose()


def _ensure_db_file_exists() -> None:
    """Self-heals a .db file deleted out from under an ALREADY-RUNNING process
    - not just one deleted while the app was closed, which _initial_db_path/
    switch_active_db already handle naturally on the next startup/profile
    switch. SQLite silently recreates an empty FILE at a missing path on the
    next connection, but not the schema inside it, so without this the very
    next query would fail with "no such table" (a 500) instead of just
    finding nothing (an empty dashboard that the next sync cycle repopulates
    from Sheets, same as a deletion caught at startup). Checked on every
    get_session()/session_scope() call since the active profile can stay the
    same for hours - this can happen at any moment, not just at startup."""
    db_path = engine.url.database
    if db_path and not Path(db_path).exists():
        init_db()


# Another device on the Wi-Fi works in its own profile (app/security/one_login.py),
# not the one open on this computer. Set for the length of its request: None is
# this computer's open profile, "" a device that hasn't opened a profile yet.
request_db: ContextVar[Optional[str]] = ContextVar("request_db", default=None)
_other_engines: dict = {}
_other_lock = threading.Lock()


class NoProfile(Exception):
    """Another device asked for data before opening one of its profiles."""


def _session_factory():
    db_file = request_db.get()
    if db_file is None:
        _ensure_db_file_exists()
        return SessionLocal
    if not db_file:
        raise NoProfile()
    with _other_lock:
        other = _other_engines.get(db_file)
        if other is None or not Path(other.url.database).exists():
            other = create_engine(f"sqlite:///{_db_path_for(db_file)}", connect_args={"check_same_thread": False})
            _other_engines[db_file] = other
    _migrate(other)
    return sessionmaker(bind=other, autoflush=False, expire_on_commit=False)


def get_session():
    session = _session_factory()()
    try:
        yield session
    finally:
        session.close()


@contextmanager
def session_scope():
    session = _session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
