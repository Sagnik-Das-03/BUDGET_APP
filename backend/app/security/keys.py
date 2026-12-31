"""Every Google key the app holds, each for one job. There is no default key:
one shared by every profile let a profile without its own sync anyway, and
the phone read every Sheet with one key.

- writer, per profile: the desktop syncs that profile's Sheet with it
  (app/sync/scheduler.py, CREDENTIALS_PATH_KEY in the profile's database).
- reader, per profile: the phone reads that profile's Sheet with it. The
  desktop only keeps it to hand to the linked phone.
- an account's writer and reader: when set, every profile of that account
  uses them, in place of its own (set_account_key). Stored once; each
  profile's setting points at that one file, so replacing it changes them
  all at once, and a profile added to the account later gets it too.

All are stored encrypted under data/credentials/. Profile and account names
never hold a dot, so "<name>.reader.enc" and "account.<name>.<role>.enc"
can't meet a writer's "<name>.enc"."""
import json
import logging
import os
from pathlib import Path
from typing import Optional

from app.core.db import session_for
from app.repositories.app_settings import CREDENTIALS_PATH_KEY, SPREADSHEET_ID_KEY, AppSettingRepository
from app.security import credentials_crypto
from app.security.credentials_crypto import encrypt_text, read_service_account_text
from app.security.user_registry import ADMIN_USERNAME, registry

logger = logging.getLogger(__name__)

READER_PATH_KEY = "reader_credentials_path"  # in a profile's own database


def check(text: str) -> dict:
    """The key's fields; ValueError, in words, when it isn't a service account key."""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as e:
        raise ValueError(f"Not valid JSON: {e}") from None
    if not isinstance(parsed, dict) or parsed.get("type") != "service_account":
        raise ValueError("Not a service account key file (missing \"type\": \"service_account\")")
    for field in ("client_email", "private_key", "project_id"):
        if not parsed.get(field):
            raise ValueError(f"Not a service account key file (missing {field!r})")
    return parsed


def _path(name: str) -> str:
    """data/credentials/<name>.enc, refusing a name that would leave that folder."""
    base = os.path.normpath(credentials_crypto.CREDENTIALS_DIR)
    path = os.path.normpath(os.path.join(base, f"{name}.enc"))
    if not path.startswith(base + os.sep):
        raise ValueError("Not a key name")
    return path


def save(name: str, text: str, signin: bool = False) -> str:
    """Checks and stores a key as data/credentials/<name>.enc; its path.
    signin: a Google sign-in (app/security/google_signin.py), not a key file."""
    if not signin:
        check(text)
    credentials_crypto.CREDENTIALS_DIR.mkdir(parents=True, exist_ok=True)
    path = _path(name)
    Path(path).write_bytes(encrypt_text(text))
    return path


def stored(name: str) -> Optional[str]:
    """The path of a key stored by save(), if it's there."""
    path = _path(name)
    return path if os.path.exists(path) else None


def email(path: Optional[str]) -> Optional[str]:
    if not path or not Path(path).exists():
        return None
    try:
        info = json.loads(read_service_account_text(path))
        return info.get("client_email") or info.get("email")  # a Google sign-in: whose
    except Exception:
        logger.warning("A Google key can't be read: %s", path, exc_info=True)
        return None


ROLES = {"writer": CREDENTIALS_PATH_KEY, "reader": READER_PATH_KEY}  # which setting in a profile's database


def _account_key_name(account: str, role: str) -> str:
    return f"account.{account}.{role}"


def account_key(account: Optional[str], role: str) -> Optional[str]:
    """The path of the account's own writer or reader, if it has one."""
    return stored(_account_key_name(account, role)) if account else None


