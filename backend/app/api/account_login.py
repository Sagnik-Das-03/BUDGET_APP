"""Login for an Account (see app/security/user_registry.py's accounts section) -
separate from `admin` and from a tenant's own legacy per-profile password,
and from the UNRELATED financial "Account" concept in app/api/accounts.py
(Primary/Savings, a dimension on Transaction - this is a login, that's a
money bucket; they just happen to share the English word). Logging in here
is what lets the frontend switch between every tenant an account owns with
no further password prompt (app/api/users.py's activate_user checks the
session cookie this sets, not a per-tenant password, for any tenant with an
`account` field)."""
import uuid
from pathlib import Path
from typing import Literal, Optional

import fastapi
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from app.money import currency
from app.security import keys, one_login, two_step
from app.api.two_step import require_code
from app.security.account_session import TOKEN_TTL_SECONDS, create_token, end_token, verify_token
from app.api.users import _require_admin, typed_password_ok
from app.api.devices import describe
from app.core.db import create_empty_db, db_file_size, delete_db_file, session_for
from app.imports.demo_data import seed_demo_data
from app.repositories.accounts import AccountRepository
from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
from app.repositories.categories import CategoryRepository
from app.sync import scheduler
from app.security.user_registry import MIN_PASSWORD_LENGTH, registry

router = APIRouter(prefix="/api/account", tags=["account"])

ACCOUNT_COOKIE = one_login.ACCOUNT_COOKIE


class AccountLoginIn(BaseModel):
    username: str
    password: str = ""
    code: str = Field(default="", max_length=32)  # two-step login (app/api/two_step.py)


class AccountSetPasswordIn(BaseModel):
    old_password: Optional[str] = None
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)


class AccountListEntry(BaseModel):
    username: str
    deleted_at: Optional[str] = None
    google: str = "key"  # how it reaches Google Sheets: "key" or "signin" (Admin shows it)
    phone_key: bool = False  # it has the phone's view-only key (for a "signin" account, a badge on Admin)


class CreateAccountIn(BaseModel):
    username: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    admin_password: Optional[str] = None
    google: Literal["key", "signin"] = "key"  # how its profiles reach Google Sheets, chosen once here


class RenameAccountIn(BaseModel):
    new_username: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    admin_password: Optional[str] = None


class CreateTenantIn(BaseModel):
    username: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    seed_demo_data: bool = False
    # All optional (Account settings > Add a profile): left out, the currency
    # is the account's, the colour automatic and there's no Sheet yet.
    currency: Optional[str] = Field(default=None, max_length=8)
    color: Optional[str] = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")
    spreadsheet_id: str = Field(default="", max_length=200, pattern=r"^[A-Za-z0-9_-]*$")


class TenantCreatedOut(BaseModel):
    username: str
    db_size_bytes: int


class TenantOut(BaseModel):
    username: str
    is_active: bool
    color: Optional[str] = None  # picked in Settings > My profiles; None: automatic
    color_slot: Optional[int] = None  # a palette place picked before v1.32


class AccountOut(BaseModel):
    username: str
    has_password: bool
    tenants: list[TenantOut]
    google: str = "key"  # "key" or "signin" (registry.add_account)
    tab_token: Optional[str] = None  # this computer: the tab keeps its own login (one_login.with_tab_account)


def _account_out(username: str) -> AccountOut:
    active = registry.get_active()
    account = registry.get_account(username)
    tenants = [
        TenantOut(username=u["username"], is_active=u["username"] == active, color=u.get("color"),
                  color_slot=u.get("color_slot"))
        for u in registry.tenants_for_account(username)
    ]
    return AccountOut(username=username, has_password=bool(account and account.get("password_hash")), tenants=tenants,
                      google=registry.google_way(username))


@router.get("", response_model=list[AccountListEntry])
def list_accounts(include_deleted: bool = False):
    """Just names, no password hashes - same low sensitivity tier as
    GET /api/users (every tenant's name), which this sits right next to on
    the new /login screen. include_deleted is for Admin's trash view only -
    a soft-deleted account is otherwise invisible everywhere (login, the
    switcher, this listing by default) without being gone."""
    return [
        AccountListEntry(username=a["username"], deleted_at=a.get("deleted_at"), google=registry.google_way(a["username"]),
                         phone_key=keys.account_key(a["username"], "reader") is not None)
        for a in registry.list_accounts(include_deleted=include_deleted)
    ]


