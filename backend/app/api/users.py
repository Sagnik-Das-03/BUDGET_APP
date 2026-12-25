import uuid
from typing import Optional

from fastapi import APIRouter, Body, Cookie, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.security import one_login
from app.security.account_session import TOKEN_TTL_SECONDS, verify_token
from app.core.config import settings
from app.core.db import create_empty_db, db_file_size, delete_db_file, session_for, switch_active_db
from app.imports.demo_data import seed_demo_data
from app.money import transfers
from app.models import Transaction
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.sheets.adapter import GoogleSheetsService
from app.sync.reports import apply_password_resets_from_backup
from app.sync.scheduler import publish_viewer_manifest
from app.security.user_registry import ADMIN_USERNAME, registry

router = APIRouter(prefix="/api/users", tags=["users"])


class UserOut(BaseModel):
    username: str
    is_active: bool
    # On this computer, opening a profile gives the tab its own token: the tab
    # sends it back (X-Profile-Token) and keeps this profile while others move.
    tab_token: Optional[str] = None
    db_size_bytes: int
    has_password: bool
    tags: list[str] = []
    # None for admin and any other account-less tenant (still gated by its
    # own has_password, exactly as before) - set for a tenant that belongs
    # to an Account instead (see app/security/user_registry.py's set_tenant_account),
    # which the frontend uses to show "log into this account" rather than a
    # per-tenant password prompt.
    account: Optional[str] = None
    # Set here so the frontend never compares usernames to "admin" itself.
    is_admin: bool = False


class CreateUserIn(BaseModel):
    username: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    password: str = Field(min_length=4, max_length=128)
    seed_demo_data: bool = False
    # Only required/checked once an "admin" user exists AND has a password of
    # its own set - see _require_admin(). Bootstrapping a fresh install (no
    # admin yet, or an admin with no password configured) stays open, the
    # same "not locked until deliberately configured" rule as user passwords.
    admin_password: Optional[str] = None


class ActivateIn(BaseModel):
    password: Optional[str] = None


class SetPasswordIn(BaseModel):
    old_password: Optional[str] = None
    new_password: str = Field(min_length=4, max_length=128)


class RenameUserIn(BaseModel):
    new_username: str = Field(min_length=1, max_length=32, pattern=r"^[A-Za-z0-9_-]+$")
    admin_password: Optional[str] = None


class SetTagsIn(BaseModel):
    tags: list[str] = Field(default_factory=list, max_length=20)


class UserStatOut(BaseModel):
    username: str
    is_active: bool
    db_size_bytes: int
    transaction_count: int
    has_password: bool
    tags: list[str] = []
    account: Optional[str] = None
    is_admin: bool = False


class UserStatsOut(BaseModel):
    total_users: int
    total_size_bytes: int
    total_transactions: int
    users_with_password: int
    users: list[UserStatOut]


def typed_password_ok(name: str, password_hash: Optional[str], typed: str, verify,
                      wrong: str = "Incorrect password") -> None:
    """A password typed to change something. From another device on the
    Wi-Fi it never counts while there is no password yet or only the setup
    one (one_login.fit_for_other_devices), and wrong ones are limited like
    at login. This computer keeps "no password yet = open"."""
    if one_login.other_device():
        if not one_login.fit_for_other_devices(password_hash, typed):
            raise HTTPException(403, "Set your own password for this on the computer first.")
        try:
            one_login.check(one_login.host(), name)
        except one_login.TooManyTries:
            raise HTTPException(429, one_login.TOO_MANY) from None
    if not verify():
        if one_login.other_device():
            one_login.wrong(one_login.host(), name)
        raise HTTPException(403, wrong)
    if one_login.other_device():
        one_login.right(one_login.host())