def apply_account_keys(account: Optional[str]) -> list[str]:
    """Points every profile of the account at the account's keys; the
    profiles that changed. Called when a key is set and when a profile joins
    the account. Their own keys stay on disk, unused."""
    if not account:
        return []
    paths = {setting: account_key(account, role) for role, setting in ROLES.items()}
    changed = []
    for user in registry.tenants_for_account(account):
        if not user.get("db_file") or user["username"] == ADMIN_USERNAME:
            continue
        with session_for(user["db_file"]) as session:
            settings = AppSettingRepository(session)
            moved = False
            for setting, path in paths.items():
                if path and settings.get(setting) != path:
                    settings.set(setting, path)
                    moved = True
            session.commit()
        if moved:
            changed.append(user["username"])
    return changed


def set_account_key(account: str, role: str, text: str) -> list[str]:
    """Stores the account's writer or reader and gives it to every profile of
    the account at once, in place of their own; the profiles that changed."""
    save(_account_key_name(account, role), text)
    return apply_account_keys(account)


def set_account_signin(account: str, text: str) -> list[str]:
    """A Google sign-in kept as the account's writer: every profile of the
    account syncs with it, as with an account key."""
    save(_account_key_name(account, "writer"), text, signin=True)
    return apply_account_keys(account)


def clear_account_key(account: str, role: str) -> list[str]:
    """Takes the account's key away: its profiles have no such key until one
    is set again (their old own keys aren't brought back). The profiles
    that lost it."""
    path = account_key(account, role)
    if not path:
        return []
    cleared = []
    for user in registry.tenants_for_account(account):
        if not user.get("db_file"):
            continue
        with session_for(user["db_file"]) as session:
            settings = AppSettingRepository(session)
            if settings.get(ROLES[role]) == path:
                settings.clear(ROLES[role])
                cleared.append(user["username"])
            session.commit()
    Path(path).unlink(missing_ok=True)
    return cleared


def rename_account_keys(old: str, new: str) -> None:
    """An account renamed: its key files follow, and its profiles with them."""
    for role in ROLES:
        path = account_key(old, role)
        if path:
            target = _path(_account_key_name(new, role))
            Path(path).replace(target)
    apply_account_keys(new)


def _inbox(account: str) -> dict:
    """The account's phone inbox Sheet, for the phone to add to (app/phone_link/inbox_sheet.py)."""
    from app.phone_link import inbox_sheet
    sheet = inbox_sheet.sheet_id(account)
    return {"inbox": sheet} if sheet else {}


def for_phone(accounts: list[str]) -> dict:
    """What a linked phone gets, for ITS accounts only: each account's name
    and password hash, each of their profiles (name, Sheet, colour, tags) and
    each profile's own reader key. Never another account's."""
    owned = [a for a in accounts if registry.get_account(a)]
    entries, readers = [], {}
    for user in registry.list_users():
        name, account = user["username"], user.get("account")
        if name == ADMIN_USERNAME or account not in owned or not user.get("db_file"):
            continue
        try:
            with session_for(user["db_file"]) as session:
                settings = AppSettingRepository(session)
                sheet = settings.get(SPREADSHEET_ID_KEY) or user.get("spreadsheet_id")
                path = settings.get(READER_PATH_KEY)
                made_by = settings.get("spreadsheet_made_by")  # app/sync/new_sheets.py: a phone signs in as it
            if path and Path(path).exists():
                readers[name] = read_service_account_text(path)
        except Exception:  # one unreadable profile doesn't keep the others from the phone
            logger.warning("%s was left off the phone: its key or settings can't be read", name, exc_info=True)
            continue
        if sheet:
            entries.append({"username": name, "spreadsheet_id": sheet, "account": account,
                            "color": user.get("color", ""), "tags": user.get("tags", []),
                            **({"google": made_by} if made_by else {})})
    out = {"profiles": {n: k for n, k in readers.items() if any(e["username"] == n for e in entries)},
           "registry": {"accounts": [{"username": a, "password_hash": registry.get_account(a).get("password_hash", ""),
                                      **_inbox(a)} for a in owned],
                        "profiles": entries}}
    return out
