"""Background sync loop (spec section 18) - runs inside the same process as the web
UI, so a single `run.bat` gives you both. Exposes a small in-memory status object the
UI polls (spec section 19) and a manual trigger_now() for the "Sync Now" button/CLI."""
import logging
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

from apscheduler.schedulers.background import BackgroundScheduler

from app.core.errors import ShownError, db_busy, describe
from app.core import db, timings
from app.core.config import settings
from app.core.db import session_for, session_scope
from app.repositories.app_settings import (
    CREDENTIALS_PATH_KEY, PERIOD_TAB_SORT_DIRECTION_KEY, SHEET_SORT_DIRECTION_KEY, SPREADSHEET_ID_KEY,
    SYNC_INTERVAL_KEY, AppSettingRepository,
)
from app.repositories.categories import CategoryRepository
from app.repositories.accounts import AccountRepository
from app.repositories.transactions import TransactionRepository
from app.sheets.adapter import GoogleSheetsService, limit_wait_seconds
from app.sync import periods as periods_mod
from app.sync.engine import REPORTS_PAUSED, STEPS, compact_and_sort, run_sync_cycle
from app.security.user_registry import registry
from typing import Callable, Optional

MIN_INTERVAL_SECONDS = 15  # floor to avoid hammering the Sheets API from the UI
# The profiles that aren't open: each one's Sheet every hour, one after another
# (app/sync/profiles.py), whatever the open profile's own interval is.
OTHERS_EVERY_SECONDS = 3600
# After a change in the open profile, its next sync comes this soon, so a
# few changes in a row go together and none waits for the interval.
CHANGE_DELAY_SECONDS = 30
BUSY_RETRY_SECONDS = 20  # the database was busy with another write: the next try
# Where a change reaches the Sheet: the Transactions tab, or the Config tab
# the phone reads (categories, budgets, colours, accounts...). Logging in,
# syncing, backups, the AI and saved views don't.
_CHANGES_SHEET = ("/api/transactions", "/api/categories", "/api/category_groups", "/api/budgets", "/api/accounts",
                  "/api/balances", "/api/appearance", "/api/kpis", "/api/savings_goal", "/api/transfers",
                  "/api/conflicts", "/api/imports", "/api/phone_queue", "/api/recurring")


def changes_sheet(method: str, path: str) -> bool:
    return method not in ("GET", "HEAD", "OPTIONS") and any(path == p or path.startswith(p + "/") for p in _CHANGES_SHEET)

logger = logging.getLogger("budget_tracker.scheduler")

# Two separate locks, deliberately: _sync_lock guards "only one sync cycle at a
# time" and is held for the whole duration of run_once(); _status_lock guards only
# the tiny _status dict and is never held for longer than a dict read/update. A
# single shared lock here would deadlock - run_once() holds it for the sync, then
# calls _set_status() from the same thread, which would try to reacquire the same
# (non-reentrant) lock and block forever. That was a real bug that shipped and hung
# every sync-now call; keep these separate.
_sync_lock = threading.Lock()
_status_lock = threading.Lock()
# The open profile's sync was turned away by another sync (another profile's,
# or its own already running): it runs again as soon as that one is done.
_open_profile_waiting = threading.Event()
# The app is closing: every sync sends its transactions and leaves the report
# tabs for the next start.
_closing = threading.Event()
# Someone asked for the open profile's sync (Sync now, a change just made,
# Sync all): it may interrupt another profile's report tabs. Its routine
# round with nothing to send never does, or a big Sheet's report tabs in
# another profile would start over every interval and never finish.
_asked = threading.Event()
_NEVER_SYNCED = {
    "state": "not_configured",  # not_configured | idle | syncing | error | rate_limited
    "started_at": None,             # of the cycle running now, or the last one
    "transactions_synced_at": None, # both ways done; the rest of a cycle can take minutes more
    "last_synced_at": None,         # when the last whole cycle ended
    "steps": [],                    # [{"key", "state", ...details}] of that same cycle, see engine.STEPS
    "last_summary": None,
    "last_error": None,
}
_status = dict(_NEVER_SYNCED)
# Goes up whenever the profile, spreadsheet or key changes. A cycle that began
# before that keeps running, but what it reports is about the old one.
_generation = 0
_settings_engine = None  # the database the cached settings below were read from
_scheduler: Optional[BackgroundScheduler] = None
_current_interval: int = settings.sync_interval_seconds  # overridden from DB (if set) in start()
_current_sort_descending: bool = True  # overridden from DB (if set) in start()
_current_tab_sort_descending: bool = True  # overridden from DB (if set) in start()
# The ACTIVE USER's own spreadsheet id - never a shared/global fallback. Kept
# as a cache (like the settings above) refreshed by _load_settings_for_active_user(),
# which runs both at startup and every time the active user changes, so
# switching profiles can never leave one user's sync pointed at another
# user's real Google Sheet using stale, previously-loaded settings.
_current_spreadsheet_id: str = ""
# The ACTIVE USER's own uploaded service account key path, if they have one -
# same refresh discipline as the spreadsheet id above. Empty means no key:
# there is no default one (see app/security/keys.py).
_current_credentials_path: str = ""


