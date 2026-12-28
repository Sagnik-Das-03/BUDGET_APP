"""Copies the data of the app run from this code folder to where the
installed app keeps its own (%LOCALAPPDATA%\\BudgetTracker), so the money data
can live outside the code. Then, with --install, installs the app from the
newest GitHub release; it opens that data.

    py scripts/copy_data_out.py             copy, check every file, say what was copied
    py scripts/copy_data_out.py --install   the same, then install and open the app

Only copies: nothing in this code folder is changed or deleted (remove
backend\\data, backend\\.env and backend\\models yourself once the installed app
shows everything). Refuses while either copy of the app runs, and if the
installed app's folder already holds data: it never writes over anything.

What goes: backend\\data (databases copied with SQLite's own backup, then
checked), backend\\.env (with APP_PORT and APP_HOST turned off, so the
installed app keeps its own port), backend\\models (the model files, not their
caches, which are made again)."""
import argparse
import hashlib
import os
import shutil
import sqlite3
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
VENV_PYTHON = BACKEND / ".venv" / "Scripts" / "python.exe"  # --install needs the app's own packages
PORTS = (8000, 8100)  # a copy run from the code, the installed one
OFF_IN_ENV = ("APP_PORT", "APP_HOST")
CACHE_MARKS = (".xnnpack_cache", "_mldrift_", ".part", ".tmp")


class Refused(SystemExit):
    pass


def target_home() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if not local:
        raise Refused("No LOCALAPPDATA: this is for Windows.")
    return Path(local) / "BudgetTracker"  # where the installed app looks (app/core/config.py base_dir)


def running() -> list[int]:
    found = []
    for port in PORTS:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2):
                found.append(port)
        except OSError:
            pass
    return found


def _sha(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _copy_db(source: Path, target: Path) -> None:
    """SQLite's own copy (whole even if something has it open), then checked."""
    src = sqlite3.connect(f"file:{source}?mode=ro", uri=True)
    dst = sqlite3.connect(target)
    try:
        src.backup(dst)
    finally:
        src.close()
        dst.close()
    check = sqlite3.connect(f"file:{target}?mode=ro", uri=True)
    try:
        if check.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise Refused(f"The copy of {source.name} didn't check out: nothing was put in place.")
    finally:
        check.close()


def copy_tree(source: Path, target: Path, skip=lambda p: False) -> int:
    """Every file, each checked against the original; the number of files."""
    count = 0
    for item in sorted(source.rglob("*")):
        rel = item.relative_to(source)
        if skip(item) or item.name.endswith(("-wal", "-shm", "-journal")):
            continue
        out = target / rel
        if item.is_dir():
            out.mkdir(parents=True, exist_ok=True)
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        if item.suffix == ".db":
            _copy_db(item, out)
        else:
            shutil.copy2(item, out)
            if _sha(out) != _sha(item):
                raise Refused(f"The copy of {rel} didn't match: nothing was put in place.")
        count += 1
    return count


def env_text(text: str) -> str:
    lines = []
    for line in text.splitlines():
        name = line.split("=", 1)[0].strip()
        lines.append(f"# {line}  (turned off by copy_data_out.py: the installed app has its own)"
                     if name in OFF_IN_ENV and "=" in line and not line.lstrip().startswith("#") else line)
    return "\n".join(lines) + "\n"


def copy_out(backend: Path, home: Path) -> dict:
    """Into a folder beside `home` first, put in place only once all of it is copied and checked."""
    data = backend / "data"
    if not data.is_dir() or not any(data.iterdir()):
        raise Refused(f"Nothing to copy: {data} is empty.")
    if home.exists() and any(home.iterdir()):
        raise Refused(f"{home} already holds files: nothing was copied (it never writes over anything).")
    home.parent.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="BudgetTracker-copying-", dir=home.parent))
    try:
        done = {"data": copy_tree(data, work / "data", skip=lambda p: "logs" in p.relative_to(data).parts[:1]
                                   or "run" in p.relative_to(data).parts[:1])}
        if (backend / ".env").is_file():
            (work / ".env").write_text(env_text((backend / ".env").read_text(encoding="utf-8")), encoding="utf-8")
            done[".env"] = 1
        if (backend / "models").is_dir():
            done["models"] = copy_tree(backend / "models", work / "models",
                                       skip=lambda p: any(mark in p.name for mark in CACHE_MARKS))
        if home.exists():
            home.rmdir()  # empty, checked above
        work.replace(home)
    except BaseException:
        shutil.rmtree(work, ignore_errors=True)  # only the half-made copy, never the original
        raise
    return done


def install() -> None:
    sys.path.insert(0, str(BACKEND))
    os.environ["BUDGET_TRACKER_HOME"] = tempfile.mkdtemp(prefix="bt-installer-")  # the download goes there
    import json
    from app.core import updater
    with urllib.request.urlopen(updater.settings.update_url, timeout=15) as answer:
        release = updater.newer(json.load(answer), "0")
    if not release:
        raise Refused("The newest GitHub release has no Windows setup.")
    print(f"Downloading Budget Tracker {release.version} and checking it is the file GitHub has...")
    path = updater.download(release)
    print("Installing (a small progress window), then opening it...")
    if updater.run_setup(path):  # /REOPEN: it starts the app once installed
        raise Refused("The setup didn't finish. Your copied data is in place: run it again with --install (it isn't copied twice).")
    print("Installed and starting: http://127.0.0.1:8100 (Start menu: Budget Tracker).")


def in_venv(python: Path = VENV_PYTHON) -> bool:
    return python.exists() and Path(sys.executable).resolve() == python.resolve()


def rerun_in_venv(argv: list[str], python: Path = VENV_PYTHON) -> int:
    """Started with another Python (py, python): runs again with the code
    folder's own, which has the packages the install step needs."""
    import subprocess
    if not python.exists():
        raise Refused(f"No {python}: set the code folder up first (README), or run it with that Python.")
    return subprocess.run([str(python), str(Path(__file__).resolve()), *argv]).returncode


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install", action="store_true", help="then install the app from the newest GitHub release")
    args = parser.parse_args(argv)
    if args.install and not in_venv():
        return rerun_in_venv(list(sys.argv[1:] if argv is None else argv))
    if os.environ.get("BUDGET_TRACKER_HOME"):
        raise Refused("BUDGET_TRACKER_HOME is set: this copies the code folder's own data only. Unset it first.")
    if ports := running():
        raise Refused(f"Close the app first (it answers on port {', '.join(map(str, ports))}).")
    home = target_home()
    if args.install and home.exists() and any(home.iterdir()):
        print(f"{home} already holds data (copied before, or the installed app's own): not copied again.")
    else:
        done = copy_out(BACKEND, home)
        print(f"Copied to {home}:")
        for name, count in done.items():
            print(f"  {name}: {count} file(s), each checked")
        print(f"Nothing in {BACKEND} was changed.")
    if args.install:
        install()
    return 0


if __name__ == "__main__":
    sys.exit(main())
