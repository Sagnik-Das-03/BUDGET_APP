"""Live figures for the in-app docs page (frontend/public/docs/index.html), so
its numbers come from the code and the data instead of being typed in by hand.

- GET /api/docs/repo: line counts per source file, plus totals (lines,
  endpoints, tables, tests). Needs the source tree, so on the Android host,
  which only bundles backend/app, it answers {"available": false} and the
  page keeps its built-in figures.
- GET /api/docs/registry: Accounts -> profiles -> database file -> data ->
  Google Sheet, for the "Accounts & profiles" graph. Read-only, and never
  returns password hashes, keys or spreadsheet ids, only whether they're set.
"""
import re
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.routing import APIRoute
from sqlalchemy import func, inspect, select

from app import models
from app.security import one_login
from app.core.config import BASE_DIR, settings
from app.core.db import Base, _db_path_for, db_file_size, session_for
from app.repositories.app_settings import (
    CREDENTIALS_PATH_KEY, SPREADSHEET_ID_KEY, SYNC_INTERVAL_KEY, AppSettingRepository,
)
from app.security.user_registry import ADMIN_USERNAME, registry

router = APIRouter(prefix="/api/docs", tags=["docs"])

# backend/app/api/docs_live.py -> the repository root.
REPO_ROOT = Path(__file__).resolve().parents[3]
# Folders whose files the docs' repo map lists, and the extensions counted.
SOURCE_DIRS = {"backend/app": (".py",), "backend/tests": (".py",), "frontend/src": (".ts", ".tsx", ".css")}
_TEST_RE = re.compile(r"^\s*(?:async\s+)?def\s+test_", re.M)


def _lines(path: Path) -> int:
    with path.open("rb") as f:
        return sum(1 for _ in f)


@router.get("/repo")
def repo_stats(request: Request):
    if not all((REPO_ROOT / d).is_dir() for d in SOURCE_DIRS):
        return {"available": False}
    files: dict[str, int] = {}
    for rel, exts in SOURCE_DIRS.items():
        for path in sorted((REPO_ROOT / rel).rglob("*")):
            if path.is_file() and path.suffix in exts and "__pycache__" not in path.parts:
                files[path.relative_to(REPO_ROOT).as_posix()] = _lines(path)

    tests_dir = REPO_ROOT / "backend" / "tests"
    test_files = sorted(tests_dir.glob("test_*.py"))
    tests = sum(len(_TEST_RE.findall(p.read_text(encoding="utf-8", errors="ignore"))) for p in test_files)
    endpoints = sum(1 for r in request.app.routes if isinstance(r, APIRoute) and r.path.startswith("/api"))
    return {
        "available": True,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "files": files,
        "figures": {
            "python_lines": sum(n for f, n in files.items() if f.startswith("backend/app/")),
            "ts_lines": sum(n for f, n in files.items() if f.startswith("frontend/src/") and not f.endswith(".css")),
            "endpoints": endpoints,
            "tables": len(Base.metadata.tables),
            "tests": tests,
            "test_files": len(test_files),
        },
    }


def _profile_data(entry: dict) -> dict:
    db_file = entry["db_file"]
    out = {"db_file": db_file, "db_exists": _db_path_for(db_file).exists(), "db_size": db_file_size(db_file),
           "tables": 0, "rows": {}, "pending": 0, "conflicts": 0,
           "spreadsheet": bool(entry.get("spreadsheet_id")), "key": "none", "sync_interval": None}
    if not out["db_exists"]:
        return out
    with session_for(db_file) as s:
        names = set(inspect(s.get_bind()).get_table_names())
        out["tables"] = len([n for n in names if not n.startswith("sqlite_")])
        T = models.Transaction
        if "transactions" in names:
            live = T.deleted_at.is_(None)
            out["rows"]["transactions"] = s.scalar(select(func.count()).select_from(T).where(live)) or 0
            out["pending"] = s.scalar(select(func.count()).select_from(T).where(T.sync_status == models.SyncStatus.pending)) or 0
            out["conflicts"] = s.scalar(select(func.count()).select_from(T).where(T.sync_status == models.SyncStatus.conflict)) or 0
        for label, model in (("categories", models.Category), ("budgets", models.Budget), ("accounts", models.Account)):
            if model.__tablename__ in names:
                out["rows"][label] = s.scalar(select(func.count()).select_from(model)) or 0
        if "app_settings" in names:
            st = AppSettingRepository(s)
            own_key = st.get(CREDENTIALS_PATH_KEY)
            shared = settings.google_service_account_key_path
            if own_key and Path(own_key).exists():
                out["key"] = "own"
                out["key_file"] = Path(own_key).name
            elif shared and Path(shared).exists():
                out["key"] = "shared"
            out["spreadsheet"] = out["spreadsheet"] or bool(st.get(SPREADSHEET_ID_KEY))
            interval = st.get(SYNC_INTERVAL_KEY)
            out["sync_interval"] = int(interval) if interval and interval.isdigit() else None
    return out


@router.get("/registry")
def registry_graph():
    active = registry.get_active()
    data_dir = BASE_DIR / "data"
    profiles = []
    for u in registry.list_users():
        profiles.append({
            "name": u["username"], "account": u.get("account"), "is_active": u["username"] == active,
            "is_admin": u["username"] == ADMIN_USERNAME, "has_password": bool(u.get("password_hash")),
            "tags": u.get("tags", []), **_profile_data(u),
        })
    return {
        "registry_file": "data/users_registry.yaml",
        "active": active,
        "other_devices": one_login.applies(),  # they log in with their account (app/security/one_login.py)
        "secrets": {
            "credentials_key": (data_dir / ".credentials_key").exists(),
            "account_session_secret": (data_dir / ".account_session_secret").exists(),
        },
        "default_sync_interval": settings.sync_interval_seconds,
        "accounts": [{"name": a["username"], "has_password": bool(a.get("password_hash")), "deleted": bool(a.get("deleted_at"))}
                     for a in registry.list_accounts(include_deleted=True)],
        "profiles": profiles,
    }