def get_status() -> dict:
    with _status_lock:
        out = dict(_status, steps=[dict(s) for s in _status["steps"]])
    out["google_wait_seconds"] = limit_wait_seconds() if out["state"] == "syncing" else 0
    return out


def _set_status(generation: Optional[int] = None, **kwargs) -> None:
    with _status_lock:
        if generation is None or generation == _generation:
            _status.update(kwargs)


def _start_fresh_status() -> None:
    global _generation
    with _status_lock:
        _generation += 1
        _status.update(
            _NEVER_SYNCED, state="idle" if (is_credentials_configured() and _current_spreadsheet_id) else "not_configured")


def _report_step(generation: int, key: str, state: str, details: dict) -> None:
    with _status_lock:
        if generation != _generation:
            return
        _status["steps"] = [dict(details, key=key, state=state) if s["key"] == key else s for s in _status["steps"]]
        if key == "push" and state == "done":
            _status["transactions_synced_at"] = _now()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# googleapiclient's HttpError has no separate __str__ - it's an alias for
# __repr__, which always embeds the literal status code right after
# "HttpError " (see its source), so this substring is a stable way to
# recognize one from the already-stringified text summary["errors"]/
# last_error carry, without needing the original exception object (each
# sync phase in app/sync/engine.py's run_sync_cycle already converts its
# exception to a string before appending it, including the plain Exception
# path run_once() itself falls into below). "Quota exceeded"/
# "rateLimitExceeded" catch the same thing surfacing from a different
# Google API error shape than HttpError's own.
_RATE_LIMIT_MARKERS = ("HttpError 429", "rateLimitExceeded", "Quota exceeded", "RESOURCE_EXHAUSTED")


def _is_rate_limited(text: str) -> bool:
    return any(marker.lower() in text.lower() for marker in _RATE_LIMIT_MARKERS)


def open_here() -> bool:
    """Whether whoever asks works in the profile open on this computer: the
    one the cached settings above and the scheduled sync are for. A browser
    tab or another device in another profile has its settings in its own
    database, and must never change these: they would point the open
    profile's sync at another profile's Sheet."""
    return registry.get_active() == registry.stored_active()


def _settings() -> dict:
    """The asking profile's sync settings: the cache for the open one, its
    own database for any other."""
    if open_here():
        return {"interval": _current_interval, "sort": _current_sort_descending, "tab_sort": _current_tab_sort_descending,
                "spreadsheet_id": _current_spreadsheet_id, "credentials_path": _current_credentials_path}
    with session_scope() as session:
        repo = AppSettingRepository(session)
        interval, sheet = repo.get(SYNC_INTERVAL_KEY), repo.get(SPREADSHEET_ID_KEY)
        sort, tab_sort = repo.get(SHEET_SORT_DIRECTION_KEY), repo.get(PERIOD_TAB_SORT_DIRECTION_KEY)
        key = repo.get(CREDENTIALS_PATH_KEY)
    user = registry.get_user(registry.get_active() or "") or {}
    return {"interval": max(int(interval), MIN_INTERVAL_SECONDS) if interval else settings.sync_interval_seconds,
            "sort": sort != "asc", "tab_sort": tab_sort != "asc",
            "spreadsheet_id": sheet or user.get("spreadsheet_id") or "", "credentials_path": key or ""}


