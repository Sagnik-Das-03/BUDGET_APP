"""The data folder's layout (app/core/paths.py): profiles/, state/, keys/, run/,
logs/, and the one-time move of an older, loose folder into them."""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from app import backup
from app.core import paths

BACKEND = Path(__file__).resolve().parents[1]


def loose(data: Path) -> Path:
    """A data folder as versions before the folders kept it."""
    data.mkdir(parents=True)
    for name in ("aaa.db", "aaa.db-wal", "bbb.db", "users_registry.yaml", "users_registry.yaml.bak", "backup.json",
                 "page_visits.json", "phone_queue.json", ".credentials_key", ".account_session_secret", ".phone_link",
                 "notes-by-hand.txt"):
        (data / name).write_text(name)
    for folder in ("credentials", "logs", "queue_files"):
        (data / folder).mkdir()
        (data / folder / "inside").write_text("x")
    return data


def test_a_loose_folder_is_moved_into_its_folders(tmp_path):
    data = loose(tmp_path / "data")
    assert paths.tidy(data)
    assert {p.name for p in (data / "profiles").iterdir()} == {"aaa.db", "aaa.db-wal", "bbb.db"}
    assert {p.name for p in (data / "state").iterdir()} == {
        "users_registry.yaml", "users_registry.yaml.bak", "backup.json", "page_visits.json", "phone_queue.json", "queue_files"}
    assert {p.name for p in (data / "keys").iterdir()} == {".credentials_key", ".account_session_secret", ".phone_link", "credentials"}
    assert (data / "keys" / "credentials" / "inside").read_text() == "x"  # a folder moves whole
    # Left alone: logs, and what the app doesn't know.
    assert (data / "logs" / "inside").exists() and (data / "notes-by-hand.txt").exists()
    assert paths.tidy(data)  # a second time: nothing left to move


def test_a_file_in_both_places_stops_the_move(tmp_path):
    data = loose(tmp_path / "data")
    (data / "state").mkdir()
    (data / "state" / "backup.json").write_text("newer")
    assert not paths.tidy(data)
    assert (data / "aaa.db").exists() and (data / "backup.json").read_text() == "backup.json"  # nothing moved
    assert (data / "state" / "backup.json").read_text() == "newer"  # nothing overwritten


def test_a_move_that_fails_halfway_puts_everything_back(tmp_path, monkeypatch):
    data = loose(tmp_path / "data")
    before = sorted(p.relative_to(data).as_posix() for p in data.rglob("*"))
    real, calls = os.replace, []

    def replace(src, dst):
        calls.append(src)
        if len(calls) == 5:
            raise PermissionError("in use")  # a file another program holds open
        real(src, dst)

    monkeypatch.setattr(paths.os, "replace", replace)
    assert not paths.tidy(data)
    new = ("profiles", "state", "keys")  # made, and left empty
    assert sorted(p.relative_to(data).as_posix() for p in data.rglob("*") if p.relative_to(data).as_posix() not in new) == before


