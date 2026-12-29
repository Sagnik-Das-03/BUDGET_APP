"""Switching the logged-in account between a Google key and Google sign-in
(app/sync/google_switch.py), on Account settings. Both ways need the
account's password and, when it's on, its two-step code."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.account_view import logged_in_account
from app.api.two_step import require_code
from app.api.users import typed_password_ok
from app.security import google_signin, keys, one_login, two_step
from app.security.credentials_crypto import read_service_account_text
from app.security.user_registry import registry
from app.sheets.adapter import GoogleSheetsService
from app.sync import google_switch

router = APIRouter(prefix="/api/google_switch", tags=["google"])


class ProveIn(BaseModel):
    password: str = Field(default="", max_length=128)
    code: str = Field(default="", max_length=32)


class ToKeyIn(ProveIn):
    key: str = Field(min_length=2, max_length=20000)  # the service account key file's text


def _sheets(text: str):
    """A Sheets service with this key or sign-in (replaced in tests)."""
    return GoogleSheetsService(key_text=text)


def _prove(account: str, payload: ProveIn, request: Request) -> None:
    if not one_login.trusted(request.client.host if request.client else None):
        raise HTTPException(403, "Switch on the computer the app runs on.")
    typed_password_ok(account, (registry.get_account(account) or {}).get("password_hash"), payload.password,
                      lambda: registry.verify_account_password(account, payload.password))
    require_code(two_step.account(account), payload.code)


@router.get("")
def show(account: str = Depends(logged_in_account)):
    return {"account": account, "way": registry.google_way(account),
            "client_configured": google_signin.read_client() is not None,
            "signed_in_as": google_signin.signed_in_as(account),
            "same_google": google_signin.same_google(account),
            "pending": google_switch.signin_pending(account),
            "profiles": google_switch.profiles(account)}


@router.post("/to_signin")
def to_signin(payload: ProveIn, request: Request, account: str = Depends(logged_in_account)):
    """Syncs every profile; then Account settings opens Google's sign-in
    (POST /api/google/start), which finishes the switch when it comes back."""
    _prove(account, payload, request)
    try:
        return {"synced": google_switch.start_signin(account)}
    except google_switch.NotReady as e:
        raise HTTPException(409, e.text) from None


@router.post("/cancel")
def cancel(account: str = Depends(logged_in_account)):
    google_switch.cancel_signin(account)
    return {"pending": False}


@router.post("/to_key")
def to_key(payload: ToKeyIn, request: Request, account: str = Depends(logged_in_account)):
    _prove(account, payload, request)
    path = keys.account_key(account, "writer")
    if not path or google_signin.signed_in_as(account) is None:
        raise HTTPException(409, "Sign in with Google again first: the Sheets are shared with the key through it.")
    try:
        moved = google_switch.to_key(account, payload.key, _sheets(read_service_account_text(path)), _sheets)
    except google_switch.NotReady as e:
        raise HTTPException(409, e.text) from None
    return {"moved": moved, "way": registry.google_way(account)}