def own_key_path() -> Optional[str]:
    """The active user's own key file, if they've uploaded one."""
    return usable_key(_settings()["credentials_path"])


def usable_key(own: Optional[str]) -> Optional[str]:
    """A profile's own key, if its file is there. There is no default key."""
    return own if own and Path(own).exists() else None


def has_own_credentials() -> bool:
    return bool(_settings()["credentials_path"])


def is_credentials_configured() -> bool:
    return own_key_path() is not None


def _sheets_client() -> Optional[GoogleSheetsService]:
    path = own_key_path()
    if not path:
        return None
    return GoogleSheetsService(path)


SYNC_OFF_KEY = "sync_off"  # in a profile's own database: "1" while its sync is switched off


def is_off(username: Optional[str] = None) -> bool:
    """Whether that profile's sync is switched off (set_off); by default the
    asking one. Nothing syncs it then: not the timer, not Sync now, not the
    hourly round of other profiles, not the last sync on closing. Its changes
    wait here and go when it's switched back on."""
    if username is None:
        with session_scope() as session:
            return AppSettingRepository(session).get(SYNC_OFF_KEY) == "1"
    db_file = registry.get_db_file(username)
    if not db_file:
        return False
    with session_for(db_file) as session:
        return AppSettingRepository(session).get(SYNC_OFF_KEY) == "1"


def set_off(off: bool) -> None:
    """Switches the asking profile's sync off or on. A round already running
    finishes first: stopped halfway, a Sheet being tidied could be left half
    rewritten."""
    with session_scope() as session:
        repo = AppSettingRepository(session)
        repo.set(SYNC_OFF_KEY, "1") if off else repo.clear(SYNC_OFF_KEY)
    if not open_here():
        return
    if off:
        if not _sync_lock.locked():
            _set_status(state="off")
    else:
        _set_status(state="idle")
        run_soon()


def _has_changes_to_send() -> bool:
    try:
        with session_scope() as session:
            return TransactionRepository(session).count_waiting()[0] > 0
    except Exception:
        logger.warning("Couldn't count the changes waiting: syncing as if there were some", exc_info=True)
        return True


def run_once(wait: float = 0, asked: bool = False) -> dict:
    """Runs a single sync cycle synchronously and returns its summary. Safe to call
    from the scheduler, the CLI, or the 'Sync Now' API endpoint - only one runs at a
    time (guarded by _sync_lock) so concurrent triggers can't race each other.
    While another sync runs, this one is queued to follow it ({"queued": True}),
    or with `wait` (seconds) waits for its turn, as closing the app does."""
    if not is_credentials_configured() or not _current_spreadsheet_id:
        _set_status(state="not_configured")
        return {"error": "Google Sheets isn't configured for this user - set a Spreadsheet ID in Settings."}
    if is_off(registry.stored_active()):
        _set_status(state="off")
        return {"off": True}
    owner = sheet_owner(registry.stored_active(), _current_spreadsheet_id)
    if owner:
        _set_status(state="not_configured")
        return {"error": f"Not synced: this Sheet belongs to the profile {owner}. Set this profile's own Sheet in Settings."}

    urgent = bool(wait) or asked or _asked.is_set() or _has_changes_to_send()
    if urgent:
        _open_profile_waiting.set()  # another profile's sync makes way
    got = _sync_lock.acquire(timeout=wait) if wait else _sync_lock.acquire(blocking=False)
    if not got:
        # Urgent: runs as soon as the sync now running is done. Else at the next round.
        return {"queued": True}
    _open_profile_waiting.clear()
    _asked.clear()
    generation = _generation
    paused = busy = False
    try:
        _set_status(
            generation, state="syncing", started_at=_now(), last_error=None,
            steps=[{"key": key, "state": "waiting"} for key in STEPS],
        )
        sheets = _sheets_client()
        spreadsheet_id = _current_spreadsheet_id
        with session_scope() as session:
            # A profile switch changes the database first and these settings a
            # moment later; never pair one profile's data with another's Sheet.
            if session.get_bind() is not _settings_engine or generation != _generation:
                _set_status(generation, state="idle", steps=[])
                return {"error": "The profile is being switched - try again in a moment."}
            CategoryRepository(session).ensure_defaults()
            AccountRepository(session).ensure_default()
            with timings.timed("sync", registry.stored_active() or "") as watch:
                summary = run_sync_cycle(
                    session, sheets, spreadsheet_id,
                    sort_descending=_current_sort_descending, tab_sort_descending=_current_tab_sort_descending,
                    progress=lambda *step: _report_step(generation, *step),
                    give_way=_closing.is_set,
                )
                if summary.get("errors"):
                    watch.fail("; ".join(summary["errors"]))
        paused = summary.get("reports") == REPORTS_PAUSED
        busy = bool(summary.get("busy"))
        ok = not summary.get("errors")
        error_text = None if ok else "; ".join(summary["errors"])
        _set_status(
            generation,
            state="idle" if ok else ("rate_limited" if _is_rate_limited(error_text) else "error"),
            last_summary=dict(summary),
            last_error=error_text,
            **({} if busy else {"last_synced_at": _now()}),  # skipped: not synced yet
        )
        return dict(summary)
    except Exception as e:
        if db_busy(e):
            logger.warning("Sync skipped this turn: the database is busy with another write")
            busy = True
            _set_status(generation, state="idle", last_error=None)
            return {"busy": True}
        logger.exception("sync cycle crashed")
        error_text = describe(e)
        _set_status(generation, state="rate_limited" if _is_rate_limited(error_text) else "error", last_error=error_text)
        return {"error": error_text}
    finally:
        _sync_lock.release()
        queued = _open_profile_waiting.is_set() and not _closing.is_set()
        if (paused or queued or generation != _generation) and _scheduler is not None:
            # Send what interrupted the report tabs - or, after a profile
            # switch, run the new one's first sync, turned away meanwhile.
            _scheduler.modify_job("sync_cycle", next_run_time=datetime.now(timezone.utc) + timedelta(seconds=1))
        elif busy and _scheduler is not None and not _closing.is_set():
            _scheduler.modify_job("sync_cycle", next_run_time=datetime.now(timezone.utc) + timedelta(seconds=BUSY_RETRY_SECONDS))


