"""A profile's file from an older release opens as today's shape, and the
numbered steps (app/core/schema_steps.py) run once each, all or nothing.

tests/old_schemas/ holds what a fresh database of each release looked like,
from v0.4, the first that stored amounts as whole paise. Files from before it
held rupees in a FLOAT column and were converted by hand at the time."""
import logging
import sqlite3
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text

from app.core import db, schema_steps

OLD = sorted((Path(__file__).parent / "old_schemas").glob("*.sql"), key=lambda p: [int(n) for n in p.stem[1:].split(".")])


def _shape(path: Path) -> tuple[dict, set]:
    """Each table's columns (name and type) and every index."""
    with sqlite3.connect(path) as con:
        tables = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
        columns = {t: {r[1]: r[2].upper() for r in con.execute(f'PRAGMA table_info("{t}")')} for t in tables}
        indexes = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")}
    return columns, indexes


def _open(path: Path):
    engine = create_engine(f"sqlite:///{path}")
    db._migrate(engine)
    return engine


@pytest.fixture
def fresh(tmp_path):
    engine = _open(tmp_path / "fresh.db")
    engine.dispose()
    return _shape(tmp_path / "fresh.db")


def test_the_old_schemas_go_back_to_v04():
    assert [p.stem for p in OLD][:1] == ["v0.4"] and len(OLD) >= 5


@pytest.mark.parametrize("old", OLD, ids=[p.stem for p in OLD])
def test_a_file_from_an_older_release_opens_as_todays_shape(tmp_path, fresh, old):
    path = tmp_path / f"{old.stem}.db"
    with sqlite3.connect(path) as con:
        con.executescript(old.read_text(encoding="utf-8"))
    _open(path).dispose()
    columns, indexes = _shape(path)
    assert columns == fresh[0]
    assert indexes == fresh[1]  # v0.4 had no index on transactions.phone_queue_id
    with sqlite3.connect(path) as con:
        assert con.execute("PRAGMA user_version").fetchone()[0] == len(schema_steps.STEPS)


def _version(path: Path) -> int:
    with sqlite3.connect(path) as con:
        return con.execute("PRAGMA user_version").fetchone()[0]


def _add_note(conn):
    conn.exec_driver_sql("ALTER TABLE accounts ADD COLUMN note VARCHAR(20)")


def _fill_note(conn):
    conn.execute(text("UPDATE accounts SET note = 'checked'"))


def test_steps_run_once_each_in_order_and_keep_a_copy_first(tmp_path):
    path = tmp_path / "p.db"
    engine = _open(path)
    with engine.begin() as conn:
        conn.execute(text("INSERT INTO accounts (name, account_type, is_active, is_default) VALUES ('Primary', 'bank', 1, 1)"))
    ran = []
    steps = [lambda c: (ran.append(1), _add_note(c)), lambda c: (ran.append(2), _fill_note(c))]
    db._run_steps(engine, steps)
    db._run_steps(engine, steps)  # already done: nothing again
    assert ran == [1, 2] and _version(path) == 2
    with engine.connect() as conn:
        assert conn.execute(text("SELECT note FROM accounts")).scalar() == "checked"
    engine.dispose()
    copy = tmp_path / "p.db.before-v1"
    assert copy.exists() and "note" not in _shape(copy)[0]["accounts"]


def test_a_failing_step_leaves_the_file_as_it_was(tmp_path):
    path = tmp_path / "p.db"
    engine = _open(path)

    def half_done(conn):
        _add_note(conn)
        raise RuntimeError("stopped halfway")

    with pytest.raises(RuntimeError, match="halfway"):
        db._run_steps(engine, [half_done])
    engine.dispose()
    assert _version(path) == 0
    assert "note" not in _shape(path)[0]["accounts"]  # the ALTER was undone too


def test_a_file_upgraded_by_a_newer_app_is_left_alone(tmp_path, caplog):
    path = tmp_path / "p.db"
    engine = _open(path)
    with engine.begin() as conn:
        conn.exec_driver_sql("PRAGMA user_version = 5")
    with caplog.at_level(logging.WARNING):
        db._run_steps(engine, [_add_note])
    engine.dispose()
    assert "newer version" in caplog.text and _version(path) == 5
    assert "note" not in _shape(path)[0]["accounts"]
