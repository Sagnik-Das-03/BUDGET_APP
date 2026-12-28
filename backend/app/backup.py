"""A copy of everything in backend/data on a drive you choose, once a day.

Each day gets its own folder, "BudgetTracker backups/YYYY-MM-DD", and the
newest KEEP days are kept. Databases are copied with SQLite's own backup, so
a copy taken while the app runs is never half-written; each copy is checked
before it counts. The day's folder is written under another name first and
renamed when it's complete, so a drive pulled out halfway leaves no folder
that looks like a backup.

It runs on the first open each day and is looked at every hour after: an
unplugged drive is tried again later, and the Settings page says so.
`restore()` puts a backup back while the app is closed, keeping what was
there aside first:  python -m app.backup restore "E:\\BudgetTracker backups\\2026-12-26"
(only app.core.config is loaded, so no database is open while it moves them).

Locked backups: once a key pair is made (app/security/backup_lock.py), each
day is one file, "YYYY-MM-DD.age", that only the private key opens. The app
keeps the public key alone. The unlocked copy is put together in a temporary
folder on this computer and never reaches the drive; backups wait until the
new key has been pasted back once, so nobody is left with backups they can't
open. restore asks for the key:  python -m app.backup restore "E:\\…\\2026-12-27.age"
"""
import json
import logging
import os
import shutil
import sqlite3
import string
import sys
import tempfile
import threading
import zipfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from app.core import paths
from app.security import backup_lock

logger = logging.getLogger("budget_tracker.backup")

DATA = paths.DATA
STATE = paths.BACKUP_STATE
SUBFOLDER = "BudgetTracker backups"
KEEP = 14
LOG_KEEP = 60  # entries in the Admin page's log
EVERY_SECONDS = 3600
LOCKED = ".age"
# Left out, as paths inside the data folder: logs are big and rebuilt, run/ only
# says which process is which, and the state says where backups go, not what's in them.
SKIP = {"logs", "run", STATE.relative_to(DATA).as_posix(), "backup.json"}  # the last: a run in the old layout (app/core/paths.py)

_lock = threading.Lock()
_stop = threading.Event()


def _read() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _write(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=2), encoding="utf-8")
    tmp.replace(STATE)


def _today() -> str:
    return date.today().isoformat()


def _day(p: Path) -> Optional[str]:
    """"2026-12-27" for that day's folder or locked file; None for anything else."""
    name = p.name[:-len(LOCKED)] if p.is_file() and p.name.endswith(LOCKED) else p.name if p.is_dir() else ""
    try:
        date.fromisoformat(name)
    except ValueError:
        return None
    return name


def _days(root: Path) -> list[Path]:
    """The days in a backup folder, folders and locked files alike, newest first."""
    if not root.is_dir():
        return []
    return sorted((p for p in root.iterdir() if _day(p)), key=lambda p: (_day(p), p.is_file()), reverse=True)


def _drop(p: Path) -> None:
    if p.is_dir():
        shutil.rmtree(p, ignore_errors=True)
    else:
        p.unlink(missing_ok=True)


def status() -> dict:
    state = _read()
    folder = state.get("folder")
    root = Path(folder) / SUBFOLDER if folder else None
    last_day = state.get("last_day")
    days = _days(root) if root else []
    return {
        "folder": folder,
        "drive_found": bool(folder and Path(folder).is_dir()),
        "last_at": state.get("last_at"),
        "last_error": state.get("last_error") or "",
        "days_since": (date.today() - date.fromisoformat(last_day)).days if last_day else None,
        "kept": [_day(p) for p in days],
        "keep": KEEP,
        "log": state.get("log", []),
        # Locking: the public key only. The private one is never here.
        "public_key": state.get("public_key"),
        "key_checked": bool(state.get("key_checked")),
        "key_made_at": state.get("key_made_at"),
        "unlocked_days": sum(p.is_dir() for p in days),
    }


def _log(state: dict, result: str, message: str) -> None:
    """For the Admin page, newest first. A skip is written once a day, not at every hourly look."""
    log = state.setdefault("log", [])
    if result == "skipped" and log and log[0]["result"] == "skipped" and log[0]["at"][:10] == _today():
        return
    log.insert(0, {"at": datetime.now().isoformat(timespec="seconds"), "result": result, "message": message})
    del log[LOG_KEEP:]


