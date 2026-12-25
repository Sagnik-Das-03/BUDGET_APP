"""Every Google key the app holds, each for one job. There is no default key:
one shared by every profile let a profile without its own sync anyway, and
the phone read every Sheet with one key.

- writer, per profile: the desktop syncs that profile's Sheet with it
  (app/sync/scheduler.py, CREDENTIALS_PATH_KEY in the profile's database).
- reader, per profile: the phone reads that profile's Sheet with it. The
  desktop only keeps it to hand to the linked phone.
- the phone list's writer and reader: for the one Sheet that lists the
  profiles for the phone and backs up the profile list
  (settings.viewer_manifest_spreadsheet_id). The whole app's, so set by the
  admin (the Admin page), not by a profile.

All are stored encrypted under data/credentials/. Profile names never hold
a dot, so "<name>.reader.enc" and "phone_list.*.enc" can't meet a writer's
"<name>.enc"."""
import json
from pathlib import Path
from typing import Optional

from app.core.db import session_for
from app.repositories.app_settings import AppSettingRepository
from app.security import credentials_crypto
from app.security.credentials_crypto import encrypt_text, read_service_account_text
from app.security.user_registry import ADMIN_USERNAME, registry

READER_PATH_KEY = "reader_credentials_path"  # in a profile's own database
LIST_WRITER = "phone_list.writer"
LIST_READER = "phone_list.reader"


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


def save(name: str, text: str) -> str:
    """Checks and stores a key as data/credentials/<name>.enc; its path."""
    check(text)
    credentials_crypto.CREDENTIALS_DIR.mkdir(parents=True, exist_ok=True)
    path = credentials_crypto.CREDENTIALS_DIR / f"{name}.enc"
    path.write_bytes(encrypt_text(text))
    return str(path)


def stored(name: str) -> Optional[str]:
    """The path of a key stored by save(), if it's there."""
    path = credentials_crypto.CREDENTIALS_DIR / f"{name}.enc"
    return str(path) if path.exists() else None


def email(path: Optional[str]) -> Optional[str]:
    if not path or not Path(path).exists():
        return None
    try:
        return json.loads(read_service_account_text(path)).get("client_email")
    except Exception:
        return None


def give_reader_to_account(username: str, text: str) -> list[str]:
    """Stores this reader key for the other profiles of `username`'s own
    account that have none yet; their names. Never another account's
    profiles, and never one that has a reader of its own already."""
    account = registry.account_for_tenant(username)
    if not account:
        return []
    given = []
    for user in registry.tenants_for_account(account):
        name = user["username"]
        if name == username or not user.get("db_file"):
            continue
        with session_for(user["db_file"]) as session:
            settings = AppSettingRepository(session)
            held = settings.get(READER_PATH_KEY)
            if held and Path(held).exists():
                continue
            settings.set(READER_PATH_KEY, save(f"{name}.reader", text))
            session.commit()
        given.append(name)
    return given


def readers_for_phone() -> dict:
    """What the linked phone gets: the phone list's reader key and each
    profile's own, by name. Only profiles that have one."""
    profiles = {}
    for user in registry.list_users():
        if user["username"] == ADMIN_USERNAME or not user.get("db_file"):
            continue
        try:
            with session_for(user["db_file"]) as session:
                path = AppSettingRepository(session).get(READER_PATH_KEY)
            if path and Path(path).exists():
                profiles[user["username"]] = read_service_account_text(path)
        except Exception:
            continue  # one unreadable profile doesn't keep the others from the phone
    list_reader = stored(LIST_READER)
    return {"list": read_service_account_text(list_reader) if list_reader else None, "profiles": profiles}
