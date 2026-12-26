"""The daily backup to an external drive, and putting one back."""
import json
import sqlite3
from datetime import date

import pytest

from app import backup


def _db(path, rows):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY, description TEXT)")
    con.executemany("INSERT INTO transactions (description) VALUES (?)", [(f"row {i}",) for i in range(rows)])
    con.commit()
    con.close()


@pytest.fixture()
def home(tmp_path, monkeypatch):
    data, drive = tmp_path / "data", tmp_path / "usb"
    data.mkdir()
    drive.mkdir()
    _db(data / "aaa.db", 3)
    _db(data / "bbb.db", 5)
    (data / "users_registry.yaml").write_text("users: {}\n")
    (data / "credentials").mkdir()
    (data / "credentials" / "key.json").write_text("{}")
    (data / "logs").mkdir()
    (data / "logs" / "app.log").write_text("big")
    monkeypatch.setattr(backup, "DATA", data)
    monkeypatch.setattr(backup, "STATE", data / "backup.json")
    return data, drive


def test_a_day_is_copied_checked_and_then_left_alone(home):
    data, drive = home
    assert backup.run()["last_at"] is None  # no drive chosen: nothing happens
    backup.set_folder(str(drive))
    out = backup.run()
    day = drive / backup.SUBFOLDER / date.today().isoformat()
    manifest = json.loads((day / "manifest.json").read_text())
    assert manifest["databases"] == {"aaa.db": 3, "bbb.db": 5}  # counted in the copies, which opened cleanly
    assert (day / "credentials" / "key.json").exists() and (day / "users_registry.yaml").exists()
    assert not (day / "logs").exists() and not (day / "backup.json").exists()
    assert out["days_since"] == 0 and out["kept"] == [date.today().isoformat()] and out["last_error"] == ""
    _db(data / "aaa.db", 1)
    backup.run()  # once a day: a second open doesn't copy again
    assert json.loads((day / "manifest.json").read_text())["databases"]["aaa.db"] == 3
    backup.run(force=True)  # Back up now does
    assert json.loads((day / "manifest.json").read_text())["databases"]["aaa.db"] == 4


def test_an_unplugged_drive_says_so_and_is_tried_again(home):
    data, drive = home
    backup.set_folder(str(drive))
    drive.rmdir()
    out = backup.run()
    assert "isn't plugged in" in out["last_error"] and out["last_at"] is None and not out["drive_found"]
    drive.mkdir()
    assert backup.run()["last_error"] == ""  # plugged back in: the next look does it


def test_only_the_newest_days_are_kept(home, monkeypatch):
    data, drive = home
    backup.set_folder(str(drive))
    root = drive / backup.SUBFOLDER
    root.mkdir()
    for d in range(1, 20):
        (root / f"2026-01-{d:02d}").mkdir()
    (root / "notes").mkdir()  # not a day: never touched
    backup.run()
    kept = backup.status()["kept"]
    assert len(kept) == backup.KEEP and kept[0] == date.today().isoformat() and "2026-01-01" not in kept
    assert (root / "notes").exists()


def test_a_folder_must_exist_and_be_outside_the_data(home):
    data, drive = home
    with pytest.raises(ValueError, match="isn't a folder"):
        backup.set_folder(str(drive / "missing"))
    with pytest.raises(ValueError, match="outside"):
        backup.set_folder(str(data / "credentials"))


def test_restore_puts_a_day_back_and_keeps_what_was_there(home):
    data, drive = home
    backup.set_folder(str(drive))
    backup.run()
    day = drive / backup.SUBFOLDER / date.today().isoformat()
    _db(data / "aaa.db", 10)  # lost work after the backup...
    (data / "bbb.db").unlink()  # ...and a lost profile
    aside = backup.restore(day, data)
    count = lambda p: sqlite3.connect(p).execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    assert count(data / "aaa.db") == 3 and count(data / "bbb.db") == 5
    assert (data / "credentials" / "key.json").exists() and (data / "logs" / "app.log").exists()
    assert (data / "backup.json").exists()  # still backs up to the same drive
    assert count(aside / "aaa.db") == 13  # the state before the restore, kept


def test_a_damaged_copy_is_never_restored(home):
    data, drive = home
    backup.set_folder(str(drive))
    backup.run()
    day = drive / backup.SUBFOLDER / date.today().isoformat()
    (day / "aaa.db").write_bytes(b"not a database")
    with pytest.raises(sqlite3.DatabaseError):
        backup.restore(day, data)
    assert (data / "aaa.db").exists()  # nothing was moved