def set_folder(folder: Optional[str]) -> None:
    """Where backups go; None stops them. Checked here so a typo can't save."""
    if folder:
        path = Path(folder).expanduser()
        if not path.is_absolute() or not path.is_dir():
            raise ValueError(f"{folder} isn't a folder on this computer. Plug the drive in, or check the path.")
        if path.resolve() == DATA.resolve() or DATA.resolve() in path.resolve().parents:
            raise ValueError("Pick a folder outside the app's own data: a backup there goes down with it.")
        folder = str(path)
    with _lock:
        state = _read()
        state["folder"] = folder
        state["last_error"] = ""
        _write(state)


def _copy_db(source: Path, target: Path) -> int:
    """SQLite's backup: safe while the app writes. Its transaction count, from the copy."""
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    return _check_db(target)


def _check_db(path: Path) -> int:
    con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
    try:
        if con.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError(f"{path.name} didn't copy cleanly")
        has = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='transactions'").fetchone()
        return con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] if has else 0
    finally:
        con.close()


def _copy_all(target: Path) -> dict:
    """Everything in the data folder but SKIP, folders and all. A database is
    copied with SQLite's own backup, wherever it sits (profiles/)."""
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "databases": {}, "files": []}

    def walk(folder: Path) -> None:
        for item in sorted(folder.iterdir()):
            rel = item.relative_to(DATA).as_posix()
            if rel in SKIP or item.suffix == ".tmp":
                continue
            if item.is_dir():
                (target / rel).mkdir(parents=True, exist_ok=True)
                walk(item)
            elif item.suffix == ".db":
                manifest["databases"][rel] = _copy_db(item, target / rel)
            elif not item.name.endswith(("-wal", "-shm", "-journal")):
                shutil.copy2(item, target / rel)
                manifest["files"].append(rel)

    walk(DATA)
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def _locked_copy(target: Path, public: str) -> None:
    """Everything, zipped and locked into one file. The unlocked copy stays in a
    temporary folder on this computer, removed straight after."""
    with tempfile.TemporaryDirectory(prefix="budget-backup-") as tmp:
        folder, zipped = Path(tmp) / "backup", Path(tmp) / "backup.zip"
        folder.mkdir()
        _copy_all(folder)
        # The key that opens the Google keys and phone links, in plain: on
        # Windows the data folder only has it wrapped for this computer
        # (app/security/credentials_crypto.py), so a new one could never open
        # them. Only here, inside the lock; an unlocked backup never has it.
        from app.security import credentials_crypto
        key = credentials_crypto.plain_key()
        if key:
            plain = folder / paths.CREDENTIALS_KEY.relative_to(paths.DATA)
            plain.parent.mkdir(parents=True, exist_ok=True)
            plain.write_bytes(key)
        with zipfile.ZipFile(zipped, "w", zipfile.ZIP_DEFLATED) as z:
            for f in sorted(folder.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(folder).as_posix())
        backup_lock.lock(zipped, target, public)


PAUSED = "Backups are paused until the new key is checked: paste it in below to show it was saved."


def run(force: bool = False) -> dict:
    """Today's backup, unless it's done (or `force`). What happened, as status()."""
    with _lock:
        state = _read()
        folder = state.get("folder")
        if not folder or (not force and state.get("last_day") == _today()):
            return status()
        root = Path(folder) / SUBFOLDER
        public = state.get("public_key")
        if public and not state.get("key_checked"):
            state["last_error"] = PAUSED
            _log(state, "skipped", "waiting for the new key to be checked")
            _write(state)
            return status()
        try:
            if not Path(folder).is_dir():
                # Not an error: skipped, and looked at again in an hour.
                state["last_error"] = f"The backup drive isn't connected ({folder}). Skipped for now; it's tried again every hour."
                _log(state, "skipped", f"{folder} isn't connected")
                _write(state)
                return status()
            root.mkdir(exist_ok=True)
            if public:
                final = root / f"{_today()}{LOCKED}"
                partial = root / f"{_today()}{LOCKED}.partial"
                partial.unlink(missing_ok=True)
                _locked_copy(partial, public)
                partial.replace(final)  # Back up now, a second time today, replaces the first
                _drop(root / _today())  # an unlocked copy of the same day, from before the key
            else:
                final = root / _today()
                partial = root / f"{_today()}.partial"
                shutil.rmtree(partial, ignore_errors=True)
                partial.mkdir()
                _copy_all(partial)
                if final.exists():  # Back up now, a second time today
                    shutil.rmtree(final)
                partial.rename(final)
            for old in _days(root)[KEEP:]:
                _drop(old)
            state.update(last_day=_today(), last_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         last_error="")
            sizes = final.stat().st_size if final.is_file() else sum(f.stat().st_size for f in final.rglob("*") if f.is_file())
            _log(state, "ok", f"Backed up to {final} ({sizes / 1e6:.1f} MB{', locked' if public else ''})")
            logger.info("Backed up to %s", final)
        except Exception as e:
            logger.warning("Backup failed: %s", e)
            state["last_error"] = str(e)
            _log(state, "failed", str(e))
        _write(state)
    return status()


