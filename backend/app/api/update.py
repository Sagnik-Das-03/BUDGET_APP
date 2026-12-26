"""Updating the installed Windows app from its own page (app/core/updater.py)."""
from fastapi import APIRouter, HTTPException, Request

from app.core import updater
from app.security import one_login

router = APIRouter(prefix="/api/update", tags=["update"])


def _here(request: Request) -> bool:
    return one_login.trusted(request.client.host if request.client else None)


@router.get("")
def update_status(request: Request):
    if not _here(request):  # another device neither sees nor starts it
        return {"current": "", "latest": None, "can_check": False, "step": "idle", "progress": 0.0, "error": None}
    return updater.status()


@router.post("/check")
def check_now(request: Request):
    """"Check for updates": asks GitHub now, not at the next look."""
    if not _here(request):
        raise HTTPException(403, "Updates are only checked on the computer the app runs on.")
    return updater.status(now=True)


@router.post("")
def install_update(request: Request):
    if not _here(request):
        raise HTTPException(403, "The app can only be updated on the computer it runs on.")
    if not updater.install():
        raise HTTPException(409, "There is no newer version.")
    return {"started": True}
