"""Admin page → Wi-Fi sharing (app/core/wifi_sharing.py). Only the admin
profile, and only on this computer: a device on the Wi-Fi never changes who
else may reach the app, not even to switch it off."""
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.core import wifi_sharing
from app.core.config import settings
from app.security import one_login
from app.security.auth import is_admin_profile_active

router = APIRouter(prefix="/api/wifi_sharing", tags=["wifi_sharing"])


class SharingIn(BaseModel):
    on: bool


def _admin_here(request: Request) -> None:
    if settings.read_only_mode:
        raise HTTPException(403, "Wi-Fi sharing is set on the computer.")
    # By the address itself: also where the app answers everyone (Docker) with sharing off.
    if not one_login.trusted(request.client.host if request.client else None):
        raise HTTPException(403, "Wi-Fi sharing is only changed on the computer the app runs on.")
    if not is_admin_profile_active():
        raise HTTPException(403, "Only the admin profile changes Wi-Fi sharing.")


@router.get("")
def get_status(request: Request):
    _admin_here(request)
    return wifi_sharing.status()


@router.put("")
def set_sharing(payload: SharingIn, request: Request):
    """Saved now; it takes effect at the next start."""
    _admin_here(request)
    wifi_sharing.save(payload.on)
    return wifi_sharing.status()


@router.post("/restart")
def restart(request: Request):
    _admin_here(request)
    if not wifi_sharing.status()["can_restart"]:
        raise HTTPException(409, "This copy can't restart itself. Stop it and start it again (run.bat or python -m app).")
    wifi_sharing.restart()
    return {"restarting": True}
