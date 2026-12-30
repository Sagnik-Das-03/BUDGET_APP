"""Speed and errors on the Admin page (app/core/timings.py)."""
from fastapi import APIRouter, HTTPException, Query

from app.core import timings

router = APIRouter(prefix="/api/timings", tags=["timings"])


@router.get("")
def speed_and_errors(days: int = Query(timings.DAYS, ge=1, le=timings.DAYS)):
    """App-wide, like the AI models: the admin profile, on the computer itself."""
    from app.security import one_login
    from app.security.auth import is_admin_profile_active
    if one_login.other_device():
        raise HTTPException(403, "Speed and errors are shown on the computer itself.")
    if not is_admin_profile_active():
        raise HTTPException(403, "Only the admin profile sees speed and errors.")
    from app.phone_link import errors
    return {**timings.summary(days), "phone": errors.shown(days)}
