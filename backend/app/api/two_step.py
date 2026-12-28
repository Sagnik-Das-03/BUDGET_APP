"""Two-step login (app/security/two_step.py) for an account, or for admin.

Changing it needs the account's login and its password (admin: the admin
password); turning it off also needs a code. A forgotten password can be
reset with a code, on this computer only."""
from typing import Optional

import fastapi
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.users import _require_admin, typed_password_ok
from app.security import one_login, two_step
from app.security.account_session import verify_token
from app.security.user_registry import ADMIN_USERNAME, MIN_PASSWORD_LENGTH, registry

router = APIRouter(prefix="/api/two_step", tags=["two-step login"])


class PasswordIn(BaseModel):
    password: str = Field(default="", max_length=128)


class CodeIn(BaseModel):
    code: str = Field(max_length=32)


class PasswordCodeIn(BaseModel):
    password: str = Field(default="", max_length=128)
    code: str = Field(max_length=32)


class ResetIn(BaseModel):
    code: str = Field(max_length=32)
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=128)


def require_code(who: str, code: Optional[str]) -> None:
    """After the password was right: with two-step on, the code too."""
    if not two_step.is_on(who):
        return
    if not code:
        raise HTTPException(401, two_step.CODE_NEEDED)
    try:
        ok = two_step.verify(who, code)
    except two_step.TooManyTries:
        raise HTTPException(429, two_step.TOO_MANY) from None
    if not ok:
        raise HTTPException(403, two_step.WRONG_CODE)


def _status(who: str) -> dict:
    return {"on": two_step.is_on(who), "recovery_left": two_step.recovery_left(who)}


def _own_account(name: str, cookie: Optional[str]) -> str:
    if not registry.account_exists(name):
        raise HTTPException(404, f"Account {name!r} not found")
    if verify_token(cookie) != name:
        raise HTTPException(403, f"Log in to account {name!r} first")
    return two_step.account(name)


def _account_password(name: str, typed: str) -> None:
    typed_password_ok(name, (registry.get_account(name) or {}).get("password_hash"), typed,
                      lambda: registry.verify_account_password(name, typed))


def _admin_here() -> None:
    from app.security.auth import is_admin_profile_active
    if not is_admin_profile_active():
        raise HTTPException(403, "Open the admin profile first.")


def _confirm(who: str, code: str) -> dict:
    try:
        return {"recovery_codes": two_step.confirm(who, code), **_status(who)}
    except two_step.TooManyTries:
        raise HTTPException(429, two_step.TOO_MANY) from None
    except ValueError as e:
        raise HTTPException(403, str(e)) from e


def _new_codes(who: str, code: str) -> dict:
    require_code(who, code)
    try:
        return {"recovery_codes": two_step.new_recovery_codes(who), **_status(who)}
    except ValueError as e:
        raise HTTPException(409, str(e)) from e


def _here_only(request: Request) -> None:
    if not one_login.trusted(request.client.host if request.client else None):
        raise HTTPException(403, "A password can be reset only on the computer the app runs on.")


def _reset_code(who: str, code: str) -> None:
    if not two_step.is_on(who):
        raise HTTPException(409, "Two-step login is off, so the password can't be reset with a code.")
    require_code(who, code)


# ---------- an account ----------

@router.get("/account/{name}")
def account_status(name: str, account_session: Optional[str] = fastapi.Cookie(default=None)):
    return _status(_own_account(name, account_session))


@router.post("/account/{name}/start")
def account_start(name: str, payload: PasswordIn, account_session: Optional[str] = fastapi.Cookie(default=None)):
    who = _own_account(name, account_session)
    _account_password(name, payload.password)
    if not (registry.get_account(name) or {}).get("password_hash"):
        raise HTTPException(409, "Set a password for this account first.")
    if two_step.is_on(who):
        raise HTTPException(409, "Two-step login is already on.")
    return two_step.begin(who, name)


@router.post("/account/{name}/confirm")
def account_confirm(name: str, payload: CodeIn, account_session: Optional[str] = fastapi.Cookie(default=None)):
    return _confirm(_own_account(name, account_session), payload.code)


@router.post("/account/{name}/off")
def account_off(name: str, payload: PasswordCodeIn, account_session: Optional[str] = fastapi.Cookie(default=None)):
    who = _own_account(name, account_session)
    _account_password(name, payload.password)
    require_code(who, payload.code)
    two_step.turn_off(who)
    return _status(who)


@router.post("/account/{name}/recovery")
def account_recovery(name: str, payload: PasswordCodeIn, account_session: Optional[str] = fastapi.Cookie(default=None)):
    who = _own_account(name, account_session)
    _account_password(name, payload.password)
    return _new_codes(who, payload.code)


@router.post("/account/{name}/reset")
def account_reset(name: str, payload: ResetIn, request: Request):
    """Forgot the password: a code from the app (or a recovery code) sets a
    new one. Every older login of the account ends."""
    _here_only(request)
    if not registry.account_exists(name):
        raise HTTPException(404, f"Account {name!r} not found")
    _reset_code(two_step.account(name), payload.code)
    registry.set_account_password(name, payload.new_password)
    return {"updated": True}


# ---------- admin ----------

@router.get("/admin")
def admin_status():
    _admin_here()
    return _status(two_step.ADMIN)


@router.post("/admin/start")
def admin_start(payload: PasswordIn):
    _admin_here()
    _require_admin(payload.password)
    if not registry.has_password(ADMIN_USERNAME):
        raise HTTPException(409, "Set an admin password first.")
    if two_step.is_on(two_step.ADMIN):
        raise HTTPException(409, "Two-step login is already on.")
    return two_step.begin(two_step.ADMIN, ADMIN_USERNAME)


@router.post("/admin/confirm")
def admin_confirm(payload: CodeIn):
    _admin_here()
    return _confirm(two_step.ADMIN, payload.code)


@router.post("/admin/off")
def admin_off(payload: PasswordCodeIn):
    _admin_here()
    _require_admin(payload.password)
    require_code(two_step.ADMIN, payload.code)
    two_step.turn_off(two_step.ADMIN)
    return _status(two_step.ADMIN)


@router.post("/admin/recovery")
def admin_recovery(payload: PasswordCodeIn):
    _admin_here()
    _require_admin(payload.password)
    return _new_codes(two_step.ADMIN, payload.code)


@router.post("/admin/reset")
def admin_reset(payload: ResetIn, request: Request):
    _here_only(request)
    _reset_code(two_step.ADMIN, payload.code)
    registry.set_password(ADMIN_USERNAME, payload.new_password)
    return {"updated": True}
