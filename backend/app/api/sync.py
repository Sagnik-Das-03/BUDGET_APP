from pathlib import Path
from datetime import timezone

from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.features import FEATURES
from app.security import keys, one_login
from app.core.db import get_session
from app.repositories.app_settings import AppSettingRepository
from app.repositories.sync import SyncRepository
from app.repositories.transactions import TransactionRepository
from app.api.users import _require_admin
from app.sync import profiles as profile_sync, scheduler
from app.security.user_registry import registry

router = APIRouter(prefix="/api/sync", tags=["sync"])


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
    out = {**live, "waiting": waiting, "conflicts": conflicts}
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
        "phone_list": {
            "configured": bool(settings.viewer_manifest_spreadsheet_id),
            "writer_client_email": keys.email(keys.stored(keys.LIST_WRITER)),
            "reader_client_email": keys.email(keys.stored(keys.LIST_READER)),
        },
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
    scheduler.set_credentials_path(keys.save(username, payload.credentials_json))
    return {"configured": True, "client_email": parsed["client_email"]}


@router.delete("/credentials")
def clear_credentials():
    """Stops the active user's syncing: there is no default key. Doesn't
    delete their uploaded key file, just stops using it."""
    scheduler.clear_credentials_path()
    return {"configured": scheduler.is_credentials_configured()}


def _checked(payload: CredentialsIn) -> dict:
    try:
        return keys.check(payload.credentials_json)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


class ReaderIn(CredentialsIn):
    # Also for the other profiles of this profile's account that have none.
    whole_account: bool = False


@router.post("/reader_credentials")
def upload_reader_credentials(payload: ReaderIn, session: Session = Depends(get_session)):
    """The active profile's reader key: the linked phone reads this profile's
    Sheet with it (app/security/keys.py). Give it Viewer access to the Sheet."""
    parsed = _checked(payload)
    username = registry.get_active()
    if not username:
        raise HTTPException(409, "No active user")
    if payload.whole_account and one_login.other_device():
        raise HTTPException(403, "A key for the whole account is set on this computer only.")
    AppSettingRepository(session).set(keys.READER_PATH_KEY, keys.save(f"{username}.reader", payload.credentials_json))
    session.commit()
    also = keys.give_reader_to_account(username, payload.credentials_json) if payload.whole_account else []
    return {"client_email": parsed["client_email"], "also": also}


@router.delete("/reader_credentials")
def clear_reader_credentials(session: Session = Depends(get_session)):
    AppSettingRepository(session).clear(keys.READER_PATH_KEY)
    session.commit()
    return {"client_email": None}


_LIST_KEYS = {"writer": keys.LIST_WRITER, "reader": keys.LIST_READER}


def _list_key(role: str) -> str:
    if one_login.other_device():
        raise HTTPException(403, "The phone list's keys are set on this computer only.")
    if role not in _LIST_KEYS:
        raise HTTPException(404, "No such key")
    return _LIST_KEYS[role]


class PhoneListKeyIn(CredentialsIn):
    admin_password: Optional[str] = None


class AdminIn(BaseModel):
    admin_password: Optional[str] = None


@router.post("/phone_list_credentials/{role}")
def upload_phone_list_credentials(role: str, payload: PhoneListKeyIn):
    """The phone list Sheet's own keys: the writer publishes the profile
    list there, the reader goes to the linked phone. Used for nothing else.
    The whole app's, not a profile's: set by the admin (the Admin page)."""
    name = _list_key(role)
    _require_admin(payload.admin_password)
    parsed = _checked(payload)
    keys.save(name, payload.credentials_json)
    if role == "writer":
        scheduler.publish_viewer_manifest()
    return {"client_email": parsed["client_email"]}


@router.delete("/phone_list_credentials/{role}")
def clear_phone_list_credentials(role: str, payload: AdminIn = Body(default=AdminIn())):
    name = _list_key(role)
    _require_admin(payload.admin_password)
    path = keys.stored(name)
    if path:
        Path(path).unlink()
    return {"client_email": None}


@router.post("/interval")
def set_interval(payload: IntervalIn):
    """Overrides the sync interval immediately, no restart needed - persists to
    the DB so it survives one, and is separate from SYNC_INTERVAL_SECONDS in
    .env (which is just the fallback default when no override has been set)."""
    effective = scheduler.set_interval(payload.seconds)
    return {"sync_interval_seconds": effective}


@router.post("/now")
def sync_now():
    if not scheduler.open_here():
        profile_sync.sync_soon([registry.get_active()])
        return {"queued": True}
    return scheduler.run_once()


@router.post("/sort_direction")
def set_sort_direction(payload: SortDirectionIn):
    """Sets which direction the Transactions tab is kept sorted in on every
    sync (and by the "Clean Up & Sort Sheet Now" button) - newest first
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