def _require_admin(admin_password: Optional[str]) -> None:
    """Gates user create/delete to whoever knows the admin account's
    password - independent of which profile happens to be active right now,
    since switching profiles just to perform an admin action would be
    backwards. Open (no check) until an "admin" user actually exists and has
    a password set - see the module docstring in user_registry.py for why
    that's the right default for a personal app being retrofitted with this,
    rather than locking out a setup that never configured it."""
    admin_hash = (registry.get_user(ADMIN_USERNAME) or {}).get("password_hash")
    if admin_hash and not admin_password:
        raise HTTPException(403, "Admin password required")
    typed_password_ok(ADMIN_USERNAME, admin_hash, admin_password or "",
                      lambda: not admin_hash or registry.verify_password(ADMIN_USERNAME, admin_password),
                      wrong="Incorrect admin password")


def _to_out(entry: dict, active: str) -> UserOut:
    return UserOut(
        username=entry["username"], is_active=entry["username"] == active,
        db_size_bytes=db_file_size(entry["db_file"]), has_password=bool(entry.get("password_hash")),
        tags=entry.get("tags", []), account=entry.get("account"),
        is_admin=entry["username"] == ADMIN_USERNAME,
    )


@router.get("/tab")
def tab_token():
    """For a tab of this computer's browser that hasn't opened a profile yet:
    a token for the profile it shows now, so it stays there."""
    active = registry.get_active()
    return {"profile": active, "token": None if one_login.other_device() or not active
            else one_login.profile_token(active)}


@router.get("", response_model=list[UserOut])
def list_users():
    active = registry.get_active()
    return [_to_out(u, active) for u in registry.list_users()]


@router.get("/stats", response_model=UserStatsOut)
def user_stats():
    """Admin view: per-user disk usage and transaction count, plus top-level
    totals - each user's count comes from a throwaway session against their
    own file, not the currently active one."""
    active = registry.get_active()
    users = registry.list_users()
    out = []
    for u in users:
        with session_for(u["db_file"]) as session:
            count = session.scalar(
                select(func.count()).select_from(Transaction).where(Transaction.deleted_at.is_(None))
            ) or 0
        out.append(UserStatOut(
            username=u["username"], is_active=u["username"] == active,
            db_size_bytes=db_file_size(u["db_file"]), transaction_count=count,
            has_password=bool(u.get("password_hash")), tags=u.get("tags", []),
            account=u.get("account"), is_admin=u["username"] == ADMIN_USERNAME,
        ))
    return UserStatsOut(
        total_users=len(out), total_size_bytes=sum(u.db_size_bytes for u in out),
        total_transactions=sum(u.transaction_count for u in out),
        # A profile under an account is protected by the account's password.
        users_with_password=sum(
            1 for u in out
            if u.has_password or (u.account and (registry.get_account(u.account) or {}).get("password_hash"))
        ),
        users=out,
    )


@router.post("", response_model=UserOut)
def create_user(payload: CreateUserIn):
    _require_admin(payload.admin_password)
    if registry.exists(payload.username):
        raise HTTPException(409, f"User {payload.username!r} already exists")

    # Opaque, never derived from the username - renaming a user (see
    # rename_user below) only ever touches the registry's display name,
    # never a file on disk, and a username collision after a rename/delete
    # can never collide with an old file left over from a different user.
    db_file = f"{uuid.uuid4().hex}.db"
    # Seeded via a throwaway engine bound to the new file - this must NOT
    # touch the currently active user's engine/session, since creating a
    # user is not the same as switching into it.
    create_empty_db(db_file)
    with session_for(db_file) as session:
        try:
            CategoryRepository(session).ensure_defaults()
            AccountRepository(session).ensure_default()
            if payload.seed_demo_data:
                seed_demo_data(session)
            session.commit()
        except Exception:
            session.rollback()
            raise

    registry.add_user(payload.username, db_file, payload.password)
    publish_viewer_manifest()
    return UserOut(
        username=payload.username, is_active=registry.get_active() == payload.username,
        db_size_bytes=db_file_size(db_file), has_password=True,
        is_admin=payload.username == ADMIN_USERNAME,
    )


