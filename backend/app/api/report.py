"""Report a problem (app/core/report.py): the issue text, for the admin on
the computer itself, like Speed and errors whose failures it holds."""
from fastapi import APIRouter, HTTPException, Query

from app.core import report

router = APIRouter(prefix="/api/report", tags=["report"])


@router.get("")
def prepare_report(version: str = Query("", max_length=60)):
    """The text of a GitHub issue with names hidden, for the person to read and send."""
    from app.security import one_login
    from app.security.auth import is_admin_profile_active
    if one_login.other_device():
        raise HTTPException(403, "A report is prepared on the computer itself.")
    if not is_admin_profile_active():
        raise HTTPException(403, "Only the admin profile prepares a report.")
    return report.prepare(version)
