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
(only app.core.config is loaded, so no database is open while it moves them)."""
import json
import logging
import shutil
import sqlite3
import string
import sys
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Optional

from app.core.config import BASE_DIR

logger = logging.getLogger("budget_tracker.backup")

DATA = BASE_DIR / "data"
STATE = DATA / "backup.json"
SUBFOLDER = "BudgetTracker backups"
KEEP = 14
LOG_KEEP = 60  # entries in the Admin page's log
EVERY_SECONDS = 3600
SKIP = {"logs", "backup.json"}  # logs are big and rebuilt; the state says where backups go, not what's in them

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


def _days(root: Path) -> list[Path]:
    """The day folders in a backup folder, newest first."""
    if not root.is_dir():
        return []
    out = []
    for p in root.iterdir():
        try:
            date.fromisoformat(p.name)
        except ValueError:
            continue
        if p.is_dir():
            out.append(p)
    return sorted(out, key=lambda p: p.name, reverse=True)


def status() -> dict:
    state = _read()
    folder = state.get("folder")
    root = Path(folder) / SUBFOLDER if folder else None
    last_day = state.get("last_day")
    return {
        "folder": folder,
        "drive_found": bool(folder and Path(folder).is_dir()),
        "last_at": state.get("last_at"),
        "last_error": state.get("last_error") or "",
        "days_since": (date.today() - date.fromisoformat(last_day)).days if last_day else None,
        "kept": [p.name for p in _days(root)] if root else [],
        "keep": KEEP,
        "log": state.get("log", []),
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
    manifest = {"created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "databases": {}, "files": []}
    for item in sorted(DATA.iterdir()):
        if item.name in SKIP or item.suffix == ".tmp":
            continue
        if item.suffix == ".db" and item.is_file():
            manifest["databases"][item.name] = _copy_db(item, target / item.name)
        elif item.is_dir():
            shutil.copytree(item, target / item.name)
            manifest["files"].append(item.name + "/")
        elif item.is_file() and not item.name.endswith(("-wal", "-shm", "-journal")):
            shutil.copy2(item, target / item.name)
            manifest["files"].append(item.name)
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def run(force: bool = False) -> dict:
    """Today's backup, unless it's done (or `force`). What happened, as status()."""
    with _lock:
        state = _read()
        folder = state.get("folder")
        if not folder or (not force and state.get("last_day") == _today()):
            return status()
        root = Path(folder) / SUBFOLDER
        try:
            if not Path(folder).is_dir():
                # Not an error: skipped, and looked at again in an hour.
                state["last_error"] = f"The backup drive isn't connected ({folder}). Skipped for now; it's tried again every hour."
                _log(state, "skipped", f"{folder} isn't connected")
                _write(state)
                return status()
            root.mkdir(exist_ok=True)
            final = root / _today()
            partial = root / f"{_today()}.partial"
            shutil.rmtree(partial, ignore_errors=True)
            partial.mkdir()
            _copy_all(partial)
            if final.exists():  # Back up now, a second time today
                shutil.rmtree(final)
            partial.rename(final)
            for old in _days(root)[KEEP:]:
                shutil.rmtree(old, ignore_errors=True)
            state.update(last_day=_today(), last_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                         last_error="")
            sizes = sum(f.stat().st_size for f in final.rglob("*") if f.is_file())
            _log(state, "ok", f"Backed up to {final} ({sizes / 1e6:.1f} MB)")
            logger.info("Backed up to %s", final)
        except Exception as e:
            logger.warning("Backup failed: %s", e)
            state["last_error"] = str(e)
            _log(state, "failed", str(e))
        _write(state)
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


def restore(day: Path, data: Path = DATA) -> Path:
    """Puts a backup's files back into `data`, with the app closed. What was
    there moves to a "data-before-restore-…" folder next to it first, so a
    restore can itself be undone. Returns that folder."""
    day = Path(day)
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
    if (aside / STATE.name).is_file():  # keeps backing up to the same drive
        shutil.copy2(aside / STATE.name, data / STATE.name)
    return aside


def _app_running(port: int = 8000) -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "restore":
        print('Usage: python -m app.backup restore "<backup folder>\\YYYY-MM-DD"')
        sys.exit(2)
    if _app_running():
        print("Close the app first (it's answering on port 8000): its databases can't be swapped while open.")
        sys.exit(1)
    aside = restore(Path(sys.argv[2]))
    print(f"Restored {sys.argv[2]}. What was there before is in {aside}")