@router.post("/{username}/activate", response_model=UserOut)
def activate_user(
    username: str, request: Request, response: Response, payload: ActivateIn = ActivateIn(),
    account_session: Optional[str] = Cookie(default=None),
):
    db_file = registry.get_db_file(username)
    if not db_file:
        raise HTTPException(404, f"User {username!r} not found")
    host = request.client.host if request.client else None

    # A tenant that belongs to an Account is gated by that account's own
    # login (see app/security/account_session.py) instead of a per-tenant password -
    # set_tenant_account() already clears password_hash on assignment, so
    # falling through to verify_password for one of these would always
    # succeed with an EMPTY password (same "no password = open" rule a
    # brand new account-less profile gets), silently bypassing the account
    # login entirely.
    owning_account = registry.account_for_tenant(username)
    if owning_account:
        if verify_token(account_session) != owning_account:
            raise HTTPException(403, f"Log in to account {owning_account!r} first")
    else:
        if one_login.other_device() and not one_login.fit_for_other_devices(
                (registry.get_user(username) or {}).get("password_hash"), payload.password or ""):
            raise HTTPException(403, "Set your own password for this profile on the computer first.")
        try:
            one_login.check(host, username)
        except one_login.TooManyTries:
            raise HTTPException(429, one_login.TOO_MANY) from None
        if not registry.verify_password(username, payload.password or ""):
            one_login.wrong(host, username)
            raise HTTPException(403, "Incorrect password")
        one_login.right(host)
    if one_login.other_device():
        # Another device opens it for itself; this computer's open profile stays.
        response.set_cookie(one_login.PROFILE_COOKIE, one_login.profile_token(username),
                            httponly=True, samesite="lax", max_age=TOKEN_TTL_SECONDS)
        return UserOut(
            username=username, is_active=True, db_size_bytes=db_file_size(db_file),
            has_password=registry.has_password(username), account=owning_account,
        )
    # Registry updated BEFORE switching the live engine: switch_active_db()
    # triggers scheduler.reload_for_active_user(), which reads
    # registry.get_active() to decide things like the legacy-spreadsheet-id
    # migration - if that still pointed at the OLD user, the new user's
    # settings would load incorrectly (this was a real bug: the migration
    # silently never fired when switching via this endpoint).
    registry.set_active(username)
    switch_active_db(db_file)
    return UserOut(
        username=username, is_active=True, db_size_bytes=db_file_size(db_file),
        has_password=registry.has_password(username), account=owning_account,
        tab_token=one_login.profile_token(username),
    )


@router.post("/{username}/set_password")
def set_password(username: str, payload: SetPasswordIn):
    if not registry.exists(username):
        raise HTTPException(404, f"User {username!r} not found")
    old = payload.old_password or ""
    typed_password_ok(username, (registry.get_user(username) or {}).get("password_hash"), old,
                      lambda: registry.verify_password(username, old), wrong="Incorrect current password")
    registry.set_password(username, payload.new_password)
    publish_viewer_manifest()
    return {"updated": True}


@router.post("/{username}/rename")
def rename_user(username: str, payload: RenameUserIn, account_session: Optional[str] = Cookie(default=None)):
    """Changes only the display name - the underlying db_file is an opaque
    identifier (see create_user() above) that never changes, so this is a
    pure registry edit, no file touched. "admin" itself can't be renamed -
    _require_admin()'s gate is hardcoded to that exact username
    (ADMIN_USERNAME), so renaming it would silently disable the gate for
    every future create/delete instead of erroring.

    Gated differently depending on who owns this tenant: one that belongs
    to an Account is renamed by logging into THAT account (same login that
    now gates switching into it at all - see activate_user), not by admin;
    renaming the account itself is a separate, admin-gated action (see
    app/api/account_login.py). An account-less tenant (just admin, in
    practice) falls back to the old admin-password gate."""
    if not registry.exists(username):
        raise HTTPException(404, f"User {username!r} not found")
    if username.lower() == ADMIN_USERNAME.lower():
        raise HTTPException(409, "The admin account can't be renamed")

    owning_account = registry.account_for_tenant(username)
    if owning_account:
        if verify_token(account_session) != owning_account:
            raise HTTPException(403, f"Log in to account {owning_account!r} first")
    else:
        _require_admin(payload.admin_password)

    try:
        registry.rename_user(username, payload.new_username)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    transfers.profile_renamed(username, payload.new_username)
    publish_viewer_manifest()
    return {"renamed": True, "username": payload.new_username}


