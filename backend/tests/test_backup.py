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
    assert "isn't connected" in out["last_error"] and out["last_at"] is None and not out["drive_found"]
    backup.run()  # the next hourly look: still skipped, but logged once a day
    assert [e["result"] for e in backup.status()["log"]] == ["skipped"]
    drive.mkdir()
    out = backup.run()
    assert out["last_error"] == ""  # plugged back in: the next look does it
    assert [e["result"] for e in out["log"]] == ["ok", "skipped"] and "MB" in out["log"][0]["message"]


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


def test_only_the_admin_profile_sees_or_sets_backups(home, monkeypatch):
    from fastapi import HTTPException
    from app.api import backup as route
    data, drive = home
    monkeypatch.setattr(route, "is_admin_profile_active", lambda: False)
    for call in (lambda: route.set_folder(route.FolderIn(folder=str(drive))), route.get_status, route.back_up_now,
                 lambda: route.make_key(route.NewKeyIn()), lambda: route.check_key(route.KeyIn(private_key="x")),
                 route.export_locked, route.remove_unlocked):
        with pytest.raises(HTTPException) as refused:  # accounts and profiles don't see it at all
            call()
        assert refused.value.status_code == 403
    assert backup.status()["folder"] is None
    monkeypatch.setattr(route, "is_admin_profile_active", lambda: True)
    assert route.set_folder(route.FolderIn(folder=str(drive)))["last_error"] == ""
    assert backup.status()["kept"] == [date.today().isoformat()]


# Locked backups: a key pair, the private key never kept (app/security/backup_lock.py).

def _count(path):
    con = sqlite3.connect(path)  # closed, or Windows won't let the restore move the folder
    try:
        return con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    finally:
        con.close()


def _locked_day(drive):
    return drive / backup.SUBFOLDER / f"{date.today().isoformat()}{backup.LOCKED}"


def test_a_new_key_pauses_backups_until_it_is_checked_then_locks_each_day(home):
    from app.security import backup_lock
    from app.security.backup_lock import WrongKey
    data, drive = home
    backup.set_folder(str(drive))
    private = backup.new_key()
    assert private.startswith("AGE-SECRET-KEY-1") and backup.status()["public_key"].startswith("age1")
    out = backup.run(force=True)
    assert out["last_error"] == backup.PAUSED and not _locked_day(drive).exists()  # nobody gets backups they can't open
    with pytest.raises(WrongKey):
        backup.check_key(backup_lock.new_pair()[1])  # someone else's key
    with pytest.raises(WrongKey, match="isn't a backup key"):
        backup.check_key("not a key")
    out = backup.check_key(private)
    assert out["key_checked"] and out["last_error"] == "" and _locked_day(drive).is_file()
    assert not (drive / backup.SUBFOLDER / date.today().isoformat()).exists()  # no unlocked copy on the drive
    sealed = _locked_day(drive).read_bytes()
    assert sealed.startswith(b"age-encryption.org/v1") and b"users:" not in sealed and b"transactions" not in sealed
    assert backup.check_key(private)["opened"] == date.today().isoformat()  # opens it all the way through
    with pytest.raises(ValueError):
        backup.new_key()  # replacing a key is a choice, never an accident


def test_the_private_key_is_never_stored(home):
    data, drive = home
    backup.set_folder(str(drive))
    private = backup.new_key()
    backup.check_key(private)
    for f in [*data.rglob("*"), *drive.rglob("*")]:
        if f.is_file():
            assert private.encode() not in f.read_bytes(), f


def test_a_locked_day_restores_only_with_its_key(home):
    from app.security import backup_lock
    from app.security.backup_lock import WrongKey
    data, drive = home
    backup.set_folder(str(drive))
    private = backup.new_key()
    backup.check_key(private)
    _db(data / "aaa.db", 10)
    with pytest.raises(ValueError, match="needs the backup key"):
        backup.restore(_locked_day(drive), data)
    with pytest.raises(WrongKey):
        backup.restore(_locked_day(drive), data, private=backup_lock.new_pair()[1])
    assert _count(data / "aaa.db") == 13  # a wrong key changes nothing
    aside = backup.restore(_locked_day(drive), data, private=private)
    assert _count(data / "aaa.db") == 3 and _count(data / "bbb.db") == 5 and _count(aside / "aaa.db") == 13
    assert (data / "credentials" / "key.json").exists() and (data / "backup.json").exists()


def test_a_crafted_locked_file_cannot_write_outside_the_restore(home, tmp_path):
    import zipfile
    from app.security import backup_lock
    data, drive = home
    public, private = backup_lock.new_pair()  # anyone with a public key can lock a file to it
    zipped, evil = tmp_path / "evil.zip", tmp_path / "evil.age"
    with zipfile.ZipFile(zipped, "w") as z:
        z.writestr("manifest.json", '{"databases": {}}')
        z.writestr("../../outside.txt", "gotcha")
    backup_lock.lock(zipped, evil, public)
    with pytest.raises(ValueError, match="outside the backup"):
        backup.restore(evil, data, private=private)
    assert not any(p.name == "outside.txt" for p in tmp_path.rglob("*")) and (data / "aaa.db").exists()


def test_a_download_is_locked_with_the_checked_key(home, tmp_path):
    from app.security import backup_lock
    data, drive = home
    with pytest.raises(ValueError, match="key first"):
        backup.export_locked()
    private = backup.new_key()
    with pytest.raises(ValueError, match="key first"):
        backup.export_locked()  # made but not checked yet
    backup.check_key(private)  # no drive set: checks the key alone
    path = backup.export_locked()
    try:
        backup_lock.unlock(path, tmp_path / "out.zip", private)
        import zipfile
        with zipfile.ZipFile(tmp_path / "out.zip") as z:
            assert {"aaa.db", "bbb.db", "manifest.json", "credentials/key.json"} <= set(z.namelist())
            assert "backup.json" not in z.namelist() and not any(n.startswith("logs/") for n in z.namelist())
    finally:
        path.unlink()


def test_unlocked_days_go_only_once_a_locked_one_is_there(home):
    data, drive = home
    backup.set_folder(str(drive))
    root = drive / backup.SUBFOLDER
    (root / "2026-01-01").mkdir(parents=True)
    with pytest.raises(ValueError, match="no locked backup"):
        backup.remove_unlocked()
    backup.check_key(backup.new_key())
    assert backup.status()["unlocked_days"] == 1
    out = backup.remove_unlocked()
    assert out["unlocked_days"] == 0 and out["kept"] == [date.today().isoformat()]


def test_locked_and_unlocked_days_age_out_together(home):
    data, drive = home
    backup.set_folder(str(drive))
    root = drive / backup.SUBFOLDER
    root.mkdir()
    for d in range(1, 10):
        (root / f"2026-01-{d:02d}").mkdir()
        (root / f"2026-02-{d:02d}{backup.LOCKED}").write_bytes(b"x")
    backup.check_key(backup.new_key())
    kept = backup.status()["kept"]
    assert len(kept) == backup.KEEP and kept[0] == date.today().isoformat()
    assert "2026-01-01" not in kept and "2026-02-09" in kept