def sync_after_change() -> None:
    """Something changed in the open profile: its sync in CHANGE_DELAY_SECONDS,
    or sooner if one was due sooner anyway. Later changes in that time go
    with it."""
    if _scheduler is None or _closing.is_set() or not is_credentials_configured() or not _current_spreadsheet_id \
            or is_off(registry.stored_active()):
        return
    job = _scheduler.get_job("sync_cycle")
    soon = datetime.now(timezone.utc) + timedelta(seconds=CHANGE_DELAY_SECONDS)
    _asked.set()
    if job is not None and (job.next_run_time is None or job.next_run_time > soon):
        _scheduler.modify_job("sync_cycle", next_run_time=soon)


def run_soon() -> None:
    """The open profile's sync, without waiting for it."""
    if _scheduler is None or not is_credentials_configured() or not _current_spreadsheet_id:
        return
    if is_off(registry.stored_active()):
        _set_status(state="off")
        return
    if not _sync_lock.locked():
        _set_status(state="syncing", started_at=_now(), last_error=None, steps=[])
    _asked.set()
    _scheduler.modify_job("sync_cycle", next_run_time=datetime.now(timezone.utc))


def sheet_owner(username: Optional[str], spreadsheet_id: str) -> Optional[str]:
    """The other profile whose entry in the profile list names this Sheet,
    if any. A Sheet belongs to that profile; another database that names it
    too never syncs with it. admin's database kept a profile's Sheet from
    the first setup, and syncing every profile each hour then wrote admin's
    near-empty settings over that profile's Config tab: the phone lost its
    transfers, budgets and colours. A profile in the trash keeps its Sheet."""
    return next((u["username"] for u in registry.list_users(include_trashed=True)
                 if u["username"] != username and u.get("spreadsheet_id") == spreadsheet_id), None)


def syncs(username: Optional[str], spreadsheet_id: str) -> bool:
    return sheet_owner(username, spreadsheet_id) is None


class SheetTaken(ShownError):
    pass


class SyncBusy(Exception):
    """A profile's sync skipped its turn: the database was busy with another write."""


