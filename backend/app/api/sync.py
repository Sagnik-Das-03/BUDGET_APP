import logging
from datetime import timezone
from typing import Optional


from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core import shutdown
from app.core.config import settings
from app.core.features import FEATURES
from app.security import keys, one_login
from app.core.db import get_session
from app.repositories.app_settings import AppSettingRepository
from app.repositories.sync import SyncRepository
from app.repositories.transactions import TransactionRepository
from app.sync import profiles as profile_sync, scheduler
from app.security.user_registry import registry

router = APIRouter(prefix="/api/sync", tags=["sync"])
logger = logging.getLogger(__name__)


class IntervalIn(BaseModel):
    seconds: int = Field(ge=1)


class SortDirectionIn(BaseModel):
    descending: bool


class SpreadsheetIdIn(BaseModel):
    spreadsheet_id: str = Field(default="", max_length=200)


class CredentialsIn(BaseModel):
    # The raw contents of a downloaded service account JSON key file, pasted
    # or uploaded client-side - never a file path (each user's own key has
    # to actually be transferred to the server, not just referenced, since
    # it belongs to them and not to wherever this process happens to run).
    credentials_json: str = Field(min_length=1, max_length=20_000)


# A browser tab or another device in a profile that isn't the one open on this
# computer: its own sync (app/sync/profiles.py), never the scheduled one.
_NOT_OPEN_HERE = "Open this profile from the switcher first: it isn't the one this computer is syncing."


def _other_profile_status() -> dict:
    user = registry.get_user(registry.get_active() or "")
    row = profile_sync.status([user])[0] if user else {"state": "not_configured", "error": "", "synced_at": None}
    return {**scheduler._NEVER_SYNCED, "state": {"queued": "syncing"}.get(row["state"], row["state"]),
            "last_error": row["error"] or None, "transactions_synced_at": row["synced_at"],
            "last_synced_at": row["synced_at"]}


@router.get("/status")
def status(session: Session = Depends(get_session)):
    waiting, conflicts = TransactionRepository(session).count_waiting()
    live = scheduler.get_status() if scheduler.open_here() else _other_profile_status()
    out = {**live, "waiting": waiting, "conflicts": conflicts, "off": scheduler.is_off()}
    if out["off"] and out["state"] not in ("syncing", "not_configured"):
        out["state"] = "off"
    # The scheduler only knows about syncs since the app started or the profile was opened.
    out["transactions_synced_at"] = (
        out["transactions_synced_at"] or SyncRepository(session).transactions_synced_at(scheduler.get_spreadsheet_id()))
    return out


@router.get("/config")
def config(session: Session = Depends(get_session)):
    """Non-secret config for the Settings page - never returns the key
    content or file path themselves, just whether each key is there and
    whose it is (its service account's email, read from the key file
    itself, so it can't drift). The spreadsheet id is per-user (whoever is
    currently active) - see app/sync/scheduler.py."""
    return {
        "credentials_configured": scheduler.is_credentials_configured(),
        "has_own_credentials": scheduler.has_own_credentials(),
        "credentials_client_email": keys.email(scheduler.own_key_path()),
        "reader_client_email": keys.email(AppSettingRepository(session).get(keys.READER_PATH_KEY)),
        "account": registry.account_for_tenant(registry.get_active() or ""),
        "account_keys": {role: keys.email(keys.account_key(registry.account_for_tenant(registry.get_active() or ""), role))
                         for role in keys.ROLES},
        "google_spreadsheet_id": scheduler.get_spreadsheet_id(),
        "sync_interval_seconds": scheduler.get_interval(),
        "sync_interval_default": settings.sync_interval_seconds,
        "sync_interval_min": scheduler.MIN_INTERVAL_SECONDS,
        "sheet_sort_descending": scheduler.get_sort_descending(),
        "period_tab_sort_descending": scheduler.get_tab_sort_descending(),
        "read_only": settings.read_only_mode,
        "features": FEATURES,
    }


@router.post("/spreadsheet_id")
def set_spreadsheet_id(payload: SpreadsheetIdIn):
    """Sets (or, given an empty string, clears) the Google Sheet this user
    syncs to. Per-user, not global - see app/sync/scheduler.py."""
    try:
        effective = scheduler.set_spreadsheet_id(payload.spreadsheet_id)
    except scheduler.SheetTaken as e:
        raise HTTPException(409, str(e)) from None
    return {"google_spreadsheet_id": effective}