@router.put("/{username}/tags")
def set_tags(username: str, payload: SetTagsIn, account_session: Optional[str] = Cookie(default=None)):
    """Free-form organizational labels only (e.g. "family", "work") - never
    read by any matching/filtering logic, purely for your own use in the
    Admin page, so unlike rename/delete this isn't gated by the admin
    password. Blanks are stripped and duplicates removed (see
    UserRegistry.set_tags); an empty list clears them entirely."""
    if not registry.exists(username):
        raise HTTPException(404, f"User {username!r} not found")
    # Another device: only the profile it has open, or its own account's.
    owner = registry.account_for_tenant(username)
    if one_login.other_device() and one_login.request_profile() != username \
            and (not owner or verify_token(account_session) != owner):
        raise HTTPException(403, "Only the account a profile belongs to can change its tags.")
    registry.set_tags(username, payload.tags)
    publish_viewer_manifest()  # the phone takes them from there
    return {"tags": registry.get_user(username).get("tags", [])}


@router.post("/{username}/clear_password")
def clear_password(username: str, admin_password: Optional[str] = Body(default=None, embed=True)):
    """Admin's password-RESET for a user who forgot theirs - gated by the
    admin account's own password (same check as create/delete), not by
    knowing the target user's old password like set_password requires."""
    _require_admin(admin_password)
    if not registry.exists(username):
        raise HTTPException(404, f"User {username!r} not found")
    registry.clear_password(username)
    publish_viewer_manifest()
    return {"updated": True}


@router.delete("/{username}")
def delete_user(username: str, admin_password: Optional[str] = Body(default=None, embed=True)):
    _require_admin(admin_password)
    db_file = registry.get_db_file(username)
    if not db_file:
        raise HTTPException(404, f"User {username!r} not found")
    if registry.get_active() == username:
        raise HTTPException(409, "Can't delete the currently active user - switch to another user first")
    if len(registry.list_users()) <= 1:
        raise HTTPException(409, "Can't delete the last remaining user")

    # File first, registry second - if the file can't be deleted (e.g. a
    # lingering lock), the user stays visible and deletable rather than
    # becoming an orphaned file with no registry entry pointing at it.
    delete_db_file(db_file)
    registry.remove_user(username)
    publish_viewer_manifest()
    return {"deleted": True}


@router.post("/reset_passwords_from_sheets")
def reset_passwords_from_sheets():
    """Password reset via Sheets, not a password: clear a user's Password
    Hash cell in the "Registry Backup" tab (see app/sync/reports.py's
    apply_password_resets_from_backup) and call this - it clears that
    password locally too, same effect as clear_password() above but reached
    without knowing ANY password. Deliberately not gated by _require_admin()
    - that's the exact lock this exists to recover from when it's ADMIN's
    own password that's forgotten (clear_password on admin itself needs
    admin's current password, which is the one thing you don't have). The
    real gate is edit access to the backup spreadsheet, same trust level as
    the equivalent `reset-passwords` CLI command."""
    if not settings.viewer_manifest_spreadsheet_id:
        raise HTTPException(503, "VIEWER_MANIFEST_SPREADSHEET_ID is not set in .env - nothing to read resets from.")
    if not settings.google_service_account_key_path:
        raise HTTPException(503, "GOOGLE_SERVICE_ACCOUNT_KEY_PATH is not set in .env - can't read the backup.")
    sheets = GoogleSheetsService(settings.google_service_account_key_path)
    reset = apply_password_resets_from_backup(sheets, settings.viewer_manifest_spreadsheet_id)
    if reset:
        publish_viewer_manifest()
    return {"reset": reset}
