from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import inspect, text
from sqlalchemy.orm import Session

from app import models  # noqa: F401 - registers every model on Base
from app.core.config import settings
from app.core.db import Base, _db_path_for, get_session, session_for
from app.repositories.app_settings import CREDENTIALS_PATH_KEY, SPREADSHEET_ID_KEY, AppSettingRepository
from app.sheets import layout
from app.sync import scheduler
from app.sync.reports import NOTE
from app.security.user_registry import registry

router = APIRouter(prefix="/api/schema", tags=["schema"])

# Columns that link tables by matching value rather than by a declared
# foreign key - shown as their own kind of edge so the graph tells the whole
# story, not just what SQLite enforces. (table, column, referred table, referred column)
VALUE_LINKS = [
    ("transactions", "period_key", "monthly_periods", "period_key"),
    ("budgets", "period_key", "monthly_periods", "period_key"),
    ("savings_goals", "period_key", "monthly_periods", "period_key"),
    ("dismissed_recurring_incomes", "period_key", "monthly_periods", "period_key"),
]


@router.get("")
def live_schema(profile: Optional[str] = None, session: Session = Depends(get_session)):
    """The active profile's database as it really is on disk - tables,
    columns, row counts and links - compared against the models in code.
    Read-only. An edge's `kind` is "fk" (a foreign key in the file),
    "code_only" (declared in models but missing from this file - e.g. a
    column added to an older file by db._add_missing_columns, which can't add
    the constraint) or "value" (matched by value, see VALUE_LINKS). A column
    or table with in_code false is left over in the file from an older
    version of the app.

    `profile` reads another profile's file instead of the active one, through
    a one-off read-only session (nothing is switched)."""
    active = registry.get_active()
    if profile and profile != active:
        db_file = registry.get_db_file(profile)
        if not db_file:
            raise HTTPException(404, f"No profile named {profile!r}")
        if not _db_path_for(db_file).exists():
            raise HTTPException(404, f"Profile {profile!r} has no database file yet")
        with session_for(db_file) as other:
            return _describe(other, profile, db_file)
    return _describe(session, active, registry.get_db_file(active) if active else None)


@router.get("/sheet")
def live_sheet_schema(profile: Optional[str] = None):
    """The tabs of a profile's Google Sheet as they are now, and the tables in
    them. Reads the Sheet (2 requests), so only when asked, not on a timer.
    Never returns its id or what is in its rows."""
    name = profile or registry.get_active()
    user = registry.get_user(name) if name else None
    if not user or not _db_path_for(user["db_file"]).exists():
        raise HTTPException(404, f"No profile named {name!r}")
    if settings.read_only_mode:
        return {"profile": name, "available": False, "why": "The Sheet is only shown on the desktop."}
    with session_for(user["db_file"]) as session:
        own = AppSettingRepository(session)
        spreadsheet_id = own.get(SPREADSHEET_ID_KEY) or user.get("spreadsheet_id")
        key = scheduler.usable_key(own.get(CREDENTIALS_PATH_KEY))
    if not spreadsheet_id or not key:
        return {"profile": name, "available": False, "why": "This profile has no Google Sheet."}
    try:
        sheets = scheduler.GoogleSheetsService(key)
        tabs = sheets.get_sheets(spreadsheet_id)
        grids = [t.title for t in tabs if t.rows]
        tops = sheets.get_tops(spreadsheet_id, grids) if grids else {}
    except Exception as e:
        raise HTTPException(502, f"Google didn't return the Sheet ({type(e).__name__})") from e
    return {"profile": name, "available": True,
            "tabs": [layout.describe(t.title, t.rows, t.cols, tops.get(t.title, []), NOTE) for t in tabs]}


def _describe(session: Session, profile: Optional[str], db_file: Optional[str]) -> dict:
    engine = session.get_bind()
    insp = inspect(engine)
    code_tables = {t.name: t for t in Base.metadata.sorted_tables}

    tables, edges, live_fks = [], [], set()
    for name in sorted(t for t in insp.get_table_names() if not t.startswith("sqlite_")):
        code = code_tables.get(name)
        code_cols = {c.name for c in code.columns} if code is not None else set()
        pk = set(insp.get_pk_constraint(name).get("constrained_columns") or [])
        fk_cols = set()
        for fk in insp.get_foreign_keys(name):
            for col, ref_col in zip(fk["constrained_columns"], fk["referred_columns"]):
                fk_cols.add(col)
                live_fks.add((name, col, fk["referred_table"]))
                edges.append({"from": name, "column": col, "to": fk["referred_table"], "to_column": ref_col, "kind": "fk"})
        unique = {c for u in insp.get_unique_constraints(name) for c in u["column_names"] if len(u["column_names"]) == 1}
        unique |= {i["column_names"][0] for i in insp.get_indexes(name) if i.get("unique") and len(i["column_names"]) == 1}
        indexed = {i["column_names"][0] for i in insp.get_indexes(name) if len(i["column_names"]) == 1}
        rows = session.execute(text(f'SELECT COUNT(*) FROM "{name}"')).scalar()  # name comes from sqlite_master, quoted anyway
        tables.append({
            "name": name,
            "rows": rows,
            "in_code": code is not None,
            "columns": [{
                "name": c["name"], "type": str(c["type"]), "nullable": bool(c["nullable"]),
                "primary_key": c["name"] in pk, "foreign_key": c["name"] in fk_cols,
                "unique": c["name"] in unique, "indexed": c["name"] in indexed,
                "default": None if c.get("default") is None else str(c["default"]),
                "in_code": c["name"] in code_cols,
            } for c in insp.get_columns(name)],
        })

    live_names = {t["name"] for t in tables}
    for t in code_tables.values():
        for fk in t.foreign_keys:
            key = (t.name, fk.parent.name, fk.column.table.name)
            if key not in live_fks and t.name in live_names:
                edges.append({"from": t.name, "column": fk.parent.name, "to": fk.column.table.name,
                              "to_column": fk.column.name, "kind": "code_only"})
    for frm, col, to, to_col in VALUE_LINKS:
        if frm in live_names and to in live_names:
            edges.append({"from": frm, "column": col, "to": to, "to_column": to_col, "kind": "value"})

    return {
        "profile": profile,
        "active_profile": registry.get_active(),
        "profiles": [u["username"] for u in registry.list_users()],
        "db_file": db_file,
        "sqlite_version": session.execute(text("select sqlite_version()")).scalar(),
        "tables": tables,
        "edges": edges,
    }