def sync_profile(username: str) -> Optional[str]:
    """Syncs a profile that isn't the open one, with its own Sheet, key and
    settings (see app/sync/profiles.py). None when there is nothing left to
    do for it, otherwise what went wrong - empty if it only made way for the
    open profile and has report tabs left."""
    user = registry.get_user(username)
    if not user or is_off(username):
        return None
    with _sync_lock:
        _open_profile_waiting.clear()
        if registry.stored_active() == username:
            return None  # the regular sync's job
        try:
            with session_for(user["db_file"]) as session:
                repo = AppSettingRepository(session)
                spreadsheet_id = repo.get(SPREADSHEET_ID_KEY) or user.get("spreadsheet_id")
                path = usable_key(repo.get(CREDENTIALS_PATH_KEY))
                if not spreadsheet_id or not path or not syncs(username, spreadsheet_id):
                    return None  # not synced at all
                with timings.timed("sync", username) as watch:
                    summary = run_sync_cycle(
                        session, GoogleSheetsService(path), spreadsheet_id,
                        sort_descending=repo.get(SHEET_SORT_DIRECTION_KEY) != "asc",
                        tab_sort_descending=repo.get(PERIOD_TAB_SORT_DIRECTION_KEY) != "asc",
                        give_way=lambda: _open_profile_waiting.is_set() or _closing.is_set()
                        or registry.stored_active() == username,
                    )
                    if summary["errors"]:
                        watch.fail("; ".join(summary["errors"]))
                session.commit()
                if summary["errors"]:
                    return "; ".join(summary["errors"])
                if summary.get("busy"):
                    raise SyncBusy(username)
                return "" if summary.get("reports") == REPORTS_PAUSED else None
        except Exception as e:
            if db_busy(e):
                raise SyncBusy(username) from e
            raise
        finally:
            if _open_profile_waiting.is_set() and _scheduler is not None:
                _scheduler.modify_job("sync_cycle", next_run_time=datetime.now(timezone.utc) + timedelta(seconds=1))


def run_compact_and_sort_once() -> dict:
    """Runs just the Sheet tidy-up pass (blank-row cleanup, date sort) on
    demand, without waiting for the next full sync cycle - for the "Clean
    Up & Sort Sheet Now" button in Settings. Shares _sync_lock with
    run_once() so it can't run concurrently with (or be raced by) a real
    pull/push cycle."""
    if not is_credentials_configured() or not _current_spreadsheet_id:
        return {"error": "Google Sheets isn't configured for this user - set a Spreadsheet ID in Settings."}
    if not _sync_lock.acquire(blocking=False):
        return {"error": "sync already in progress"}
    try:
        sheets = _sheets_client()
        return compact_and_sort(sheets, _current_spreadsheet_id, descending=_current_sort_descending)
    except Exception as e:
        logger.exception("manual sheet compaction crashed")
        return {"error": describe(e)}
    finally:
        _sync_lock.release()


def run_reorder_tabs_once() -> dict:
    """Runs just the period-tab reordering pass on demand - for the
    "Reorder Tabs Now" button in Settings. Shares _sync_lock with
    run_once() so it can't run concurrently with (or be raced by) a real
    pull/push cycle."""
    if not is_credentials_configured() or not _current_spreadsheet_id:
        return {"error": "Google Sheets isn't configured for this user - set a Spreadsheet ID in Settings."}
    if not _sync_lock.acquire(blocking=False):
        return {"error": "sync already in progress"}
    try:
        sheets = _sheets_client()
        with session_scope() as session:
            return periods_mod.reorder_period_tabs(
                session, sheets, _current_spreadsheet_id, descending=_current_tab_sort_descending)
    except Exception as e:
        logger.exception("manual tab reorder crashed")
        return {"error": describe(e)}
    finally:
        _sync_lock.release()


def get_interval() -> int:
    return _settings()["interval"]


def set_interval(seconds: int) -> int:
    """Overrides the sync interval at runtime - persists to the DB (so it survives
    restarts, unlike a .env change which needs one) and reschedules the live
    APScheduler job immediately, no restart required."""
    global _current_interval
    seconds = max(int(seconds), MIN_INTERVAL_SECONDS)
    with session_scope() as session:
        AppSettingRepository(session).set(SYNC_INTERVAL_KEY, str(seconds))
    if not open_here():
        return seconds  # that profile's own; the scheduled sync is the open one's
    _current_interval = seconds
    if _scheduler is not None:
        _scheduler.reschedule_job("sync_cycle", trigger="interval", seconds=seconds)
    logger.info("Sync interval changed to %ss", seconds)
    return seconds


