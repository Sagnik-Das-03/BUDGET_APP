"""Syncing profiles other than the open one. The regular sync only covers the
open profile; the others get a turn here every hour (sync_others), when someone
presses "Sync all", or when something was added to them from the phone. One at
a time, and tried again until it works, also after a restart."""
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

from app.core.errors import describe
from app.core import paths
from app.core.db import session_for
from app.phone_link.store import JsonFile
from app.repositories.app_settings import CREDENTIALS_PATH_KEY, SPREADSHEET_ID_KEY, AppSettingRepository
from app.repositories.sync import SyncRepository
from app.repositories.transactions import TransactionRepository
from app.sync import scheduler
from app.security.user_registry import registry
from app.security import keys

logger = logging.getLogger("budget_tracker.profile_sync")

RETRY_SECONDS = 60
_file = JsonFile(paths.PROFILES_TO_SYNC, {"due": []})
_lock = threading.RLock()
_wanted = threading.Event()
_worker: Optional[threading.Thread] = None
_state: dict[str, dict] = {}  # profile -> {"state", "error", "synced_at"}, since the app started
# state: queued | syncing | idle | error | off | reports_left (transactions synced, report tabs to come)


def _set_due(name: str, due: bool) -> None:
    with _lock:
        names = [n for n in _file.read()["due"] if n != name]
        _file.write({"due": names + ([name] if due else [])})


def _note(name: str, state: str, error: str = "", synced: bool = False) -> None:
    with _lock:
        before = _state.get(name, {})
        _state[name] = {"state": state, "error": error,
                        "synced_at": datetime.now(timezone.utc).isoformat() if synced else before.get("synced_at")}


def sync_soon(names: Iterable[str] = ()) -> None:
    """Without names: only what is left over from before."""
    global _worker
    with _lock:
        for name in names:
            _set_due(name, True)
            _note(name, "queued")
        if not _file.read()["due"]:
            return
        _wanted.set()
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, name="profile-sync", daemon=True)
            _worker.start()


def _work() -> None:
    global _worker
    while True:
        _wanted.clear()
        with _lock:
            due = _file.read()["due"]
            if not due:
                _worker = None
                return
        failed = False
        for name in due:
            # Off the list first, so a change made meanwhile puts it back.
            _set_due(name, False)
            if scheduler.is_off(name):
                _note(name, "off")  # switched off: it goes once it's back on
                continue
            _note(name, "syncing")
            try:
                error = scheduler.sync_profile(name)
            except scheduler.SyncBusy:
                # Busy with another write: it stays in line, no error shown.
                logger.warning("Sync of %s skipped this turn: the database is busy", name)
                _set_due(name, True)
                _note(name, "queued")
                failed = True
                continue
            except Exception as e:
                logger.exception("Couldn't sync %s", name)
                error = describe(e)
            if error is None:
                _note(name, "idle", synced=True)
            else:
                _set_due(name, True)
                # "": its transactions went both ways; only the report tabs are left.
                _note(name, "error" if error else "reports_left", error, synced=not error)
                failed = True
        if failed:
            _wanted.wait(RETRY_SECONDS)


def _sheet(user: dict) -> Optional[str]:
    """The profile's Sheet, if it is set up to sync (a Sheet and a usable key)."""
    with session_for(user["db_file"]) as session:
        settings = AppSettingRepository(session)
        spreadsheet_id = settings.get(SPREADSHEET_ID_KEY) or user.get("spreadsheet_id")
        usable = spreadsheet_id and scheduler.usable_key(settings.get(CREDENTIALS_PATH_KEY))
        return spreadsheet_id if usable and scheduler.syncs(user["username"], spreadsheet_id) else None


def sync_others() -> None:
    """On the hourly schedule: every other profile that has its own Sheet, so
    one that nobody opens still pulls what changed in its Sheet. The open
    profile has its own job."""
    open_profile = registry.stored_active()
    names = []
    for user in registry.list_users():
        if user["username"] == open_profile:
            continue
        try:
            if _sheet(user) and not scheduler.is_off(user["username"]):
                names.append(user["username"])
        except Exception:
            logger.exception("Couldn't read %s's sync settings", user["username"])
    sync_soon(names)


def _whose(path: Optional[str], account: Optional[str], role: str) -> Optional[str]:
    if not path or not Path(path).is_file():
        return None
    return "account" if account and path == keys.account_key(account, role) else "own"


