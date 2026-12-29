import functools
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional

import yaml

from app.core import paths

logger = logging.getLogger(__name__)

REGISTRY_PATH = paths.REGISTRY
# Where this file used to live, back when it was JSON - _load() migrates it
# once, in place, the first time this runs after the switch (see _load's
# docstring), then renames the original aside as a .bak rather than deleting
# it outright.
_LEGACY_JSON_PATH = paths.REGISTRY_JSON
_USERNAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_PBKDF2_ITERATIONS = 200_000
ADMIN_USERNAME = "admin"


# Every change reads the whole file, edits it and writes it back, from
# request threads and from Sheets sync alike: one at a time, or one of two
# changes is lost. Reads take it too, so a write never replaces the file
# while this process has it open (Windows refuses that).
_lock = threading.RLock()


def _writes(method):
    """A method that changes the registry: its read, edit and write happen
    under the lock, as one step."""
    @functools.wraps(method)
    def locked(self, *args, **kwargs):
        with _lock:
            return method(self, *args, **kwargs)
    return locked


def _hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return f"{salt.hex()}:{digest.hex()}"


def _verify_password(password: str, stored: str) -> bool:
    salt_hex, _, digest_hex = stored.partition(":")
    if not salt_hex or not digest_hex:
        return False
    salt = bytes.fromhex(salt_hex)
    expected = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, _PBKDF2_ITERATIONS)
    return hmac.compare_digest(expected.hex(), digest_hex)


MIN_PASSWORD_LENGTH = 8  # for a new password; ones set before still work
GOOGLE_WAYS = ("key", "signin")  # how an account's profiles reach Google Sheets


def _end_logins(name: str, account: bool = False, profiles: tuple | list = ()) -> None:
    """A new password ends the logins made with the old one, on every browser
    and device: the account's own, and its profiles opened on other devices.
    Here, in the one place every password change goes through (Settings, the
    command line), so none can forget it."""
    from app.security.account_session import PROFILE_PREFIX, end_logins
    names = [PROFILE_PREFIX + p for p in profiles] + [name if account else PROFILE_PREFIX + name]
    end_logins(*names)