def get_sort_descending() -> bool:
    return _settings()["sort"]


def set_sort_descending(descending: bool) -> bool:
    """Overrides the Transactions tab's sort direction at runtime - persists
    to the DB so it survives restarts. Takes effect on the next sync/compact
    pass, not retroactively (it doesn't re-sort the sheet itself)."""
    global _current_sort_descending
    with session_scope() as session:
        AppSettingRepository(session).set(SHEET_SORT_DIRECTION_KEY, "desc" if descending else "asc")
    if open_here():
        _current_sort_descending = descending
    logger.info("Sheet sort direction changed to %s", "descending (newest first)" if descending else "ascending (oldest first)")
    return descending


def get_tab_sort_descending() -> bool:
    return _settings()["tab_sort"]


def set_tab_sort_descending(descending: bool) -> bool:
    """Overrides the dated (monthly period) tabs' left-to-right order at
    runtime - persists to the DB so it survives restarts. Takes effect on
    the next sync/reorder pass, not retroactively."""
    global _current_tab_sort_descending
    with session_scope() as session:
        AppSettingRepository(session).set(PERIOD_TAB_SORT_DIRECTION_KEY, "desc" if descending else "asc")
    if open_here():
        _current_tab_sort_descending = descending
    logger.info("Period tab order changed to %s", "descending (newest first)" if descending else "ascending (oldest first)")
    return descending


def get_spreadsheet_id() -> str:
    return _settings()["spreadsheet_id"]


def set_spreadsheet_id(spreadsheet_id: str) -> str:
    """Sets (or clears, given "") the spreadsheet id for whichever user is
    CURRENTLY active - never any other user's. This is the only place a
    spreadsheet id is written. Refuses a Sheet another profile already has:
    two profiles naming one Sheet would stop both from syncing."""
    global _current_spreadsheet_id
    spreadsheet_id = spreadsheet_id.strip()
    owner = sheet_owner(registry.get_active(), spreadsheet_id) if spreadsheet_id else None
    if owner:
        raise SheetTaken(f"This Sheet belongs to the profile {owner}. Each profile needs its own Sheet.")
    with session_scope() as session:
        repo = AppSettingRepository(session)
        if spreadsheet_id:
            repo.set(SPREADSHEET_ID_KEY, spreadsheet_id)
        else:
            repo.clear(SPREADSHEET_ID_KEY)
    if open_here():
        _current_spreadsheet_id = spreadsheet_id
        _start_fresh_status()
    logger.info("Spreadsheet id %s for the active user", "set" if spreadsheet_id else "cleared")

    active = registry.get_active()
    if active:
        registry.set_spreadsheet_id(active, spreadsheet_id)
    return spreadsheet_id


def get_credentials_path() -> str:
    return _settings()["credentials_path"]


def set_credentials_path(path: str) -> None:
    """Records the ACTIVE user's own credentials file path - the caller
    (app/api/sync.py's /credentials endpoint) is responsible for actually
    validating and writing the key file itself; this just persists the
    pointer to it, same discipline as set_spreadsheet_id()."""
    global _current_credentials_path
    with session_scope() as session:
        AppSettingRepository(session).set(CREDENTIALS_PATH_KEY, path)
    if open_here():
        _current_credentials_path = path
        _start_fresh_status()
    logger.info("Own credentials set for the active user")


def refresh_open_key() -> None:
    """Re-reads the writer key of the profile open on this computer, after
    an account key changed it from outside (app/security/keys.py)."""
    global _current_credentials_path
    db_file = registry.get_db_file(registry.stored_active() or "")
    if not db_file:
        return
    with db.session_for(db_file) as session:
        path = AppSettingRepository(session).get(CREDENTIALS_PATH_KEY) or ""
    if path != _current_credentials_path:
        _current_credentials_path = path
        _start_fresh_status()


def clear_credentials_path() -> None:
    """Stops the active user's syncing with their key: there is no default
    to fall back to. Does NOT delete the uploaded key file itself, just stops
    pointing at it, in case they want to switch back later."""
    global _current_credentials_path
    with session_scope() as session:
        AppSettingRepository(session).clear(CREDENTIALS_PATH_KEY)
    if open_here():
        _current_credentials_path = ""
        _start_fresh_status()
    logger.info("Removed the active user's own credentials")


