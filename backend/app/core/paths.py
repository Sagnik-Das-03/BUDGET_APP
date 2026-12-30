"""Every file the app keeps in its data folder, named in one place.

    data/
      profiles/   one SQLite database per profile
      state/      the profile list, backup settings and the app's other small files
      keys/       secrets: the key that locks Google keys, the login secret, the phone link
      run/        only while the app runs: which process is which, "stop on purpose"
      logs/       one file a day

Until a version from 2026-12 everything sat loose in data/. The first time
anything here is imported on such a folder, tidy() moves the files into place:
renames on the same drive, nothing copied or rewritten. If one can't move
(a file still open somewhere), the ones already moved go back, this run keeps
the old places, and the next start tries again. So a half-moved folder never
stays, and nothing finds an empty place where its file should be.
"""
import logging
import os
from pathlib import Path

from app.core.config import BASE_DIR

logger = logging.getLogger("budget_tracker.paths")

DATA = BASE_DIR / "data"

# Where each file goes, from where it was. A pattern is matched in the old
# place only (data/ itself); the folders already in data/ move whole.
_STATE = ("users_registry.yaml", "users_registry.yaml.*", "users_registry.json", "users_registry.json.*",
          "backup.json", "page_visits.json", "timings.json", "ai_tasks.json", "profiles_to_sync.json",
          "phone_inbox.json", "phone_queue.json", "phone_queue_skipped.json", "queue_files")
_KEYS = (".credentials_key", ".account_session_secret", ".ended_logins.json", ".phone_link", ".phone_link_host",
         "credentials")
_PROFILES = ("*.db", "*.db-wal", "*.db-shm", "*.db-journal")
# run/ files are left where they are: an older keeper may still be using them (app/core/keeper.py).


def _moves(data: Path) -> list[tuple[Path, Path]]:
    out = []
    for folder, patterns in (("state", _STATE), ("keys", _KEYS), ("profiles", _PROFILES)):
        for pattern in patterns:
            for old in sorted(data.glob(pattern)):
                if old.parent == data:
                    out.append((old, data / folder / old.name))
    return out


def _app_answers() -> bool:
    """A copy of the app already runs on this data folder's port."""
    import urllib.request
    from app.core.config import settings
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{settings.app_port}/health", timeout=0.5):
            return True
    except OSError:
        return False


def tidy(data: Path = DATA, app_answers=None) -> bool:
    """Moves an old, loose data folder into its folders. True when the folder is
    in the new layout afterwards (or there was nothing to move).

    Never while the app runs: every process that imports this tidies (the
    launcher, the keeper, the server), and a server that started on the old
    places keeps using them. Moving the files under it left it with no
    account list (v1.68's first start after copy_data_out.py). Then this run
    keeps the old places too, and the next start of the app moves them."""
    moves = _moves(data) if data.is_dir() else []
    if not moves:
        return True
    if (app_answers or (_app_answers if data == DATA else (lambda: False)))():
        logger.info("Data folder: the app is running on the old layout; it's tidied when it starts next")
        return False
    clash = [new for _, new in moves if new.exists()]
    if clash:
        # Both an old and a new copy: neither is overwritten, and someone should look.
        logger.error("Data folder: %s is in both the old and the new place; nothing was moved", clash[0].name)
        return False
    done: list[tuple[Path, Path]] = []
    try:
        for old, new in moves:
            new.parent.mkdir(parents=True, exist_ok=True)
            os.replace(old, new)
            done.append((old, new))
    except OSError as e:
        for old, new in reversed(done):
            try:
                os.replace(new, old)
            except OSError:
                logger.exception("Data folder: couldn't put %s back", old.name)
        logger.warning("Data folder: couldn't tidy it (%s); the old places are used and it's tried again next start", e)
        return False
    logger.info("Data folder: moved %d files into profiles/, state/ and keys/", len(done))
    return True


NEW = tidy()
_profiles, _state, _keys = (DATA / "profiles", DATA / "state", DATA / "keys") if NEW else (DATA, DATA, DATA)

PROFILES = _profiles
STATE = _state
KEYS = _keys
RUN = DATA / "run"
LOGS = DATA / "logs"

REGISTRY = STATE / "users_registry.yaml"
REGISTRY_JSON = STATE / "users_registry.json"  # the old format, read once (app/security/user_registry.py)
BACKUP_STATE = STATE / "backup.json"
PAGE_VISITS = STATE / "page_visits.json"
TIMINGS = STATE / "timings.json"
AI_TASKS = STATE / "ai_tasks.json"
PROFILES_TO_SYNC = STATE / "profiles_to_sync.json"
PHONE_INBOX = STATE / "phone_inbox.json"
PHONE_QUEUE = STATE / "phone_queue.json"
PHONE_QUEUE_SKIPPED = STATE / "phone_queue_skipped.json"
PHONE_WORDS = STATE / "phone_words.json"
PHONE_ERRORS = STATE / "phone_errors.json"  # what failed on each linked phone (app/phone_link/errors.py)
# The phone: bills due soon, for its morning reminder (app/dashboard/upcoming.py, BillReminder.kt).
BILLS_DUE = STATE / "bills_due.json"
QUEUE_FILES = STATE / "queue_files"

CREDENTIALS_KEY = KEYS / ".credentials_key"
CREDENTIALS = KEYS / "credentials"
SESSION_SECRET = KEYS / ".account_session_secret"
ENDED_LOGINS = KEYS / ".ended_logins.json"
PHONE_LINK = KEYS / ".phone_link"
PHONE_LINK_HOST = KEYS / ".phone_link_host"

# Each in run/, and where an older version kept it: both are read and written
# while a keeper started before the update may still be running.
STOP = (RUN / ".stop_app", DATA / ".stop_app")
KEEPER_PID = (RUN / ".keeper_pid", DATA / ".keeper_pid")
APP_PID = (RUN / ".app_pid", DATA / ".app_pid")


def read_pid(places: tuple[Path, ...]) -> list[int]:
    """The process ids written in any of `places`, the new one first."""
    out = []
    for place in places:
        try:
            out.append(int(place.read_text()))
        except (OSError, ValueError):
            pass
    return out


def write_here(places: tuple[Path, ...], text: str) -> None:
    """Into the new place (the first): what this version writes."""
    places[0].parent.mkdir(parents=True, exist_ok=True)
    places[0].write_text(text)