def new_key(replace: bool = False) -> str:
    """A fresh key pair: the public key is kept, the private one returned to be
    shown once. Backups wait until check_key() has seen it."""
    with _lock:
        state = _read()
        if state.get("public_key") and not replace:
            raise ValueError("Backups already have a key. Replacing it leaves older backups needing the old one.")
        public, private = backup_lock.new_pair()
        state.update(public_key=public, key_checked=False,
                     key_made_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        _write(state)
    return private


def _newest_locked(root: Path, since: str) -> Optional[Path]:
    """The newest locked day made with the current key (on or after the day it was made)."""
    return next((p for p in _days(root) if p.is_file() and _day(p) >= since[:10]), None)


def check_key(private: str) -> dict:
    """Is this the private key the backups are locked with? It must match the
    public key, and it opens the newest locked backup made with it, all the way
    through. Never stored. The first check lets paused backups run."""
    state = _read()
    public = state.get("public_key")
    if not public:
        raise ValueError("Backups have no key yet.")
    if not backup_lock.matches(private, public):
        raise backup_lock.WrongKey("That's not the key these backups are locked with.")
    opened = None
    folder = state.get("folder")
    newest = _newest_locked(Path(folder) / SUBFOLDER, state.get("key_made_at", "")) if folder and Path(folder).is_dir() else None
    if newest:
        with tempfile.TemporaryDirectory(prefix="budget-backup-") as tmp:
            zipped = Path(tmp) / "backup.zip"
            backup_lock.unlock(newest, zipped, private)
            with zipfile.ZipFile(zipped) as z:
                if z.testzip() is not None or "manifest.json" not in z.namelist():
                    raise ValueError(f"{newest.name} opened, but what's inside is damaged.")
        opened = _day(newest)
    with _lock:
        state = _read()
        first = not state.get("key_checked")
        state["key_checked"] = True
        if state.get("last_error") == PAUSED:
            state["last_error"] = ""
        _write(state)
    out = run(force=True) if first and folder else status()
    return {**out, "opened": opened}


def export_locked() -> Path:
    """Everything, locked with the backup key, in a temporary file for the
    caller to send and then delete."""
    state = _read()
    if not state.get("public_key") or not state.get("key_checked"):
        raise ValueError("Make and check a backup key first: a download is locked with it.")
    fd, name = tempfile.mkstemp(prefix="budget-export-", suffix=LOCKED)
    os.close(fd)
    target = Path(name)
    try:
        _locked_copy(target, state["public_key"])
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return target


def remove_unlocked() -> dict:
    """Deletes the day folders from before the key, once a locked day is on the drive."""
    with _lock:
        folder = _read().get("folder")
        root = Path(folder) / SUBFOLDER if folder else None
        days = _days(root) if root else []
        if not any(p.is_file() for p in days):
            raise ValueError("There's no locked backup on the drive yet: the unlocked ones are all you have.")
        for p in days:
            if p.is_dir():
                shutil.rmtree(p)
    return status()


def start() -> None:
    """On opening, then every hour: does today's backup if it isn't done."""
    def loop():
        while True:
            try:
                run()
            except Exception:
                logger.exception("Backup check failed")
            if _stop.wait(EVERY_SECONDS):
                return
    _stop.clear()
    threading.Thread(target=loop, name="daily-backup", daemon=True).start()


def stop() -> None:
    _stop.set()


def removable_drives() -> list[str]:
    """Drives plugged in by USB now, to pick from (Windows): memory sticks, and
    external hard drives too, which Windows calls "fixed" like the one inside."""
    if sys.platform != "win32":
        return []
    import ctypes
    import subprocess
    found = {f"{letter}:\\" for letter in string.ascii_uppercase
             if ctypes.windll.kernel32.GetDriveTypeW(f"{letter}:\\") == 2}  # DRIVE_REMOVABLE
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "Get-Partition | Where-Object DriveLetter | Where-Object { (Get-Disk -Number $_.DiskNumber).BusType -eq 'USB' }"
             " | ForEach-Object { $_.DriveLetter }"],
            capture_output=True, text=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        found |= {f"{line.strip()}:\\" for line in out.stdout.splitlines() if len(line.strip()) == 1 and line.strip().isalpha()}
    except (OSError, subprocess.SubprocessError):
        pass  # the memory sticks still show
    return sorted(found)