def status(profiles: list[dict]) -> list[dict]:
    """For registry entries: where each one's sync is."""
    open_profile, out = registry.stored_active(), []  # the one the scheduled sync covers
    for user in profiles:
        name = user["username"]
        with session_for(user["db_file"]) as session:
            settings = AppSettingRepository(session)
            spreadsheet_id = settings.get(SPREADSHEET_ID_KEY) or user.get("spreadsheet_id")
            configured = bool(spreadsheet_id and scheduler.usable_key(settings.get(CREDENTIALS_PATH_KEY))) \
                and scheduler.syncs(name, spreadsheet_id)
            waiting = TransactionRepository(session).count_waiting()[0]
            # Whose writer and reader it uses: the account's, its own, or none.
            used = {role: _whose(settings.get(setting), user.get("account"), role) for role, setting in keys.ROLES.items()}
            before = SyncRepository(session).transactions_synced_at(spreadsheet_id) if spreadsheet_id else None
        with _lock:
            row = dict(_state.get(name) or {"state": "idle", "error": "", "synced_at": None})
        if name == open_profile:
            live = scheduler.get_status()
            # Its transactions are done long before its report tabs are.
            row = {"state": {"syncing": "syncing", "error": "error", "rate_limited": "error"}.get(live["state"], "idle"),
                   "error": live["last_error"] or "", "synced_at": live["transactions_synced_at"]}
            if row["state"] == "syncing" and any(s["key"] == "push" and s["state"] == "done" for s in live["steps"]):
                row["state"] = "idle"
        row["synced_at"] = before or row["synced_at"]  # also known after a restart
        if not configured:
            row["state"] = "not_configured"
        elif scheduler.is_off(name):
            row["state"] = "off"
        out.append({"name": name, "waiting": waiting, "spreadsheet_id": spreadsheet_id if configured else None,
                    "keys": used, "google": registry.google_way(user["account"]) if user.get("account") else "key", **row})
    return out


def sync_all(profiles: list[dict]) -> None:
    open_profile = registry.stored_active()
    due = [p["name"] for p in status(profiles) if p["state"] not in ("not_configured", "off")]
    sync_soon(n for n in due if n != open_profile)
    if open_profile in due:
        scheduler.run_soon()


def with_changes_waiting() -> list[str]:
    """The profiles other than the open one that have changes not sent to
    their Sheet yet, and a Sheet to send them to."""
    open_profile, names = registry.stored_active(), []
    for user in registry.list_users():
        if user["username"] == open_profile or scheduler.is_off(user["username"]):
            continue
        try:
            with session_for(user["db_file"]) as session:
                waiting = TransactionRepository(session).count_waiting()[0]
            if waiting and _sheet(user):
                names.append(user["username"])
        except Exception:
            logger.exception("Couldn't read %s's changes", user["username"])
    return names


def with_a_sheet() -> list[str]:
    """The profiles other than the open one that sync with a Sheet: closing
    pulls and sends each of them."""
    open_profile, names = registry.stored_active(), []
    for user in registry.list_users():
        if user["username"] == open_profile or scheduler.is_off(user["username"]):
            continue
        try:
            if _sheet(user):
                names.append(user["username"])
        except Exception:
            logger.exception("Couldn't read %s's Sheet setting", user["username"])
    return names


STARTUP_DELAY_SECONDS = 20  # the open profile's first sync goes first


def sync_waiting_at_start() -> None:
    """At startup: the other profiles with changes not sent yet go right
    after the open one, instead of on the hourly round."""
    def later():
        names = with_changes_waiting()
        if names:
            logger.info("Changes waiting in %s: syncing them now", ", ".join(names))
            sync_soon(names)
    timer = threading.Timer(STARTUP_DELAY_SECONDS, later)
    timer.daemon = True
    timer.start()


def _conflicts(name: Optional[str]) -> int:
    """Rows changed both here and in the Sheet, kept for the Conflicts page."""
    user = registry.get_user(name) if name else None
    if not user:
        return 0
    try:
        with session_for(user["db_file"]) as session:
            return TransactionRepository(session).count_waiting()[1]
    except Exception:
        logger.exception("Couldn't count %s's conflicts", name)
        return 0


# Closing for an update or a removal: the setup waits about two and a half
# minutes (core/launcher.py CLOSE_WITHIN), and a sync already running is only
# waited for this long, so the open profile's own sync still fits.
QUICK_WAIT_SECONDS = 30


def sync_before_closing(wait: float = 120, others: bool = True) -> dict:
    """Closing the app: the open profile, then every other one with changes
    not sent yet, each pulled and sent as in any sync. A row changed both here
    and in the Sheet is kept as a conflict for the Conflicts page, and closing
    goes on. The report tabs are made at the next start. Waits up to `wait`
    seconds for a sync already running.

    `others=False` (an update or removal closing it): the open profile only,
    waiting at most QUICK_WAIT_SECONDS. Each profile takes up to a minute with
    Google, so all of them took longer than the setup waits, and the update
    failed. The others' changes stay in their own database and go out after
    the next start (sync_waiting_at_start)."""
    scheduler.closing()
    summary = scheduler.run_once(wait=wait if others else min(wait, QUICK_WAIT_SECONDS))
    done = {"open": summary, "others": {}, "profiles": []}  # profiles: each one tried, and its error or ""
    if not summary.get("off") and scheduler.get_status()["state"] != "not_configured":
        error = summary.get("error") or "; ".join(summary.get("errors") or []) \
            or ("The sync already running didn't finish in time." if summary.get("queued") else "")
        open_profile = registry.stored_active()
        done["profiles"].append({"name": open_profile, "error": error, "conflicts": _conflicts(open_profile)})
    for name in with_a_sheet() if others else []:
        _note(name, "syncing")
        try:
            error = scheduler.sync_profile(name)
        except Exception as e:
            logger.exception("Couldn't sync %s before closing", name)
            error = describe(e)
        done["others"][name] = "sent" if not error else error  # "" = sent, report tabs left for later
        done["profiles"].append({"name": name, "error": error or "", "conflicts": _conflicts(name)})
        _note(name, "error" if error else "idle", error or "", synced=not error)
        _set_due(name, bool(error))
    return done
