"""A backup is only proven once it has been put back. Here, every time the
tests run: two real profiles (the app's own tables, filled with the made-up
demo data) are backed up locked with a key, restored into an empty data
folder as on a new computer, and every table of every database, every other
file, and what the app works out from them must match what was there."""
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from app import backup
from app.core import db
from app.dashboard import calculations as calc
from app.imports.demo_data import seed_demo_data
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository

PROFILES = ("Household.db", "Travel.db")


def _tables(path: Path) -> dict[str, list]:
    """Each table's schema and rows, in order."""
    con = sqlite3.connect(path)
    try:
        names = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")]
        return {n: (con.execute("SELECT sql FROM sqlite_master WHERE name = ?", (n,)).fetchone()[0],
                    con.execute(f'SELECT * FROM "{n}" ORDER BY rowid').fetchall()) for n in names}
    finally:
        con.close()  # or Windows won't let a folder holding it be moved


def _files(data: Path) -> dict[str, bytes]:
    return {p.relative_to(data).as_posix(): p.read_bytes() for p in sorted(data.rglob("*"))
            if p.is_file() and p.suffix != ".db" and "logs" not in p.parts and p.name != "backup.json"}


def _figures(data: Path, name: str) -> dict:
    with db.session_for(name) as session:
        return calc.totals(session, date(2000, 1, 1), date.today())


@pytest.fixture()
def computer(tmp_path, monkeypatch):
    """A data folder as the app lays it out, with two filled profiles, and a backup drive."""
    data, drive = tmp_path / "pc" / "data", tmp_path / "usb"
    (data / "profiles").mkdir(parents=True)
    (data / "state").mkdir()
    (data / "keys" / "credentials").mkdir(parents=True)
    drive.mkdir()
    place = {"data": data}
    monkeypatch.setattr(db, "_db_path_for", lambda name: place["data"] / "profiles" / name)
    monkeypatch.setattr(backup, "DATA", data)
    monkeypatch.setattr(backup, "STATE", data / "state" / "backup.json")
    for n, name in enumerate(PROFILES):
        db.create_empty_db(name)
        with db.session_for(name) as session:
            CategoryRepository(session).ensure_defaults()
            AccountRepository(session).ensure_default()
            seed_demo_data(session, months_back=6 + n)
            session.commit()
    (data / "state" / "users_registry.yaml").write_text("users:\n  Household: {db_file: Household.db}\n", encoding="utf-8")
    (data / "keys" / "credentials" / "made-up.enc").write_bytes(b"\x00made-up encrypted key\xff")
    return data, drive, place


def test_a_locked_backup_comes_back_whole_on_a_new_computer(computer, tmp_path):
    data, drive, place = computer
    before = {name: _tables(data / "profiles" / name) for name in PROFILES}
    figures = {name: _figures(data, name) for name in PROFILES}
    files = _files(data)
    assert all(len(t["transactions"][1]) > 20 for t in before.values())  # real data, not an empty file

    backup.set_folder(str(drive))
    private = backup.new_key()
    backup.check_key(private)  # the first check makes today's locked backup
    day = drive / backup.SUBFOLDER / f"{date.today().isoformat()}{backup.LOCKED}"
    assert day.is_file()

    new = tmp_path / "new-pc" / "data"  # nothing there yet
    new.parent.mkdir()
    backup.restore(day, new, private=private)
    place["data"] = new  # the app now opens the restored profiles

    for name in PROFILES:
        assert _tables(new / "profiles" / name) == before[name], f"{name} changed in the backup"
        assert _figures(new, name) == figures[name]
    assert {k: v for k, v in _files(new).items() if not k.startswith("keys/.credentials_key")} == files


def test_an_unlocked_backup_comes_back_whole_over_later_changes(computer):
    data, drive, place = computer
    before = _tables(data / "profiles" / "Household.db")
    backup.set_folder(str(drive))
    backup.run(force=True)
    con = sqlite3.connect(data / "profiles" / "Household.db")  # a change after the backup...
    con.execute("DELETE FROM transactions WHERE id = (SELECT MIN(id) FROM transactions)")
    con.commit()
    con.close()
    (data / "profiles" / "Travel.db").unlink()
    aside = backup.restore(drive / backup.SUBFOLDER / date.today().isoformat(), data)
    assert _tables(data / "profiles" / "Household.db") == before
    assert (data / "profiles" / "Travel.db").exists()
    assert len(_tables(aside / "profiles" / "Household.db")["transactions"][1]) == len(before["transactions"][1]) - 1  # kept aside