@router.post("/credentials")
def upload_credentials(payload: CredentialsIn):
    """Saves a service account key file for the CURRENTLY ACTIVE user only,
    under data/credentials/<username>.enc, and points that user's own
    setting at it. Validated as a real service account key (not just any
    JSON) before being written - a malformed file would otherwise fail
    confusingly deep inside the Sheets client on the next sync attempt. The
    ".enc" extension (not ".json") is deliberate - the content on disk is
    encrypted ciphertext (see app.security.credentials_crypto), and naming it .json
    just invited editors/tools to try to parse it as JSON and flag it as
    broken."""
    parsed = _checked(payload)
    username = registry.get_active()
    if not username:
        raise HTTPException(409, "No active user")
    _not_the_accounts(username, "writer")
    scheduler.set_credentials_path(keys.save(username, payload.credentials_json))
    return {"configured": True, "client_email": parsed["client_email"]}


@router.delete("/credentials")
def clear_credentials():
    """Stops the active user's syncing: there is no default key. Doesn't
    delete their uploaded key file, just stops using it."""
    _not_the_accounts(registry.get_active() or "", "writer")
    scheduler.clear_credentials_path()
    return {"configured": scheduler.is_credentials_configured()}


def _checked(payload: CredentialsIn) -> dict:
    try:
        return keys.check(payload.credentials_json)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


def _not_the_accounts(username: str, role: str) -> None:
    """A profile whose account has this key uses the account's: changed only
    there, so one profile can't drift from the rest."""
    account = registry.account_for_tenant(username)
    if keys.account_key(account, role):
        raise HTTPException(409, f"This profile uses {account}'s {role} key: change it under Account keys.")


@router.post("/reader_credentials")
def upload_reader_credentials(payload: CredentialsIn, session: Session = Depends(get_session)):
    """The active profile's reader key: the linked phone reads this profile's
    Sheet with it (app/security/keys.py). Give it Viewer access to the Sheet."""
    parsed = _checked(payload)
    username = registry.get_active()
    if not username:
        raise HTTPException(409, "No active user")
    _not_the_accounts(username, "reader")
    AppSettingRepository(session).set(keys.READER_PATH_KEY, keys.save(f"{username}.reader", payload.credentials_json))
    session.commit()
    return {"client_email": parsed["client_email"]}


@router.delete("/reader_credentials")
def clear_reader_credentials(session: Session = Depends(get_session)):
    _not_the_accounts(registry.get_active() or "", "reader")
    AppSettingRepository(session).clear(keys.READER_PATH_KEY)
    session.commit()
    return {"client_email": None}


def _account_for_keys(role: str) -> str:
    """The open profile's account, for its account keys: from this computer
    only, like everything that reaches past one profile."""
    if role not in keys.ROLES:
        raise HTTPException(404, "No such key")
    if one_login.other_device():
        raise HTTPException(403, "Account keys are set on this computer only.")
    account = registry.account_for_tenant(registry.get_active() or "")
    if not account:
        raise HTTPException(409, "This profile isn't in an account.")
    return account


@router.post("/account_credentials/{role}")
def upload_account_credentials(role: str, payload: CredentialsIn):
    """The account's writer or reader: every profile of the account uses it at
    once, in place of its own, and so do profiles added to it later."""
    account = _account_for_keys(role)
    parsed = _checked(payload)
    changed = keys.set_account_key(account, role, payload.credentials_json)
    scheduler.refresh_open_key()
    if role == "reader" and registry.google_way(account) == "signin":
        from app.api.google_signin import share_now
        share_now(account)  # its Sheets live in the owner's Drive: shared with the phone's key
        from app.phone_link import inbox_sheet
        try:
            inbox_sheet.share_with_reader(account)  # and its phone inbox, which the phone writes to
        except Exception:
            logger.warning("Couldn't share the phone inbox Sheet with the reader key", exc_info=True)
    return {"client_email": parsed["client_email"], "profiles": changed}


@router.delete("/account_credentials/{role}")
def clear_account_credentials(role: str):
    account = _account_for_keys(role)
    cleared = keys.clear_account_key(account, role)
    scheduler.refresh_open_key()
    return {"client_email": None, "profiles": cleared}


class OffIn(BaseModel):
    off: bool


