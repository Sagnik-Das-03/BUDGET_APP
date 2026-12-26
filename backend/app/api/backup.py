"""Admin page → Daily backup: the whole app's copy on a drive (app/backup.py).
App-wide, so the admin profile's alone: accounts and profiles don't see it."""
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import backup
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
