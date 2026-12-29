"""Google sign-in (app/security/google_signin.py): the sign-in client on the
Admin page, and signing in from Account settings for an account that admin
made to sign in with Google."""
import html
import secrets
import logging
from typing import Optional

import fastapi
from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from app.core.config import settings
from app.security import google_signin, one_login
from app.security.account_session import verify_token
from app.security.auth import is_admin_profile_active
from app.security.user_registry import registry
from app.sheets.adapter import GoogleSheetsService
from app.sync import google_switch, new_sheets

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
    if registry.google_way(account) != "signin" and not google_switch.signin_pending(account):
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
            "not_shared": new_sheets.not_shared(account, email) if email is not None else [],
            # Signing out signs these out too (google_signin.sign_out).
            "same_google": google_signin.same_google(account)}


STATE_COOKIE = "google_signin_state"


@router.post("/start")
def start(request: Request, response: Response, account_session: Optional[str] = fastapi.Cookie(default=None)):
    account = _signin_account(account_session)
    if not one_login.trusted(request.client.host if request.client else None):
        raise HTTPException(403, "Sign in with Google on the computer the app runs on.")
    # Back to the same name the browser uses (localhost or 127.0.0.1), so it
    # brings the cookie below along.
    host = request.url.hostname if request.url.hostname in ("localhost", "127.0.0.1") else "127.0.0.1"
    try:
        url, state = google_signin.start(account, f"http://{host}:{settings.app_port}/api/google/callback")
    except google_signin.SignInError as e:
        raise HTTPException(409, str(e)) from None
    # The answer counts only in the browser that asked: a sign-in link sent
    # to someone else can't put their Google account into this account.
    response.set_cookie(STATE_COOKIE, state, httponly=True, samesite="lax", max_age=google_signin.STATE_SECONDS,
                        path="/api/google/callback")
    return {"url": url}


_PAGE_STYLE = """
:root{color-scheme:light dark;--bg:#f6f7f9;--card:#fff;--fg:#14171c;--muted:#5b6370;--line:#e3e6ea;
--primary:#2672cf;--ok:#047857;--bad:#cf3a39;--on:#fff}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--card:#171a20;--fg:#e8eaee;--muted:#9aa3af;--line:#2a2f37;
--ok:#34d399;--bad:#f87171;--on:#0f1115}}
*{box-sizing:border-box}
body{margin:0;min-height:100vh;display:grid;place-items:center;background:var(--bg);color:var(--fg);
font:15px/1.55 ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding:1.5rem}
main{width:100%;max-width:28rem;background:var(--card);border:1px solid var(--line);border-radius:14px;
padding:2rem;box-shadow:0 1px 2px rgb(0 0 0/.04),0 8px 24px rgb(0 0 0/.06);text-align:center}
.icon{width:52px;height:52px;margin:0 auto 1rem;border-radius:50%;display:grid;place-items:center;color:var(--on)}
.ok .icon{background:var(--ok)}.bad .icon{background:var(--bad)}
h1{font-size:1.25rem;margin:0 0 .5rem}
p{margin:0 0 1.5rem;color:var(--muted)}
a{display:inline-block;background:var(--primary);color:#fff;text-decoration:none;font-weight:500;
padding:.6rem 1.1rem;border-radius:8px}
a:hover{filter:brightness(1.08)}a:focus-visible{outline:2px solid var(--primary);outline-offset:3px}
.brand{margin-top:1.5rem;font-size:.8rem;color:var(--muted)}
"""
_ICONS = {True: '<path d="M5 12.5l4.5 4.5L19 7.5"/>', False: '<path d="M7 7l10 10M17 7L7 17"/>'}


def _page(title: str, text: str, ok: bool) -> HTMLResponse:
    """The page Google sends the browser back to: in the app's own look, light or dark."""
    icon = (f'<div class="icon" aria-hidden="true"><svg width="26" height="26" viewBox="0 0 24 24" fill="none" '
            f'stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">{_ICONS[ok]}</svg></div>')
    return HTMLResponse(
        f"<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(title)} · Budget Tracker</title><style>{_PAGE_STYLE}</style>"
        f"<main class='{'ok' if ok else 'bad'}'>{icon}<h1>{html.escape(title)}</h1><p>{html.escape(text)}</p>"
        f"<a href='/account-settings'>Back to Account settings</a><div class=brand>Budget Tracker</div></main></html>",
        status_code=200 if ok else 400)


@router.get("/callback", response_class=HTMLResponse)
def callback(state: str = "", code: str = "", error: str = "",
             google_signin_state: Optional[str] = fastapi.Cookie(default=None)):
    """Where Google sends this computer's browser back after the sign-in."""
    if not state or not secrets.compare_digest(google_signin_state or "", state):
        return _page("Not signed in", "This sign-in wasn't started in this browser. Start it from Account settings "
                     "here. Nothing was changed.", False)
    if error or not code:
        return _page("Not signed in", "Google said: " + (error or "no answer") + ". Nothing was changed.", False)
    try:
        account, text = google_signin.finish(state, code)
    except google_signin.SignInError as e:
        return _page("Not signed in", e.message, False)
    switched = google_switch.finish_signin(account)  # from a key, on Account settings
    try:
        made = new_sheets.give_new_sheets(account, google_signin.signed_in_as(account) or "", _sheets(text))
    except Exception:  # signed in all the same: the Sheets can be made from Account settings
        log.exception("Google sign-in: making the Sheets failed")
        return _page("Signed in, but the Sheets weren't made",
                     "Google didn't make them. Press Make their Sheets on Account settings to try again.", False)
    return _page("Signed in with Google",
                 f"{account} syncs with your Google account now"
                 + (" instead of its service account key. " if switched else ". ")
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