@router.post("", response_model=AccountListEntry)
def create_account(payload: CreateAccountIn):
    """Admin creates the Account itself - a brand new Account starts with
    no tenants and no password (open, same "set one later" convention as
    everywhere else); its owner adds their own profiles via
    POST /{username}/tenants below, once logged in, rather than admin
    creating those directly."""
    _require_admin(payload.admin_password)
    if registry.get_account(payload.username, include_deleted=True):
        raise HTTPException(
            409, f"Account {payload.username!r} already exists (possibly in the trash - restore or permanently delete it first)",
        )
    if payload.google == "signin":
        from app.security import google_signin
        if google_signin.read_client() is None:
            raise HTTPException(409, "Upload the Google sign-in client first (Admin > Google sign-in).")
    registry.add_account(payload.username, google=payload.google)
    return AccountListEntry(username=payload.username)


@router.post("/{username}/rename")
def rename_account(username: str, payload: RenameAccountIn):
    """Admin-gated, same tier as create - renaming the LOGIN, not any one
    profile (see app/api/users.py's rename_user for that, gated by the
    account's own login instead). registry.rename_account() also rewrites
    every tenant's `account` field so none of them are silently orphaned."""
    _require_admin(payload.admin_password)
    if not registry.account_exists(username):
        raise HTTPException(404, f"Account {username!r} not found")
    try:
        registry.rename_account(username, payload.new_username)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    keys.rename_account_keys(username, payload.new_username)
    two_step.rename(two_step.account(username), two_step.account(payload.new_username))
    return {"renamed": True, "username": payload.new_username}


@router.post("/{username}/tenants", response_model=TenantCreatedOut)
def create_tenant(username: str, payload: CreateTenantIn, account_session: Optional[str] = fastapi.Cookie(default=None)):
    """The account owner adding their OWN new profile, once logged in - not
    an admin action at all. No password on the new tenant (the account's
    own login already gates switching into it - see activate_user), unlike
    the admin-only, account-less create_user() in app/api/users.py this
    otherwise mirrors (same empty-db bootstrap)."""
    if verify_token(account_session) != username:
        raise HTTPException(403, f"Log in to account {username!r} first")
    if any(u["username"] == payload.username for u in registry.list_users(include_trashed=True)):
        raise HTTPException(409, f"User {payload.username!r} already exists")
    if payload.currency and payload.currency not in currency.CURRENCIES:
        raise HTTPException(400, f"Unknown currency {payload.currency!r}")
    if payload.spreadsheet_id:
        owner = scheduler.sheet_owner(payload.username, payload.spreadsheet_id)
        if owner:
            raise HTTPException(409, f"This Sheet belongs to the profile {owner}. Each profile needs its own Sheet.")

    db_file = f"{uuid.uuid4().hex}.db"
    create_empty_db(db_file)
    with session_for(db_file) as session:
        try:
            CategoryRepository(session).ensure_defaults()
            AccountRepository(session).ensure_default()
            currency.set_in(session, payload.currency or currency.for_new_profile(username).code)
            if payload.spreadsheet_id:
                AppSettingRepository(session).set(SPREADSHEET_ID_KEY, payload.spreadsheet_id)
            if payload.seed_demo_data:
                seed_demo_data(session)
            session.commit()
        except Exception:
            session.rollback()
            raise

    registry.add_user(payload.username, db_file)
    registry.set_tenant_account(payload.username, username)
    if payload.spreadsheet_id:
        registry.set_spreadsheet_id(payload.username, payload.spreadsheet_id)
    if payload.color:
        registry.set_color(payload.username, payload.color)
    keys.apply_account_keys(username)  # the account's keys, from the start
    return TenantCreatedOut(username=payload.username, db_size_bytes=db_file_size(db_file))


@router.delete("/{username}")
def delete_account(username: str, admin_password: Optional[str] = fastapi.Body(default=None, embed=True)):
    """Admin-gated, same tier as create/rename - a SOFT delete (see
    UserRegistry.soft_delete_account): hides the account from login/the
    switcher/normal listings, but touches no tenant file at all, so it's
    fully recoverable with restore() below. Refuses if the account owns the
    currently active profile, for the same reason a hard delete would:
    hiding it out from under a session still pointed at one of its tenants
    would leave that session in a confusing state."""
    _require_admin(admin_password)
    if not registry.account_exists(username):
        raise HTTPException(404, f"Account {username!r} not found")
    tenants = registry.tenants_for_account(username)
    active = registry.get_active()
    if any(t["username"] == active for t in tenants):
        raise HTTPException(409, "Can't delete an account with the currently active profile - switch to another profile first")

    registry.soft_delete_account(username)
    return {"deleted": True}


@router.post("/{username}/restore")
def restore_account(username: str, admin_password: Optional[str] = fastapi.Body(default=None, embed=True)):
    _require_admin(admin_password)
    if not registry.get_account(username, include_deleted=True):
        raise HTTPException(404, f"Account {username!r} not found")
    registry.restore_account(username)
    return {"restored": True}


