"""Updates of the installed Windows app from GitHub Releases, as the phone app
does (android/.../Updater.kt). It looks for a newer BudgetTracker-Setup.exe,
downloads it when asked, checks it is the file GitHub has, and runs it. The
setup closes this app (its unsent changes go first), replaces it and starts it
again. A folder set up from the code isn't touched: git updates that one.

The only thing sent is the question itself. CHECK_FOR_UPDATES=false in .env
stops it."""
import hashlib
import json
import logging
import re
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from typing import NamedTuple, Optional
from urllib.parse import urlsplit

from app.core.config import BASE_DIR, settings

logger = logging.getLogger("budget_tracker.updater")

INSTALLED = Path(__file__).resolve().parents[3] / "installed.txt"  # its first line is the version
SETUP = "BudgetTracker-Setup.exe"
FOLDER = BASE_DIR / "update"  # not in data/: the daily backup copies that (backup.py)
CHECK_EVERY = 6 * 60 * 60
TRY_AGAIN = 15 * 60  # after GitHub couldn't be reached
MAX_BYTES = 500_000_000


class Release(NamedTuple):
    version: str
    url: str
    size: int
    sha256: str


_lock = threading.Lock()
_found: Optional[Release] = None
_look_again = 0.0
_last_look = -CHECK_EVERY  # when GitHub was last asked
_state = {"step": "idle", "progress": 0.0, "error": None}  # idle | downloading | installing | failed


def installed_version() -> str:
    """Empty when this isn't an installed copy."""
    try:
        first = INSTALLED.read_text(encoding="utf-8").splitlines()[0].strip()
    except (OSError, IndexError):
        return ""
    return first if number(first) else ""


def number(version: str) -> Optional[tuple[int, ...]]:
    """"v1.60" and "v1.59+3" (three commits after v1.59), to compare."""
    m = re.fullmatch(r"v?(\d+(?:\.\d+)*)(?:\+(\d+))?", version.strip())
    if not m:
        return None
    parts = [int(p) for p in m[1].split(".")]
    return (*parts, *[0] * (4 - len(parts)), int(m[2] or 0))


def _open(url: str, timeout: float):
    where = urlsplit(url)
    if where.scheme != "https" and where.hostname != "127.0.0.1":  # the latter: tests
        raise ValueError("Updates come over https only.")
    return urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "BudgetTracker"}), timeout=timeout)


def newer(release: dict, than: str) -> Optional[Release]:
    """What GitHub says about its latest release, if there is a setup file in
    it that is newer and can be checked."""
    version = str(release.get("tag_name") or "")
    ours, theirs = number(than), number(version)
    if not ours or not theirs or theirs <= ours:
        return None
    for asset in release.get("assets") or []:
        digest = str(asset.get("digest") or "")
        if asset.get("name") == SETUP and re.fullmatch(r"sha256:[0-9a-f]{64}", digest) \
                and 0 < int(asset.get("size") or 0) <= MAX_BYTES:
            return Release(version, asset["browser_download_url"], int(asset["size"]), digest[7:])
    return None


def look() -> Optional[Release]:
    """The newer version, if any. Asks GitHub at most every few hours."""
    global _found, _look_again, _last_look
    with _lock:
        if time.monotonic() < _look_again:
            return _found
        _last_look = time.monotonic()
        try:
            with _open(settings.update_url, timeout=8) as answer:
                _found = newer(json.load(answer), installed_version())
            _look_again = time.monotonic() + CHECK_EVERY
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            logger.info("Couldn't look for an update: %s", e)
            _look_again = time.monotonic() + TRY_AGAIN
        return _found


CHECK_NOW_GAP = 60  # "Check for updates" clicked again within this: the last answer


def status(now: bool = False) -> dict:
    """`now`: "Check for updates" was clicked, so GitHub is asked again
    without waiting for the next look (but not more than once a minute: it
    answers only 60 questions an hour without signing in)."""
    current = installed_version()
    can_check = bool(current and settings.check_for_updates)
    if not can_check:
        return {"current": current, "latest": None, "can_check": False, **_state}
    global _look_again
    if now:
        with _lock:
            _look_again = min(_look_again, _last_look + CHECK_NOW_GAP)
    found = look()
    return {"current": current, "latest": found.version if found else None, "can_check": True, **_state}


def download(release: Release) -> Path:
    FOLDER.mkdir(parents=True, exist_ok=True)
    path, part = FOLDER / SETUP, FOLDER / f"{SETUP}.part"
    digest, done = hashlib.sha256(), 0
    with _open(release.url, timeout=30) as answer, open(part, "wb") as out:
        while chunk := answer.read(256 * 1024):
            done += len(chunk)
            if done > release.size:
                break
            digest.update(chunk)
            out.write(chunk)
            _state["progress"] = done / release.size
    if done != release.size or digest.hexdigest() != release.sha256:
        part.unlink(missing_ok=True)
        raise ValueError("The download didn't arrive whole. Try again.")
    part.replace(path)
    return path


def setup_command(path: Path) -> list[str]:
    """The setup's own log goes with the app's logs (logs/setup-<day>.log), so
    an update that went wrong can be looked into."""
    from app.core import keeper
    log = keeper.log_file("setup")
    log.parent.mkdir(parents=True, exist_ok=True)
    return [str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/REOPEN", f"/LOG={log}"]


def run_setup(path: Path) -> int:
    """Shows its own small progress window. It closes this app on the way, so
    this only comes back if it gave up before that."""
    return subprocess.Popen(setup_command(path), cwd=path.parent).wait()


def _work(release: Release) -> None:
    try:
        path = download(release)
        _state.update(step="installing")
        code = run_setup(path)
        if code:
            raise ValueError("The update didn't go through. Nothing was changed.")
        _state.update(step="idle")
    except Exception as e:
        logger.warning("Update to %s failed: %s", release.version, e)
        _state.update(step="failed", error=str(e) if isinstance(e, ValueError) else "The update couldn't be downloaded.")


def install() -> bool:
    """False if there is nothing to install."""
    release = look() if installed_version() and settings.check_for_updates else None
    if not release:
        return False
    with _lock:
        if _state["step"] in ("downloading", "installing"):
            return True
        _state.update(step="downloading", progress=0.0, error=None)
    threading.Thread(target=_work, args=(release,), daemon=True).start()
    return True


def tidy() -> None:
    """At the start: the setup file that brought this version isn't needed."""
    for path in FOLDER.glob(f"{SETUP}*"):
        try:
            path.unlink()
        except OSError:  # still finishing: next time
            pass
