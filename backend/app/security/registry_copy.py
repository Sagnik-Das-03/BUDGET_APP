"""A copy of each profile's registry entry inside its own database, so a lost
or broken users_registry.yaml can be rebuilt from the databases in data/.

Each database keeps, under one app_settings key: its own entry (name, file,
account, colour, tags, Sheet ID, password hash if it has one of its own) and
its account's entry (name, password hash). admin's is in admin.db. An account
with no profiles has no database, so nothing of it to recover.

Plain sqlite3, not the app's engines: it runs while the registry is written
(UserRegistry.after_save) and before any engine exists (rebuild at start)."""
import json
import logging
import sqlite3
from pathlib import Path
from typing import Callable

import yaml

logger = logging.getLogger(__name__)

KEY = "registry_entry"
_written: dict[str, str] = {}  # db file -> what this process last wrote there


def entries(data: dict) -> dict[str, str]:
    """db file -> the text to keep in it, for every profile in the registry."""
    accounts = {a["username"]: a for a in data.get("accounts") or []}
    out = {}
    for user in data.get("users") or []:
        if user.get("db_file"):
            account = accounts.get(user.get("account"))
            out[user["db_file"]] = json.dumps({"user": user, "account": account}, sort_keys=True)
    return out


def write(data: dict, path_for: Callable[[str], Path]) -> None:
    """Puts each profile's entry in its database, where it changed. A
    database that isn't there yet (or has no settings table yet) is skipped:
    the next change writes it."""
    for db_file, text in entries(data).items():
        if _written.get(db_file) == text:
            continue
        path = path_for(db_file)
        if not path.exists():
            continue
        try:
            with sqlite3.connect(path, timeout=10) as con:
                con.execute("INSERT INTO app_settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET"
                            " value = excluded.value, updated_at = CURRENT_TIMESTAMP", (KEY, text))
            con.close()
            _written[db_file] = text
        except sqlite3.Error as e:
            logger.warning("Couldn't keep the registry entry in a database: %s", type(e).__name__)


def _read(path: Path):
    try:
        con = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, timeout=10)
        try:
            row = con.execute("SELECT value FROM app_settings WHERE key = ?", (KEY,)).fetchone()
        finally:
            con.close()
        return json.loads(row[0]) if row else None
    except (sqlite3.Error, ValueError):
        return None


def rebuild(registry_path: Path, data_dir: Path) -> list[str]:
    """If users_registry.yaml is missing or broken, writes it again from the
    entries kept in the databases in `data_dir` (a broken file is kept aside
    as .broken). Returns the profiles brought back; [] when the file was fine
    or no database had an entry."""
    if registry_path.exists():
        try:
            data = yaml.safe_load(registry_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and isinstance(data.get("users"), list):
                return []
        except (yaml.YAMLError, UnicodeDecodeError):
            pass
        broken = True
    else:
        broken = False
    users, accounts = [], {}
    for path in sorted(data_dir.glob("*.db")):
        kept = _read(path)
        if not (isinstance(kept, dict) and isinstance(kept.get("user"), dict) and kept["user"].get("username")):
            continue
        user = {**kept["user"], "db_file": path.name}
        if any(u["username"] == user["username"] for u in users):
            continue
        users.append(user)
        if isinstance(kept.get("account"), dict) and kept["account"].get("username"):
            accounts.setdefault(kept["account"]["username"], kept["account"])
    if not users:
        return []
    if broken:
        registry_path.replace(registry_path.with_name(registry_path.name + ".broken"))
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = registry_path.with_name(registry_path.name + ".tmp")
    active = "admin" if any(u["username"] == "admin" for u in users) else None
    tmp.write_text(yaml.safe_dump({"active": active, "users": users, "accounts": list(accounts.values())},
                                  sort_keys=False, allow_unicode=True), encoding="utf-8")
    tmp.replace(registry_path)
    return [u["username"] for u in users]