@router.delete("/{username}/permanent")
def permanently_delete_account(username: str, admin_password: Optional[str] = fastapi.Body(default=None, embed=True)):
    """The actual irreversible step - deletes every profile this account
    owns (each one's .db file, same as app/api/users.py's single-tenant
    delete_user) and the account entry itself. Only allowed on an account
    that's ALREADY in the trash (soft-deleted first) - same two-step shape
    as permanently deleting a transaction, so this can never be reached by
    a single accidental click."""
    _require_admin(admin_password)
    account = registry.get_account(username, include_deleted=True)
    if not account:
        raise HTTPException(404, f"Account {username!r} not found")
    if not account.get("deleted_at"):
        raise HTTPException(409, "Soft-delete this account first, then permanently delete it from the trash")

    tenants = registry.tenants_for_account(username, include_trashed=True)
    for t in tenants:
        delete_db_file(t["db_file"])
        registry.remove_user(t["username"])
    for role in keys.ROLES:
        path = keys.account_key(username, role)
        if path:
            Path(path).unlink(missing_ok=True)
    registry.remove_account(username)
    two_step.turn_off(two_step.account(username))
    return {"deleted": True, "profiles_deleted": len(tenants)}


@router.post("/login", response_model=AccountOut)
def login(payload: AccountLoginIn, request: Request, response: Response):
    host = request.client.host if request.client else None
    try:
        one_login.check(host, payload.username)
    except one_login.TooManyTries:
        raise HTTPException(429, one_login.TOO_MANY) from None
    if not registry.account_exists(payload.username):
        one_login.wrong(host, payload.username)
        raise HTTPException(404, f"Account {payload.username!r} not found")
    if one_login.other_device() and not one_login.fit_for_other_devices(
            (registry.get_account(payload.username) or {}).get("password_hash"), payload.password):
        raise HTTPException(403, "Set your own password for this account on the computer first.")
    if not registry.verify_account_password(payload.username, payload.password):
        one_login.wrong(host, payload.username)
        raise HTTPException(403, "Incorrect password")
    require_code(two_step.account(payload.username), payload.code)
    one_login.right(host)
    token = create_token(payload.username, *describe(request))
    # Not Secure=True - this app is served over plain http:// on localhost/
    # LAN by default (see docs/phone.md), and Secure would silently stop the
    # browser from ever sending the cookie back there at all.
    response.set_cookie(ACCOUNT_COOKIE, token, httponly=True, samesite="lax", max_age=TOKEN_TTL_SECONDS)
    out = _account_out(payload.username)
    if one_login.trusted(host):
        out.tab_token = token
    return out


@router.post("/logout")
def logout(request: Request, response: Response):
    # This login ends here, not only in this browser: a copy of the cookie
    # (or this tab's own token) no longer counts either.
    end_token(request.cookies.get(ACCOUNT_COOKIE))
    end_token(request.headers.get(one_login.ACCOUNT_HEADER))
    end_token(request.cookies.get(one_login.PROFILE_COOKIE))
    response.delete_cookie(ACCOUNT_COOKIE)
    response.delete_cookie(one_login.PROFILE_COOKIE)
    return {"logged_out": True}


@router.get("/tab")
def tab(request: Request, account_session: Optional[str] = fastapi.Cookie(default=None)):
    """A new tab of this computer keeps the account it opened in: its own
    login from now on, whichever account another tab logs into later."""
    account = verify_token(account_session)
    if not one_login.trusted(request.client.host if request.client else None) \
            or not account or not registry.account_exists(account):
        raise HTTPException(401, "Not logged in")
    return {"token": create_token(account, joins=account_session)}


@router.get("/me", response_model=AccountOut)
def me(account_session: Optional[str] = fastapi.Cookie(default=None)):
    account = verify_token(account_session)
    if not account or not registry.account_exists(account):
        raise HTTPException(401, "Not logged in")
    return _account_out(account)


@router.post("/{username}/set_password")
def set_password(username: str, payload: AccountSetPasswordIn, request: Request, response: Response):
    if not registry.account_exists(username):
        raise HTTPException(404, f"Account {username!r} not found")
    old = payload.old_password or ""
    typed_password_ok(username, (registry.get_account(username) or {}).get("password_hash"), old,
                      lambda: registry.verify_account_password(username, old), wrong="Incorrect current password")
    was_logged_in = verify_token(request.cookies.get(ACCOUNT_COOKIE)) == username
    registry.set_account_password(username, payload.new_password)  # ends every older login
    out = {"updated": True}
    if was_logged_in:  # but not the one that just changed it
        token = create_token(username, *describe(request))
        response.set_cookie(ACCOUNT_COOKIE, token, httponly=True, samesite="lax", max_age=TOKEN_TTL_SECONDS)
        if one_login.trusted(request.client.host if request.client else None):
            out["tab_token"] = token
    return out