def test_the_app_finds_every_profile_after_the_move(tmp_path):
    """A real start on a folder laid out the old way: the profile list and its
    databases are where the app looks, and they open."""
    env = {**os.environ, "BUDGET_TRACKER_HOME": str(tmp_path), "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    env = {k: v for k, v in env.items() if not k.upper().startswith(("GOOGLE", "SHEET", "SPREADSHEET", "FEATURES_"))}
    first = ("from app.core import db\nfrom app.security.user_registry import registry\n"
             "registry.ensure_admin_exists()\ndb.init_db()\nprint(registry.get_db_file('admin'))")
    made = subprocess.run([sys.executable, "-c", first], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert made.returncode == 0, made.stderr
    db_file = made.stdout.strip().splitlines()[-1]
    data = tmp_path / "data"
    # Laid out the old way: everything loose in data/.
    for folder in ("profiles", "state", "keys"):
        if not (data / folder).is_dir():
            continue  # no keys yet in a fresh copy
        for item in list((data / folder).iterdir()):
            shutil.move(str(item), str(data / item.name))
        (data / folder).rmdir()
    assert (data / db_file).exists() and (data / "users_registry.yaml").exists()
    second = ("from app.core import db, paths\nfrom app.security.user_registry import registry\n"
              "from sqlalchemy import text\nassert paths.NEW\n"
              "print(registry.get_db_file('admin'), db.engine.url.database)\n"
              "with db.engine.connect() as c: c.execute(text('select 1'))")
    started = subprocess.run([sys.executable, "-c", second], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert started.returncode == 0, started.stderr
    found, opened = started.stdout.strip().splitlines()[-1].split(" ", 1)
    assert found == db_file and Path(opened) == (data / "profiles" / db_file).resolve()
    assert (data / "state" / "users_registry.yaml").exists() and not (data / "users_registry.yaml").exists()


def _db(path: Path, rows: int) -> None:
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE IF NOT EXISTS transactions (id INTEGER PRIMARY KEY)")
    con.executemany("INSERT INTO transactions DEFAULT VALUES", [()] * rows)
    con.commit()
    con.close()


def test_a_backup_of_the_new_layout_copies_databases_safely_and_comes_back(tmp_path, monkeypatch):
    data, drive = tmp_path / "data", tmp_path / "usb"
    for folder in ("profiles", "state", "keys/credentials", "run", "logs"):
        (data / folder).mkdir(parents=True)
    drive.mkdir()
    _db(data / "profiles" / "aaa.db", 3)
    (data / "state" / "users_registry.yaml").write_text("users: []\n")
    (data / "keys" / "credentials" / "k.enc").write_text("x")
    (data / "run" / ".app_pid").write_text("1")
    (data / "logs" / "app.log").write_text("big")
    monkeypatch.setattr(backup, "DATA", data)
    monkeypatch.setattr(backup, "STATE", data / "state" / "backup.json")
    backup.set_folder(str(drive))
    backup.run()
    day = drive / backup.SUBFOLDER / date.today().isoformat()
    manifest = json.loads((day / "manifest.json").read_text())
    assert manifest["databases"] == {"profiles/aaa.db": 3}  # SQLite's own copy, inside profiles/
    assert (day / "keys" / "credentials" / "k.enc").exists() and (day / "state" / "users_registry.yaml").exists()
    assert not (day / "state" / "backup.json").exists() and not (day / "run").exists() and not (day / "logs").exists()

    aside = backup.restore(day, data)
    assert (data / "profiles" / "aaa.db").exists() and (data / "state" / "users_registry.yaml").exists()
    assert (data / "state" / "backup.json").exists()  # still backs up to the same drive
    assert (aside / "logs" / "app.log").exists() and (data / "logs" / "app.log").exists()


@pytest.mark.parametrize("module, name", [
    ("app.security.user_registry", "REGISTRY_PATH"),
    ("app.core.paths", "CREDENTIALS"),  # credentials_crypto.CREDENTIALS_DIR: each test has its own
    ("app.api.usage", "PATH"), ("app.core.paths", "TIMINGS"),  # timings.PATH: each test has its own ("app.llm.models_store", "CHOICES"),
])
def test_every_file_is_in_one_of_the_folders(module, name):
    place = getattr(__import__(module, fromlist=[name]), name)
    assert place.parent.parent == paths.DATA and place.parent.name in ("state", "keys")


def test_never_tidied_under_a_running_app(tmp_path):
    """v1.68: the launcher tidied while the server it had started used the old
    places, and the server showed no accounts. Now a running app is left alone."""
    data = tmp_path / "data"
    data.mkdir()
    (data / "users_registry.yaml").write_text("users: {}\n")
    (data / "abc.db").write_bytes(b"db")
    assert not paths.tidy(data, app_answers=lambda: True)
    assert (data / "users_registry.yaml").exists() and (data / "abc.db").exists()  # nothing moved
    assert not (data / "state").exists() and not (data / "profiles").exists()
    assert paths.tidy(data, app_answers=lambda: False)  # the next start, with the app closed
    assert (data / "state" / "users_registry.yaml").exists() and (data / "profiles" / "abc.db").exists()