@router.post("/off")
def switch_off(payload: OffIn):
    """Switches this profile's sync off or back on (scheduler.set_off)."""
    scheduler.set_off(payload.off)
    return {"off": payload.off}


@router.post("/interval")
def set_interval(payload: IntervalIn):
    """Overrides the sync interval immediately, no restart needed - persists to
    the DB so it survives one, and is separate from SYNC_INTERVAL_SECONDS in
    .env (which is just the fallback default when no override has been set)."""
    effective = scheduler.set_interval(payload.seconds)
    return {"sync_interval_seconds": effective}


class CloseIn(BaseModel):
    force: bool = False  # close even if a profile's changes didn't go out
    # False: only the open profile's changes now, the others' after the next
    # start. An update or removal (core/launcher.py) can't wait minutes.
    others: bool = True


@router.post("/close")
def sync_and_close(request: Request, payload: Optional[CloseIn] = None):
    """Sends every profile's unsent changes to its Sheet, answers how each
    went, then stops the app. If one failed it stays open, unless `force`:
    the person chooses. `others: false` sends only the open profile's, the
    rest after the next start. Only from this computer: another device
    mustn't switch it off."""
    if settings.read_only_mode or not one_login.trusted(request.client.host if request.client else None):
        raise HTTPException(403, "The app can only be closed on the computer it runs on.")
    if not shutdown.available():
        raise HTTPException(409, "This copy of the app wasn't started with run.bat or python -m app, so it can't close itself.")
    profiles = profile_sync.sync_before_closing(others=payload.others if payload else True)["profiles"]
    if any(p["error"] for p in profiles) and not (payload and payload.force):
        scheduler.not_closing()
        profile_sync.sync_soon()  # what failed is tried again as usual
        return {"closing": False, "profiles": profiles}
    shutdown.stop_soon(sent=True)
    return {"closing": True, "profiles": profiles}


@router.post("/now")
def sync_now():
    if scheduler.is_off():
        raise HTTPException(409, "Sync is off for this profile. Turn it on to sync.")
    if not scheduler.open_here():
        profile_sync.sync_soon([registry.get_active()])
        return {"queued": True}
    return scheduler.run_once(asked=True)


@router.post("/sort_direction")
def set_sort_direction(payload: SortDirectionIn):
    """Sets which direction the Transactions tab is kept sorted in on every
    sync (and by the "Clean up and sort the Sheet now" button) - newest first
    (descending, the default) or oldest first (ascending)."""
    effective = scheduler.set_sort_descending(payload.descending)
    return {"sheet_sort_descending": effective}


@router.post("/compact")
def compact_sheet_now():
    """Cleans up blank rows and re-sorts the Transactions tab by date
    (newest first) immediately, without waiting for the next scheduled
    sync - this normally already happens as part of every sync cycle."""
    if not scheduler.open_here():
        return {"error": _NOT_OPEN_HERE}
    return scheduler.run_compact_and_sort_once()


@router.post("/tab_order_direction")
def set_tab_order_direction(payload: SortDirectionIn):
    """Sets which direction the dated (monthly period) tabs are kept
    ordered in, left to right, on every sync - newest first (descending,
    the default) or oldest first (ascending)."""
    effective = scheduler.set_tab_sort_descending(payload.descending)
    return {"period_tab_sort_descending": effective}


@router.post("/reorder_tabs")
def reorder_tabs_now():
    """Re-sorts the dated tabs' left-to-right order immediately, without
    waiting for the next scheduled sync - this normally already happens as
    part of every sync cycle."""
    if not scheduler.open_here():
        return {"error": _NOT_OPEN_HERE}
    return scheduler.run_reorder_tabs_once()


@router.get("/logs")
def logs(limit: int = 100, session: Session = Depends(get_session)):
    entries = SyncRepository(session).recent_logs(limit)
    return [
        # SyncLog.timestamp comes back from SQLite's CURRENT_TIMESTAMP as a
        # naive datetime - it IS UTC, but with no "Z"/offset marker, so the
        # frontend's `new Date(...)` would otherwise assume it's already
        # local time and display it unconverted, off by the browser's UTC
        # offset. Attaching UTC tzinfo here makes the ISO string explicit.
        {"timestamp": e.timestamp.replace(tzinfo=timezone.utc).isoformat(),
         "level": e.level.value if hasattr(e.level, "value") else e.level, "message": e.message}
        for e in entries
    ]