def _recover_spreadsheet_id_from_registry(session) -> Optional[str]:
    """A profile's only copy of its spreadsheet id lived in this SAME per-user database, so deleting that .db file
    (whether by accident or to test disaster recovery) silently stranded
    sync with nothing to pull from, even though the file's own transactions
    come back fine. The registry keeps its own denormalized copy of this
    exact value (see UserRegistry.set_spreadsheet_id's docstring) purely for
    the viewer manifest - reusing it here as a fallback, and writing it back
    into app_settings so this recovery only ever has to happen once per
    profile, is a one-line gap-closer we might as well have.
    """
    active = registry.stored_active()
    if not active:
        return None
    user = registry.get_user(active)
    spreadsheet_id = user.get("spreadsheet_id") if user else None
    if not spreadsheet_id:
        return None
    AppSettingRepository(session).set(SPREADSHEET_ID_KEY, spreadsheet_id)
    logger.warning(
        "Recovered %s's spreadsheet id from the registry - their own app_settings had none "
        "(likely a deleted/recreated .db file)", active,
    )
    return spreadsheet_id


def _load_settings_for_active_user() -> None:
    global _current_interval, _current_sort_descending, _current_tab_sort_descending
    global _current_spreadsheet_id, _current_credentials_path, _settings_engine
    # Always the open profile's own database: a tab that still shows another
    # profile can be the one that opened this one.
    outside = db.request_db.set(None)
    try:
        with session_scope() as session:
            source = session.get_bind()
            repo = AppSettingRepository(session)
            interval_override = repo.get(SYNC_INTERVAL_KEY)
            sort_override = repo.get(SHEET_SORT_DIRECTION_KEY)
            tab_sort_override = repo.get(PERIOD_TAB_SORT_DIRECTION_KEY)
            spreadsheet_id = repo.get(SPREADSHEET_ID_KEY) or _recover_spreadsheet_id_from_registry(session)
            credentials_path = repo.get(CREDENTIALS_PATH_KEY)
    finally:
        db.request_db.reset(outside)
    _current_interval = max(int(interval_override), MIN_INTERVAL_SECONDS) if interval_override else settings.sync_interval_seconds
    _current_sort_descending = sort_override != "asc"
    _current_tab_sort_descending = tab_sort_override != "asc"
    _current_spreadsheet_id = spreadsheet_id or ""
    _current_credentials_path = credentials_path or ""
    _settings_engine = source
    _start_fresh_status()


def reload_for_active_user() -> None:
    """Re-reads every per-user sync setting (interval, sort directions,
    spreadsheet id) from whichever user is now active and reschedules the
    interval job to match. Called right after switch_active_db() so a
    profile switch can never leave sync running on stale settings loaded
    from the PREVIOUS user - the spreadsheet id above all."""
    _load_settings_for_active_user()
    if _scheduler is not None:
        _scheduler.reschedule_job("sync_cycle", trigger="interval", seconds=_current_interval)
    logger.info(
        "Sync settings reloaded for the active user (spreadsheet %s)",
        "configured" if _current_spreadsheet_id else "not configured",
    )


def start(others: Optional[Callable[[], None]] = None) -> None:
    """`others` syncs the profiles that aren't open, every OTHERS_EVERY_SECONDS,
    the first time a couple of minutes after the open one."""
    global _scheduler
    if _scheduler is not None:
        return
    _load_settings_for_active_user()

    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(run_once, "interval", seconds=_current_interval,
                        id="sync_cycle", max_instances=1, coalesce=True, next_run_time=datetime.now())
    if others is not None:
        _scheduler.add_job(others, "interval", seconds=OTHERS_EVERY_SECONDS, id="sync_others", max_instances=1,
                           coalesce=True, next_run_time=datetime.now() + timedelta(minutes=2))
    _scheduler.start()
    logger.info("Sync scheduler started (interval=%ss)", _current_interval)


def closing() -> None:
    """From now on, syncs leave the report tabs for the next start."""
    _closing.set()


def not_closing() -> None:
    """The app stays open after all: syncs go on as before."""
    _closing.clear()


def stop() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None