def restore(day: Path, data: Path = DATA, private: Optional[str] = None) -> Path:
    """Puts a backup's files back into `data`, with the app closed. What was
    there moves to a "data-before-restore-…" folder next to it first, so a
    restore can itself be undone. Returns that folder. A locked day needs its
    private key; it's opened in a temporary folder first."""
    day = Path(day)
    if day.is_file():
        if not private:
            raise ValueError(f"{day.name} is locked: it needs the backup key.")
        with tempfile.TemporaryDirectory(prefix="budget-restore-") as tmp:
            zipped, opened = Path(tmp) / "backup.zip", Path(tmp) / "backup"
            backup_lock.unlock(day, zipped, private)
            with zipfile.ZipFile(zipped) as z:
                for member in z.namelist():  # a file made to look like a backup can't write outside its folder
                    if not (opened / member).resolve().is_relative_to(opened.resolve()):
                        raise ValueError(f"{day.name} holds a file outside the backup: {member}")
                z.extractall(opened)
            return _restore_folder(opened, data)
    return _restore_folder(day, data)


def _restore_folder(day: Path, data: Path) -> Path:
    manifest = json.loads((day / "manifest.json").read_text(encoding="utf-8"))
    for name in manifest["databases"]:
        _check_db(day / name)  # never put back a copy that doesn't open
    aside = data.parent / f"data-before-restore-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    if data.exists():
        data.rename(aside)
    data.mkdir()
    for item in day.iterdir():
        if item.name == "manifest.json":
            continue
        if item.is_dir():
            shutil.copytree(item, data / item.name)
        else:
            shutil.copy2(item, data / item.name)
    if (aside / "logs").is_dir():
        shutil.copytree(aside / "logs", data / "logs")
    # Keeps backing up to the same drive. From either layout: a backup made
    # before data/ had folders goes back loose, and paths.tidy() sorts it next start.
    state = STATE.relative_to(DATA)
    kept = next((k for k in (aside / state, aside / state.name) if k.is_file()), None)
    if kept:
        target = data / state if (data / "profiles").is_dir() else data / state.name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(kept, target)
    return aside


def _app_running(port: int = 8000) -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":
    args = sys.argv[1:]
    key_file = None
    if "--key-file" in args:
        at = args.index("--key-file")
        key_file = args[at + 1] if at + 1 < len(args) else None
        del args[at:at + 2]
    if len(args) != 2 or args[0] != "restore" or ("--key-file" in sys.argv and not key_file):
        print('Usage: python -m app.backup restore "<backup folder>\\YYYY-MM-DD"')
        print('       python -m app.backup restore "<backup folder>\\YYYY-MM-DD.age" [--key-file key.txt]')
        sys.exit(2)
    if _app_running():
        print("Close the app first (it's answering on port 8000): its databases can't be swapped while open.")
        sys.exit(1)
    source, key = Path(args[1]), None
    if source.is_file():
        if key_file:
            key = next((line for line in Path(key_file).read_text(encoding="utf-8").splitlines()
                        if line.strip().startswith("AGE-SECRET-KEY-")), "")
        else:
            import getpass
            key = getpass.getpass("Backup key (AGE-SECRET-KEY-1…, not shown as you paste): ")
    try:
        aside = restore(source, private=key)
    except ValueError as e:  # a wrong key, a locked file without one: said plainly, no trace
        print(e)
        sys.exit(1)
    print(f"Restored {args[1]}. What was there before is in {aside}")
    from app.security import credentials_crypto
    if credentials_crypto.plain_key() is None and credentials_crypto._locked_files():
        print(credentials_crypto.NOT_HERE)
