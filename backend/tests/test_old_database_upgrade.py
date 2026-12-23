import sqlite3

from sqlalchemy import create_engine, inspect

import app.core.db as db


def test_create_empty_db_adds_columns_missing_from_an_older_file(tmp_path, monkeypatch):
    """The Android host opens its saved per-viewer files only through
    create_empty_db(); one saved by an older app version must gain any newer
    column, or the first query on it fails ("no such column")."""
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    path = tmp_path / "viewer_old.db"

    con = sqlite3.connect(path)  # the two tables as an older app version created them
    con.execute("CREATE TABLE categories (id INTEGER PRIMARY KEY, name VARCHAR(64) NOT NULL UNIQUE, "
                "color_hex VARCHAR(7), is_active BOOLEAN, counts_as_expense BOOLEAN, is_essential BOOLEAN, "
                "created_at DATETIME)")
    con.execute("CREATE TABLE accounts (id INTEGER PRIMARY KEY, name VARCHAR(64) NOT NULL UNIQUE, "
                "account_type VARCHAR(32), is_active BOOLEAN, created_at DATETIME)")
    con.execute("INSERT INTO categories (name, is_active, counts_as_expense, is_essential) VALUES ('SIP', 1, 0, 1)")
    con.commit()
    con.close()

    db.create_empty_db("viewer_old.db")

    engine = create_engine(f"sqlite:///{path}")
    cols = {t: {c["name"] for c in inspect(engine).get_columns(t)} for t in ("categories", "accounts")}
    engine.dispose()
    assert {"group_id", "is_income"} <= cols["categories"]
    assert "is_default" in cols["accounts"]
    con = sqlite3.connect(path)  # existing rows survive and get the column defaults
    assert con.execute("SELECT name, is_income FROM categories").fetchall() == [("SIP", 0)]
    con.close()


def _old_file(path):
    con = sqlite3.connect(path)  # categories as v1.19 made it: no is_transfer yet
    con.execute("CREATE TABLE categories (id INTEGER PRIMARY KEY, name VARCHAR(64) NOT NULL UNIQUE, "
                "color_hex VARCHAR(7), is_active BOOLEAN, counts_as_expense BOOLEAN, is_essential BOOLEAN, "
                "group_id INTEGER, is_income BOOLEAN, created_at DATETIME)")
    con.execute("INSERT INTO categories (name, is_active, counts_as_expense, is_essential, is_income) "
                "VALUES ('Food', 1, 1, 1, 0)")
    con.commit()
    con.close()


def test_every_way_of_opening_a_file_upgrades_it_first(tmp_path, monkeypatch):
    """The phone's quick add opened an older file with session_for() alone and
    failed: "no such column: categories.is_transfer". Now no caller has to
    remember to upgrade: session_for() and another device's session do it."""
    from app.repositories.categories import CategoryRepository
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    _old_file(tmp_path / "quick_add.db")
    with db.session_for("quick_add.db") as s:
        assert [c.name for c in CategoryRepository(s).list()] == ["Food"]

    _old_file(tmp_path / "other_device.db")
    token = db.request_db.set("other_device.db")
    try:
        with db.session_scope() as s:
            assert [c.name for c in CategoryRepository(s).list()] == ["Food"]
    finally:
        db.request_db.reset(token)
        with db._other_lock:
            db._other_engines.pop("other_device.db").dispose()
