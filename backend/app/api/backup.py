"""Admin page → Daily backup: the whole app's copy on a drive (app/backup.py).
App-wide, so the admin profile's alone: accounts and profiles don't see it."""
from datetime import date
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from app import backup
from app.security.backup_lock import WrongKey
from app.security.auth import is_admin_profile_active
from app.security import one_login

router = APIRouter(prefix="/api/backup", tags=["backup"])


def _admin_here() -> None:
    # The folder is a drive on this computer; another device on the Wi-Fi has no say over it.
    if one_login.other_device():
        raise HTTPException(403, "Backups are set up on the computer itself.")
    if not is_admin_profile_active():
        raise HTTPException(403, "Only the admin profile manages backups.")


@router.get("")
def get_status():
    _admin_here()
    return {**backup.status(), "drives": backup.removable_drives()}


class FolderIn(BaseModel):
    folder: Optional[str] = Field(default=None, max_length=260)


@router.post("/folder")
def set_folder(payload: FolderIn):
    """A backup holds every profile, so only the admin profile chooses where it goes."""
    _admin_here()
    try:
        backup.set_folder(payload.folder)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return backup.run(force=True) if payload.folder else backup.status()


@router.post("/now")
def back_up_now():
    _admin_here()
    return backup.run(force=True)


# Keys: the private one passes through here once, when made or checked, and is
# never stored or logged. Neither answer may be kept by the browser.
NO_STORE = {"Cache-Control": "no-store"}


class NewKeyIn(BaseModel):
    replace: bool = False


@router.post("/key")
def make_key(payload: NewKeyIn):
    """A key pair: the public key is kept, the private one is shown this once."""
    _admin_here()
    try:
        private = backup.new_key(replace=payload.replace)
    except ValueError as e:
        raise HTTPException(409, str(e)) from None
    return JSONResponse({**backup.status(), "private_key": private}, headers=NO_STORE)


class KeyIn(BaseModel):
    private_key: str = Field(min_length=1, max_length=200)


@router.post("/key/check")
def check_key(payload: KeyIn):
    """Opens the newest locked backup with this key; the first check lets backups run."""
    _admin_here()
    try:
        return JSONResponse(backup.check_key(payload.private_key), headers=NO_STORE)
    except ValueError as e:  # WrongKey too: says what's wrong, never the key
        raise HTTPException(400, str(e)) from None


@router.get("/export")
def export_locked():
    """Everything, locked with the backup key, as one file to keep anywhere."""
    _admin_here()
    try:
        path = backup.export_locked()
    except (ValueError, WrongKey) as e:
        raise HTTPException(400, str(e)) from None
    return FileResponse(path, media_type="application/octet-stream", headers=NO_STORE,
                        filename=f"budget-tracker-{date.today().isoformat()}.age",
                        background=BackgroundTask(path.unlink, missing_ok=True))


@router.post("/remove-unlocked")
def remove_unlocked():
    _admin_here()
    try:
        return backup.remove_unlocked()
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
