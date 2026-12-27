"""Signed-in devices (Account settings): where this account is logged in, and
signing one of them, or all but this browser, out. Each row is one login: a
password typed somewhere, with the tabs and profiles opened from it
(app/security/account_session.py keeps them)."""
from typing import Optional

from fastapi import APIRouter, Cookie, HTTPException, Request

from app.security import account_session, one_login
from app.security.user_registry import registry

router = APIRouter(prefix="/api/devices", tags=["devices"])

# The first match names it: Edge and Opera also say Chrome, and Chrome says Safari.
_BROWSERS = (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
_SYSTEMS = (("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"), ("Windows", "Windows"),
            ("Mac OS", "Mac"), ("Linux", "Linux"))


def describe(request: Request) -> tuple[str, str]:
    """(what, where) for a new login: "Chrome on Android", and "This computer"
    or the device's address on the Wi-Fi."""
    agent = request.headers.get("user-agent", "")
    browser = next((name for mark, name in _BROWSERS if mark in agent), "A browser")
    system = next((name for mark, name in _SYSTEMS if mark in agent), "")
    host = request.client.host if request.client else ""
    where = "This computer" if one_login.is_this_computer(host) else host
    return (f"{browser} on {system}" if system else browser), where


def _account(token: Optional[str]) -> str:
    account = account_session.verify_token(token)
    if not account or not registry.account_exists(account):
        raise HTTPException(401, "Not logged in")
    return account


@router.get("")
def list_devices(account_session_cookie: Optional[str] = Cookie(default=None, alias="account_session")):
    account = _account(account_session_cookie)
    return account_session.logins_of(account, account_session_cookie)


@router.delete("/{login_id}")
def sign_out(login_id: str, account_session_cookie: Optional[str] = Cookie(default=None, alias="account_session")):
    account = _account(account_session_cookie)
    if any(row["current"] and row["id"] == login_id for row in account_session.logins_of(account, account_session_cookie)):
        raise HTTPException(409, "That's this browser: use Log out.")
    if not account_session.end_login(account, login_id):
        raise HTTPException(404, "Already signed out.")
    return {"signed_out": 1}


@router.post("/sign_out_others")
def sign_out_others(request: Request,
                    account_session_cookie: Optional[str] = Cookie(default=None, alias="account_session")):
    account = _account(account_session_cookie)
    this_browser = (request.cookies.get(one_login.PROFILE_COOKIE), request.headers.get(one_login.TAB_HEADER))
    profiles = [t["username"] for t in registry.tenants_for_account(account)]
    return {"signed_out": account_session.end_other_logins(account, account_session_cookie, this_browser, profiles)}
