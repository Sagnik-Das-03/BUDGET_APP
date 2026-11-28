"""Login for an Account (see app/user_registry.py's accounts section) -
separate from `admin` and from a tenant's own legacy per-profile password,
and from the UNRELATED financial "Account" concept in app/api/accounts.py
(Primary/Savings, a dimension on Transaction - this is a login, that's a
money bucket; they just happen to share the English word). Logging in here
is what lets the frontend switch between every tenant an account owns with
no further password prompt (app/api/users.py's activate_user checks the
session cookie this sets, not a per-tenant password, for any tenant with an
`account` field)."""
from typing import Optional

import fastapi
from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel

from app.account_session import TOKEN_TTL_SECONDS, create_token, verify_token
from app.sync.scheduler import publish_viewer_manifest
from app.user_registry import registry

router = APIRouter(prefix="/api/account", tags=["account"])

ACCOUNT_COOKIE = "account_session"


class AccountLoginIn(BaseModel):
    username: str
    password: str = ""


class AccountSetPasswordIn(BaseModel):
    old_password: Optional[str] = None
    new_password: str


class TenantOut(BaseModel):
    username: str
    is_active: bool


class AccountOut(BaseModel):
    username: str
    has_password: bool
    tenants: list[TenantOut]


def _account_out(username: str) -> AccountOut:
    active = registry.get_active()
    account = registry.get_account(username)
    tenants = [
        TenantOut(username=u["username"], is_active=u["username"] == active)
        for u in registry.tenants_for_account(username)
    ]
    return AccountOut(username=username, has_password=bool(account and account.get("password_hash")), tenants=tenants)


@router.post("/login", response_model=AccountOut)
def login(payload: AccountLoginIn, response: Response):
    if not registry.account_exists(payload.username):
        raise HTTPException(404, f"Account {payload.username!r} not found")
    if not registry.verify_account_password(payload.username, payload.password):
        raise HTTPException(403, "Incorrect password")
    token = create_token(payload.username)
    # Not Secure=True - this app is served over plain http:// on localhost/
    # LAN by default (see README), and Secure would silently stop the
    # browser from ever sending the cookie back there at all.
    response.set_cookie(ACCOUNT_COOKIE, token, httponly=True, samesite="lax", max_age=TOKEN_TTL_SECONDS)
    return _account_out(payload.username)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(ACCOUNT_COOKIE)
    return {"logged_out": True}


@router.get("/me", response_model=AccountOut)
def me(account_session: Optional[str] = fastapi.Cookie(default=None)):
    account = verify_token(account_session)
    if not account or not registry.account_exists(account):
        raise HTTPException(401, "Not logged in")
    return _account_out(account)


@router.post("/{username}/set_password")
def set_password(username: str, payload: AccountSetPasswordIn):
    if not registry.account_exists(username):
        raise HTTPException(404, f"Account {username!r} not found")
    if not registry.verify_account_password(username, payload.old_password or ""):
        raise HTTPException(403, "Incorrect current password")
    registry.set_account_password(username, payload.new_password)
    # Every tenant this account owns is published to Android's manifest
    # using THIS password now (see app/sync/reports.py's
    # regenerate_viewer_manifest) - republish immediately rather than
    # waiting for some other, unrelated admin action to trigger it.
    publish_viewer_manifest()
    return {"updated": True}