class UserRegistry:
    """Maps a username to its own SQLite file (user-level isolation - each
    user is a completely separate database, not rows scoped by a user_id).
    Backed by a small YAML file rather than a database table, since it has to
    be readable before any database engine exists yet (it's what decides
    which file that engine points at).

    Each entry may carry a `password_hash` (PBKDF2-HMAC-SHA256, salted - never
    the plaintext password, never a fixed/global salt). A user created without
    a password has no `password_hash` key at all and `verify_password` treats
    that as "no password required yet" - this is a personal, single-machine
    app being retrofitted with per-profile passwords, not a fresh multi-tenant
    system, so already-existing profiles must keep working exactly as before
    until their owner deliberately sets a password via Settings."""

    def __init__(self, path: Path = REGISTRY_PATH):
        self.path = path
        self._active_resolver: Optional[Callable[[], Optional[str]]] = None
        # Called with the new contents after every write: app/core/db.py
        # keeps each profile's entry in its own database with it
        # (app/security/registry_copy.py), to rebuild this file from.
        self.after_save: Optional[Callable[[dict], None]] = None

    def _exists(self) -> bool:
        """Whether a registry already exists in EITHER format - used by
        ensure_admin_exists() (and anywhere else that needs "is this a fresh
        install") so a not-yet-migrated legacy JSON file is never mistaken
        for a fresh install just because self.path (the new YAML location)
        doesn't exist yet. A real incident, not hypothetical: without this,
        ensure_admin_exists() bootstrapped a bare admin-only YAML registry
        right next to a fully populated, still-untouched legacy JSON one,
        the moment anything called it before _load() had a chance to
        migrate - see _load()'s own migration branch below."""
        return self.path.exists() or (self.path == REGISTRY_PATH and _LEGACY_JSON_PATH.exists())

    def _load(self) -> dict:
        with _lock:
            return self._read()

    def _read(self) -> dict:
        if not self.path.exists():
            if self.path == REGISTRY_PATH and _LEGACY_JSON_PATH.exists():
                # One-time migration from this file's old JSON format - load
                # the legacy file, rewrite it as YAML at the new path, and
                # rename the original aside so this never runs again but the
                # old content isn't silently lost either.
                data = json.loads(_LEGACY_JSON_PATH.read_text())
                data.setdefault("accounts", [])
                self._save(data)
                _LEGACY_JSON_PATH.rename(_LEGACY_JSON_PATH.with_name(_LEGACY_JSON_PATH.name + ".bak"))
                return data
            return {"active": None, "users": [], "accounts": []}
        data = yaml.safe_load(self.path.read_text()) or {}
        data.setdefault("active", None)
        data.setdefault("users", [])
        data.setdefault("accounts", [])
        return data

    def _save(self, data: dict) -> None:
        """Written next to it, then swapped in: a crash or power cut midway
        leaves the old file whole, never an empty one (which meant every
        profile gone from the app, its data in files nobody could name)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        with _lock:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.path)
            self.keep_copies(data)

    def keep_copies(self, data: Optional[dict] = None) -> None:
        """Hands the registry to after_save; a copy that can't be written
        never fails the change itself."""
        if self.after_save is None:
            return
        try:
            self.after_save(self._load() if data is None else data)
        except Exception:
            logger.exception("Couldn't keep the registry copies")

    def list_users(self, include_trashed: bool = False) -> list[dict]:
        """Profiles moved to the trash (trash_user) are left out unless asked
        for: nothing opens, syncs or sends them, but their names stay taken."""
        users = self._load()["users"]
        return users if include_trashed else [u for u in users if not u.get("trashed_at")]

    def set_active_resolver(self, fn: Optional[Callable[[], Optional[str]]]) -> None:
        """Lets a host decide who is active per REQUEST instead of per
        install. Several browsers can be logged in at once, each into its own
        profile, so a host answers from that browser's cookie (the phone:
        android/app/src/main/python/server.py; the desktop, for other devices:
        app/main.py); every route that asks "who is active" works unchanged."""
        self._active_resolver = fn

    def get_active(self) -> Optional[str]:
        if self._active_resolver is not None:
            return self._active_resolver()
        return self.stored_active()

    def stored_active(self) -> Optional[str]:
        """The profile open on this computer, whoever is asking."""
        return self._load().get("active")

    def get_db_file(self, username: str) -> Optional[str]:
        for u in self.list_users():
            if u["username"] == username:
                return u["db_file"]
        return None

    def get_user(self, username: str) -> Optional[dict]:
        return next((u for u in self.list_users() if u["username"] == username), None)

    def exists(self, username: str) -> bool:
        return any(u["username"] == username for u in self.list_users())

    def has_password(self, username: str) -> bool:
        u = self.get_user(username)
        return bool(u and u.get("password_hash"))

    def verify_password(self, username: str, password: str) -> bool:
        """True if the password matches, OR if this user has no password set
        yet at all - see the class docstring for why "no password" verifies
        as open rather than as a hard failure."""
        u = self.get_user(username)
        if not u:
            return False
        if not u.get("password_hash"):
            return True
        return _verify_password(password, u["password_hash"])

    @_writes
    def set_password(self, username: str, password: str) -> None:
        data = self._load()
        for u in data["users"]:
            if u["username"] == username:
                u["password_hash"] = _hash_password(password)
                self._save(data)
                _end_logins(username)
                return
        raise ValueError(f"User {username!r} not found")

    @_writes
    def clear_password(self, username: str) -> None:
        """Removes a user's password entirely, putting that profile back to
        the default "open" state (see verify_password's docstring above).
        This is admin's password-RESET for a user who forgot theirs - unlike
        set_password(), it doesn't require knowing the old password; it's
        gated instead by _require_admin() in app/api/users.py, the same
        admin-account check that gates creating/deleting a user."""
        data = self._load()
        for u in data["users"]:
            if u["username"] == username:
                u.pop("password_hash", None)
                self._save(data)
                _end_logins(username)
                return
        raise ValueError(f"User {username!r} not found")

    @staticmethod
    def validate_username(username: str) -> None:
        if not _USERNAME_RE.match(username):
            raise ValueError("Username must be 1-32 letters, digits, underscores or hyphens")

    @_writes
    def add_user(self, username: str, db_file: str, password: Optional[str] = None) -> None:
        self.validate_username(username)
        data = self._load()
        if any(u["username"] == username for u in data["users"]):
            raise ValueError(f"User {username!r} already exists")
        entry = {"username": username, "db_file": db_file}
        if password:
            entry["password_hash"] = _hash_password(password)
        data["users"].append(entry)
        if not data.get("active"):
            data["active"] = username
        self._save(data)

    @_writes
    def rename_user(self, old_username: str, new_username: str) -> None:
        """Changes only the display name - db_file is an opaque identifier
        (see app/api/users.py's create_user(), which no longer derives it
        from the username) that never needs to change, so this never
        touches any file on disk. Also updates `active` if the renamed
        user is currently active, since that field stores a username, not
        a db_file - leaving it stale would mean _initial_db_path() (app/
        db.py) can't find the active user's entry on next startup and
        silently falls back to the admin profile instead."""
        self.validate_username(new_username)
        data = self._load()
        if not any(u["username"] == old_username for u in data["users"]):
            raise ValueError(f"User {old_username!r} not found")
        if old_username != new_username and any(u["username"] == new_username for u in data["users"]):
            raise ValueError(f"User {new_username!r} already exists")
        for u in data["users"]:
            if u["username"] == old_username:
                u["username"] = new_username
        if data.get("active") == old_username:
            data["active"] = new_username
        self._save(data)

    @_writes
    def set_color(self, username: str, color: Optional[str]) -> None:
        """The profile's own colour on cards and charts, "#RRGGBB"; None for
        an automatic one. Replaces a palette place picked before (color_slot)."""
        data = self._load()
        for u in data["users"]:
            if u["username"] == username:
                u.pop("color_slot", None)
                if color:
                    u["color"] = color.upper()
                else:
                    u.pop("color", None)
                self._save(data)
                return
        raise ValueError(f"User {username!r} not found")

    @_writes
    def set_tags(self, username: str, tags: list[str]) -> None:
        """Free-form labels (e.g. "family", "work") purely for your own
        organization in the Admin page - never read by any matching/
        filtering logic elsewhere, so there's no format to validate beyond
        trimming blanks and de-duplicating. Stored as a plain list, omitted
        from the entry entirely when empty rather than kept as `[]`, same
        "absent means default" convention as spreadsheet_id above."""
        data = self._load()
        for u in data["users"]:
            if u["username"] == username:
                cleaned = list(dict.fromkeys(t.strip() for t in tags if t.strip()))
                if cleaned:
                    u["tags"] = cleaned
                else:
                    u.pop("tags", None)
                self._save(data)
                return
        raise ValueError(f"User {username!r} not found")

    @_writes
    def set_spreadsheet_id(self, username: str, spreadsheet_id: str) -> None:
        """Denormalized copy of this user's spreadsheet id - the real source
        of truth is their own app_settings row (see app/sync/scheduler.py's
        set_spreadsheet_id(), which calls this too), kept here so listing
        every user's spreadsheet (what the linked phone gets,
        app/security/keys.py) never has to open each user's own database."""
        data = self._load()
        for u in data["users"]:
            if u["username"] == username:
                if spreadsheet_id:
                    u["spreadsheet_id"] = spreadsheet_id
                else:
                    u.pop("spreadsheet_id", None)
                self._save(data)
                return
        raise ValueError(f"User {username!r} not found")

    @_writes
    def set_active(self, username: str) -> None:
        data = self._load()
        if not any(u["username"] == username for u in data["users"]):
            raise ValueError(f"User {username!r} not found")
        data["active"] = username
        self._save(data)

    @_writes
    def remove_user(self, username: str) -> None:
        data = self._load()
        if not any(u["username"] == username for u in data["users"]):
            raise ValueError(f"User {username!r} not found")
        data["users"] = [u for u in data["users"] if u["username"] != username]
        if data.get("active") == username:
            data["active"] = data["users"][0]["username"] if data["users"] else None
        self._save(data)

    # ---------- accounts ----------
    # A real login, separate from `admin` and from a tenant's own (optional,
    # legacy) password - see the module-level docstring addition below. One
    # account can own several tenants (`users` entries with an `"account"`
    # field matching it); logging into the account once is what lets you
    # switch between ALL of them with no further per-tenant password prompt.

    def list_accounts(self, include_deleted: bool = False) -> list[dict]:
        accounts = self._load()["accounts"]
        if include_deleted:
            return accounts
        return [a for a in accounts if not a.get("deleted_at")]

    def google_way(self, username: Optional[str]) -> str:
        """"key" or "signin" (add_account); an account from before the choice: "key"."""
        account = self.get_account(username) if username else None
        return (account or {}).get("google", "key")

    def get_account(self, username: str, include_deleted: bool = False) -> Optional[dict]:
        return next(
            (a for a in self.list_accounts(include_deleted=include_deleted) if a["username"] == username), None,
        )

    def account_exists(self, username: str) -> bool:
        """Soft-deleted doesn't count as existing - every normal call site
        (login, verify_account_password, create_tenant's gate, ...) then
        automatically treats a trashed account as gone with no changes of
        their own needed. Use get_account(username, include_deleted=True)
        directly for the Admin trash view/restore/permanent-delete, which
        deliberately need to see it anyway."""
        return self.get_account(username) is not None

    @_writes
    def set_google_way(self, username: str, google: str) -> None:
        """Switches how the account's profiles reach Google (app/sync/google_switch.py)."""
        if google not in GOOGLE_WAYS:
            raise ValueError(f"Unknown way to reach Google: {google!r}")
        data = self._load()
        for a in data["accounts"]:
            if a["username"] == username:
                if google == "key":
                    a.pop("google", None)
                else:
                    a["google"] = google
                self._save(data)
                return
        raise ValueError(f"Account {username!r} not found")

    @_writes
    def add_account(self, username: str, password: Optional[str] = None, google: str = "key") -> None:
        """google: how its profiles reach Google Sheets, chosen once by admin:
        "key" (a service account key, set on Account settings) or "signin"
        (the person signs in with their own Google account)."""
        self.validate_username(username)
        if google not in GOOGLE_WAYS:
            raise ValueError(f"Unknown way to reach Google: {google!r}")
        data = self._load()
        if any(a["username"] == username for a in data["accounts"]):
            raise ValueError(f"Account {username!r} already exists")
        entry = {"username": username}
        if google != "key":
            entry["google"] = google
        if password:
            entry["password_hash"] = _hash_password(password)
        data["accounts"].append(entry)
        self._save(data)

    def verify_account_password(self, username: str, password: str) -> bool:
        """Same "no password set yet = open" convention as verify_password -
        an account just created (e.g. by the one-time tenant migration) isn't
        locked out before its owner has had a chance to set a real password
        for it from Settings."""
        a = self.get_account(username)
        if not a:
            return False
        if not a.get("password_hash"):
            return True
        return _verify_password(password, a["password_hash"])

    @_writes
    def set_account_password(self, username: str, password: str) -> None:
        data = self._load()
        for a in data["accounts"]:
            if a["username"] == username:
                a["password_hash"] = _hash_password(password)
                self._save(data)
                _end_logins(username, account=True,
                            profiles=[u["username"] for u in data["users"] if u.get("account") == username])
                return
        raise ValueError(f"Account {username!r} not found")

    @_writes
    def rename_account(self, old_username: str, new_username: str) -> None:
        """Every tenant's own `account` field is a plain username string, not
        a stable id - renaming the account without also rewriting those
        would orphan all its tenants, each still pointing at a name that no
        longer resolves to anything (silently falling back to being
        "unowned" for login-gating purposes, which would let anyone switch
        into them with no login at all - see app/api/users.py's
        activate_user)."""
        self.validate_username(new_username)
        data = self._load()
        if not any(a["username"] == old_username for a in data["accounts"]):
            raise ValueError(f"Account {old_username!r} not found")
        if old_username != new_username and any(a["username"] == new_username for a in data["accounts"]):
            raise ValueError(f"Account {new_username!r} already exists")
        for a in data["accounts"]:
            if a["username"] == old_username:
                a["username"] = new_username
        for u in data["users"]:
            if u.get("account") == old_username:
                u["account"] = new_username
        self._save(data)

    @_writes
    def soft_delete_account(self, username: str) -> None:
        """Marks the account deleted (hidden from login/the switcher/account
        listings - see list_accounts/get_account/account_exists above) but
        touches NOTHING else - every tenant it owns, and their data, stays
        exactly as it was on disk, recoverable with restore_account below.
        Permanently removing it (app/api/account_login.py's
        permanently_delete_account) is a separate, deliberate second step,
        same two-step shape as a transaction's own Trash."""
        data = self._load()
        for a in data["accounts"]:
            if a["username"] == username:
                if a.get("deleted_at"):
                    return  # already trashed - no-op, not an error
                a["deleted_at"] = datetime.now(timezone.utc).isoformat()
                self._save(data)
                return
        raise ValueError(f"Account {username!r} not found")

    @_writes
    def restore_account(self, username: str) -> None:
        data = self._load()
        for a in data["accounts"]:
            if a["username"] == username:
                a.pop("deleted_at", None)
                self._save(data)
                return
        raise ValueError(f"Account {username!r} not found")

    @_writes
    def remove_account(self, username: str) -> None:
        """Removes the Account entry itself only - the caller is responsible
        for first removing (or reassigning) every tenant it owns (see
        app/api/account_login.py's delete_account, which deletes each one's
        .db file the same way app/api/users.py's delete_user does for a
        single tenant) - this never touches `users` or any file on disk."""
        data = self._load()
        if not any(a["username"] == username for a in data["accounts"]):
            raise ValueError(f"Account {username!r} not found")
        data["accounts"] = [a for a in data["accounts"] if a["username"] != username]
        self._save(data)

    def account_for_tenant(self, username: str) -> Optional[str]:
        u = self.get_user(username)
        return u.get("account") if u else None

    def tenants_for_account(self, account_username: str, include_trashed: bool = False) -> list[dict]:
        return [u for u in self.list_users(include_trashed) if u.get("account") == account_username]

    @_writes
    def trash_user(self, username: str) -> None:
        """Hides a profile everywhere, keeping its file: restore_user brings it
        back. Not the profile open on this computer."""
        data = self._load()
        user = next((u for u in data["users"] if u["username"] == username and not u.get("trashed_at")), None)
        if not user:
            raise ValueError(f"User {username!r} not found")
        if data.get("active") == username:
            raise ValueError(f"{username!r} is open on this computer")
        user["trashed_at"] = datetime.now(timezone.utc).isoformat()
        self._save(data)

    @_writes
    def restore_user(self, username: str) -> None:
        data = self._load()
        user = next((u for u in data["users"] if u["username"] == username and u.get("trashed_at")), None)
        if not user:
            raise ValueError(f"{username!r} isn't in the trash")
        user.pop("trashed_at", None)
        self._save(data)

    @_writes
    def set_tenant_account(self, username: str, account_username: str) -> None:
        """One-time assignment (the tenant migration below, or a future
        "move this profile under an account" admin action) - clears any
        password_hash on the tenant at the same time, since an account-owned
        tenant is gated by the account's login instead (see
        app/api/users.py's activate_user)."""
        data = self._load()
        for u in data["users"]:
            if u["username"] == username:
                u["account"] = account_username
                u.pop("password_hash", None)
                self._save(data)
                return
        raise ValueError(f"User {username!r} not found")

    @_writes
    def ensure_admin_exists(self) -> bool:
        """First-run bootstrap: if the registry doesn't exist yet, a brand
        new install starts with just the `admin` profile, active - admin has
        no financial data of its own, so a fresh install lands on an empty
        user-management screen rather than silently activating a named
        financial profile nobody has created yet. Create your own profile
        from the Admin page from there.

        Runs after app/core/db.py has tried rebuilding a lost registry from
        the entries the databases keep (app/security/registry_copy.py), so
        this only happens when there was nothing to rebuild from. Returns
        True if this call created a fresh file."""
        if self._exists():
            return False
        self._save({"active": ADMIN_USERNAME, "users": [{"username": ADMIN_USERNAME, "db_file": f"{ADMIN_USERNAME}.db"}]})
        return True


registry = UserRegistry()
