"""Google sign-in (app/security/google_signin.py): the sign-in client on the
Admin page, and signing in from Account settings for an account that admin
made to sign in with Google."""
import html
import logging
from typing import Optional

import fastapi
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.security import google_signin, one_login
from app.security.account_session import verify_token
from app.security.auth import is_admin_profile_active
from app.security.user_registry import registry
from app.sheets.adapter import GoogleSheetsService
from app.sync import new_sheets

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/google", tags=["google"])


class ClientIn(BaseModel):
    text: str = Field(min_length=2, max_length=20000)


def _sheets(text: str):
    """A Sheets service signed in with this file's sign-in (replaced in tests)."""
    return GoogleSheetsService(key_text=text)


def _signin_account(token: Optional[str]) -> str:
    account = verify_token(token)
    if not account or not registry.account_exists(account):
        raise HTTPException(401, "Log in first.")
    if registry.google_way(account) != "signin":
        raise HTTPException(409, f"{account} uses a service account key, not Google sign-in.")
    return account


@router.get("/client")
def client_status():
    return {"configured": google_signin.read_client() is not None, "client": google_signin.client_hint()}


def _admin_here() -> None:
    """Like Backups and AI models: admin, logged in on this computer."""
    if one_login.other_device():
        raise HTTPException(403, "The sign-in client is set on the computer itself.")
    if not is_admin_profile_active():
        raise HTTPException(403, "Only admin sets the sign-in client.")


@router.post("/client")
def set_client(payload: ClientIn):
    _admin_here()
    try:
        google_signin.save_client(payload.text)
    except google_signin.SignInError as e:
        raise HTTPException(400, str(e)) from None
    return client_status()


@router.delete("/client")
def clear_client():
    _admin_here()
    google_signin.clear_client()
    return client_status()


@router.get("/me")
def me(account_session: Optional[str] = fastapi.Cookie(default=None)):
    account = _signin_account(account_session)
    email = google_signin.signed_in_as(account)
    return {"account": account, "configured": google_signin.read_client() is not None, "email": email,
            "signed_in": email is not None,
            "without_sheet": new_sheets.without_own_sheet(account, email) if email is not None else [],
            "not_shared": new_sheets.not_shared(account, email) if email is not None else []}


@router.post("/start")
def start(request: Request, account_session: Optional[str] = fastapi.Cookie(default=None)):
    account = _signin_account(account_session)
    if not one_login.trusted(request.client.host if request.client else None):
        raise HTTPException(403, "Sign in with Google on the computer the app runs on.")
    try:
        url = google_signin.start(account, f"http://127.0.0.1:{settings.app_port}/api/google/callback")
    except google_signin.SignInError as e:
        raise HTTPException(409, str(e)) from None
    return {"url": url}


def _page(title: str, text: str, ok: bool) -> HTMLResponse:
    colour = "#0d652d" if ok else "#b42318"
    return HTMLResponse(
        f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title>"
        f"<body style='font:16px system-ui,sans-serif;max-width:34rem;margin:15vh auto;padding:0 1rem'>"
        f"<h1 style='font-size:1.3rem;color:{colour}'>{html.escape(title)}</h1><p>{html.escape(text)}</p>"
        f"<p><a href='/account-settings'>Back to Account settings</a></p>", status_code=200 if ok else 400)


@router.get("/callback", response_class=HTMLResponse)
def callback(state: str = "", code: str = "", error: str = ""):
    """Where Google sends this computer's browser back after the sign-in."""
    if error or not code:
        return _page("Not signed in", "Google said: " + (error or "no answer") + ". Nothing was changed.", False)
    try:
        account, text = google_signin.finish(state, code)
    except google_signin.SignInError as e:
        return _page("Not signed in", e.message, False)
    try:
        made = new_sheets.give_new_sheets(account, google_signin.signed_in_as(account) or "", _sheets(text))
    except Exception:  # signed in all the same: the Sheets can be made from Account settings
        log.exception("Google sign-in: making the Sheets failed")
        return _page("Signed in, but the Sheets weren't made",
                     "Google didn't make them. Press Make their Sheets on Account settings to try again.", False)
    return _page("Signed in with Google",
                 f"{account} syncs with your Google account now. "
                 + (f"New Sheets made for {', '.join(made)}; they fill in at the next sync. " if made else "")
                 + "Your old Sheets are left as they were.", True)


@router.post("/sheets")
def make_sheets(account_session: Optional[str] = fastapi.Cookie(default=None)):
    """For profiles added since signing in, or a try that failed: makes the
    missing Sheets and shares them with the view-only key."""
    account = _signin_account(account_session)
    email = google_signin.signed_in_as(account)
    if email is None:
        raise HTTPException(409, "Sign in with Google first.")
    sheets = _signed_in_sheets(account)
    made = new_sheets.give_new_sheets(account, email, sheets)
    return {"made": made, "shared": new_sheets.share_with_reader(account, email, sheets)}


def _signed_in_sheets(account: str):
    from app.security import keys
    from app.security.credentials_crypto import read_service_account_text
    return _sheets(read_service_account_text(keys.account_key(account, "writer")))


def share_now(account: str) -> list[str]:
    """The view-only key was just set: a signed-in account's Sheets are
    shared with it (app/api/sync.py). A failure leaves them for Make their
    Sheets on Account settings."""
    email = google_signin.signed_in_as(account)
    if email is None or not new_sheets.not_shared(account, email):
        return []
    try:
        return new_sheets.share_with_reader(account, email, _signed_in_sheets(account))
    except Exception:
        log.exception("Google sign-in: sharing with the view-only key failed")
        return []


@router.post("/signout")
def sign_out(account_session: Optional[str] = fastapi.Cookie(default=None)):
    account = _signin_account(account_session)
    return {"profiles": google_signin.sign_out(account)}
