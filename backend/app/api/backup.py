"""Settings → Data → Backup: where the daily backup goes (app/backup.py)."""
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app import backup
from app.api.users import _require_admin
from app.security import one_login
from app.security.user_registry import ADMIN_USERNAME, registry

router = APIRouter(prefix="/api/backup", tags=["backup"])


def _this_computer() -> None:
    # The folder is a drive on this computer; another device on the Wi-Fi has no say over it.
    if one_login.other_device():
        raise HTTPException(403, "Backups are set up on the computer itself.")


@router.get("")
def get_status():
    _this_computer()
    return {**backup.status(), "drives": backup.removable_drives(),
            "needs_admin_password": bool((registry.get_user(ADMIN_USERNAME) or {}).get("password_hash"))}


class FolderIn(BaseModel):
    folder: Optional[str] = Field(default=None, max_length=260)
    admin_password: Optional[str] = None


@router.post("/folder")
def set_folder(payload: FolderIn):
    """A backup holds every profile, so choosing where it goes takes the admin password."""
    _this_computer()
    _require_admin(payload.admin_password)
    try:
        backup.set_folder(payload.folder)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return backup.run(force=True) if payload.folder else backup.status()


@router.post("/now")
def back_up_now():
    _this_computer()
    return backup.run(force=True)
