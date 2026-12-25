"""Host-glue for the Android app's viewers - NOT part of the real backend
(app/), and never reachable over HTTP (server.py's read-only middleware
blocks every write route; this module has no route of its own at all). A
viewer only ever appears here via the manifest the desktop app publishes
(see backend/app/sync/reports.py's regenerate_viewer_manifest) - this phone
has no "add viewer" capability of its own, by design: onboarding a person
only ever happens on the desktop app.

Each viewer gets their own local SQLite file (db.py's existing per-user-file
convention, reused here for per-viewer instead - `viewer_<name>.db`),
refreshed by calling the REAL app.sync.engine.pull() - the exact same
Sheets-row-parsing and upsert-into-SQLAlchemy logic the desktop uses. Never
push() - nothing local ever changes (writes are blocked at the HTTP layer),
so there's nothing to push, and the Viewer-only credentials couldn't push
even if something tried to. Sheets API calls are already rate-limited
process-wide by app/sheets/adapter.py's with_retry().

The manifest is mirrored into the REAL registry (app.security.user_registry - the
same users_registry.yaml the desktop has, just with viewer_<name>.db files),
so the desktop's own login, profile switcher, Admin and Docs endpoints work
here unchanged. WHO is looking is decided per browser (server.py), never
stored in that file: its `active` is always empty.
"""
import env_setup  # noqa: F401 - side effect: sets env vars app.* reads, see its docstring

import json
import logging
import os
import re
import threading
import time
from typing import Optional

import yaml
from datetime import date as date_type

from sqlalchemy import delete, func, select

from app.money import currency
from app.core.config import BASE_DIR, settings
from app.money.currency import parse_amount
from app.dashboard import recurring
from app.core.db import create_empty_db, db_file_size, delete_db_file, session_for
from app.models import BalanceCheck, DismissedRecurringIncome, Transaction, TransferLink
from app.repositories.accounts import AccountRepository
from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.category_groups import CategoryGroupRepository
from app.repositories.kpis import KpiRepository
from app.repositories.saved_views import SavedViewRepository
from app.repositories.savings_goal import SavingsGoalRepository
from app.sheets.adapter import GoogleSheetsService
from app.repositories.sync import SyncRepository
from app.sync.engine import pull
from app.security.user_registry import ADMIN_USERNAME, registry

logger = logging.getLogger("budget_dashboard.viewers")


# The read-only Google keys, one per Sheet, all from the linked desktop
# (app/security/keys.py there): "list" for the phone list Sheet, and each
# profile's own by name. There is no default key. In memory only; on disk
# they exist solely as KeyVault.kt's copy, encrypted by the phone's own
# keystore, and Kotlin hands them over each time the process starts.
_readers: dict = {"list": None, "profiles": {}}
_save_readers = None  # link_glue.py: keeps them in the KeyVault

# One pull or rebuild at a time, whoever asked: the timer, or a button.
_refresh_lock = threading.Lock()
_status = {"last_refresh": 0.0, "error": "", "busy": ""}


def _apply_config(session, rows: list[list[str]]) -> None:
    """Applies the "Config" tab (backend/app/sync/reports.py's
    regenerate_config_tab) to this viewer's local database: category color/
    counts_as_expense/is_essential, per-category budgets, the savings goal,
    and saved views (name + the same filters JSON the desktop Transactions
    page saves - this phone has no "add view" UI either, same reasoning as
    everything else here, but can still apply/compare whatever's already
    been saved on desktop). Without the first three, every category pull()
    creates via get_or_create() defaults to counts_as_expense=True/
    is_essential=True (see CategoryRepository), and no Budget/SavingsGoal
    rows exist locally at all - exactly why Budget Utilization showed "-"
    and Essential Spend showed 100% before this existed. Same section-
    scanning approach as the tab itself (not a fixed-row table): a title row
    switches which section follows, then a header row, then data rows."""
    cat_repo = CategoryRepository(session)
    group_repo = CategoryGroupRepository(session)
    kpi_repo = KpiRepository(session)
    budget_repo = BudgetRepository(session)
    goal_repo = SavingsGoalRepository(session)
    view_repo = SavedViewRepository(session)

    from app.api.appearance import PALETTE_SETTING_KEYS
    from app.dashboard.unusual import DISMISSED_KEY
    settings_repo = AppSettingRepository(session)
    unusual_ids: list[str] = []

    section: Optional[str] = None
    for row in rows:
        first = row[0].strip() if row else ""
        # Each of these tables comes whole: emptied when its title is seen
        # (a Config tab from an older desktop has none, and changes nothing).
        if first in WHOLE_SECTIONS:
            section = WHOLE_SECTIONS[first]
            if section == "chart_colors":
                for key in PALETTE_SETTING_KEYS.values():
                    settings_repo.clear(key)
            elif section == "unusual":
                settings_repo.set(DISMISSED_KEY, "[]")
            else:
                session.execute(delete({"balances": BalanceCheck, "transfer_links": TransferLink,
                                        "dismissed_income": DismissedRecurringIncome}[section]))
            continue
        if section in WHOLE_HEADERS:
            if not first:  # the blank row after each of them
                section = None
                continue
            if first == WHOLE_HEADERS[section]:
                continue
            _apply_whole_row(session, section, row, PALETTE_SETTING_KEYS, unusual_ids)
            if section == "unusual":
                settings_repo.set(DISMISSED_KEY, json.dumps(unusual_ids))
            continue
        if section is None and first == "Currency":
            if len(row) >= 2 and row[1] in currency.CURRENCIES:
                currency.set_in(session, row[1])
            continue
        if section is None and first == "Not Recurring":
            if len(row) >= 2 and row[1]:
                AppSettingRepository(session).set(recurring.IGNORED_KEY, row[1])
            continue
        if first == "Category Groups":
            section = "groups"
            group_repo.ensure_built_ins()
            continue
        if first == "Categories":
            section = "categories"
            continue
        if first == "KPIs":
            # The tab holds the whole list - replace, so a KPI deleted on
            # desktop disappears here too.
            section = "kpis"
            for k in kpi_repo.list():
                kpi_repo.delete(k)
            continue
        if first.startswith("Budgets"):
            section = "budgets"
            continue
        if first.startswith("Savings Goal"):
            section = "savings_goal"
            continue
        if first == "Saved Views":
            section = "saved_views"
            continue
        if first in ("Category", "Period", "Name", "Key", "App Configuration"):
            continue  # header row, or the tab's title row - not data
        if not first and section != "savings_goal":  # there a blank period is the recurring goal
            continue

        if section == "groups" and len(row) >= 4:
            counts = row[3].strip().upper() == "TRUE"
            group = group_repo.get_by_key(row[0])
            if group:
                group_repo.update(group, name=row[1], color_hex=row[2] or group.color_hex, counts_as_expense=counts)
            else:
                group_repo.create(row[1], row[2] or "#898781", counts, key=row[0])
        elif section == "kpis" and len(row) >= 2 and row[1]:
            kpi_repo.create(row[0], row[1], row[2] if len(row) >= 3 and row[2] else "money",
                            row[3] if len(row) >= 4 and row[3] else None)
        elif section == "categories" and len(row) >= 4:
            color = row[1] or "#898781"
            cat = cat_repo.get_or_create(row[0], color_hex=color)
            cat_repo.set_color(cat.id, color)
            cat_repo.set_counts_as_expense(cat.id, row[2].strip().upper() == "TRUE")
            cat_repo.set_is_essential(cat.id, row[3].strip().upper() == "TRUE")
            if len(row) >= 5 and row[4]:  # older Config tabs have no Group column
                cat_repo.set_group(cat.id, row[4].strip())
            if len(row) >= 6 and row[5].strip().upper() == "TRUE":  # money moved between profiles: in no total
                cat_repo.mark_transfer(cat)
        elif section == "budgets" and len(row) >= 3:
            amount = parse_amount(row[2])
            if amount is None:
                continue
            cat = cat_repo.get_or_create(row[0])
            budget_repo.set_goal(cat, amount, row[1] or None)
        elif section == "savings_goal" and len(row) >= 2:
            amount = parse_amount(row[1])
            if amount is not None:
                goal_repo.set_goal(amount, row[0] or None)
        elif section == "saved_views" and len(row) >= 2 and row[0] and row[1]:
            view_repo.upsert(row[0], row[1])


# Config tab sections the phone replaces whole: title -> section, and the
# first cell of each one's header row.
WHOLE_SECTIONS = {"Chart Colors": "chart_colors", "Unusual Dismissed": "unusual", "Balance Checks": "balances",
                  "Transfer Links": "transfer_links", "Dismissed Recurring Income": "dismissed_income"}
WHOLE_HEADERS = {"chart_colors": "Key", "unusual": "Transaction ID", "balances": "Account",
                 "transfer_links": "Transaction ID", "dismissed_income": "Amount"}


def _apply_whole_row(session, section: str, row: list[str], palette_keys: dict, unusual_ids: list[str]) -> None:
    cell = lambda i: row[i].strip() if len(row) > i else ""
    if section == "chart_colors":
        if cell(0) in palette_keys and cell(1):
            AppSettingRepository(session).set(palette_keys[cell(0)], cell(1))
    elif section == "unusual":
        unusual_ids.append(cell(0))
    elif section == "balances":
        balance = parse_amount(cell(2))
        try:
            day = date_type.fromisoformat(cell(1))
        except ValueError:
            return
        if balance is not None:
            account = AccountRepository(session).resolve(cell(0))
            session.add(BalanceCheck(account_id=account.id, date=day, balance=balance))
    elif section == "transfer_links":
        if cell(1) and cell(2):
            # Previous Category: what the transfer counted as before (Savings
            # stays savings); an older desktop's tab has no such column.
            session.add(TransferLink(transaction_id=cell(0), other_profile=cell(1), other_transaction_id=cell(2),
                                     previous_category=cell(3)))
    elif section == "dismissed_income":
        amount = parse_amount(cell(0))
        if amount is not None and cell(1):
            session.add(DismissedRecurringIncome(amount=round(amount, 2), period_key=cell(1)))


def _db_file_for(name: str) -> str:
    return f"viewer_{name}.db"


def _is_key(text) -> bool:
    try:
        info = json.loads(text)
        return info["type"] == "service_account" and bool(info["private_key"]) and bool(info["client_email"])
    except (ValueError, KeyError, TypeError):
        return False


class Readers:
    """What the desktop link (app/phone_link/host.py) hands the keys to."""

    @staticmethod
    def take(readers: dict) -> None:
        """Keeps the ones that are service account keys; a wrong one is left out."""
        global _readers
        profiles = readers.get("profiles") if isinstance(readers.get("profiles"), dict) else {}
        kept = {"list": readers.get("list") if _is_key(readers.get("list")) else None,
                "profiles": {name: text for name, text in profiles.items() if isinstance(name, str) and _is_key(text)}}
        if kept != _readers:
            _readers = kept
            if _save_readers:
                _save_readers(json.dumps(kept))

    @staticmethod
    def hash() -> str:
        from app.phone_link import wire
        return wire.readers_hash(_readers)


def load_readers(text: str) -> None:
    """Kotlin, at start: the keys kept in the KeyVault."""
    try:
        Readers.take(json.loads(text))
    except (ValueError, AttributeError):
        logger.warning("The stored reader keys couldn't be read")


def _sheets_client(name: Optional[str] = None) -> Optional[GoogleSheetsService]:
    """The phone list's reader, or the named profile's own."""
    text = _readers["list"] if name is None else _readers["profiles"].get(name)
    return GoogleSheetsService(key_text=text) if text else None


def list_viewers() -> list[str]:
    return sorted(u["username"] for u in registry.list_users() if u["username"] != ADMIN_USERNAME)


def status_json() -> str:
    """Everything the phone's own screen shows about the data -
    pre-serialized, so Kotlin parses plain JSON rather than walking a
    Chaquopy PyObject."""
    users = {u["username"]: u for u in registry.list_users()}
    profiles = []
    for name in list_viewers():
        count = 0
        try:
            with session_for(users[name]["db_file"]) as session:
                count = session.scalar(
                    select(func.count()).select_from(Transaction).where(Transaction.deleted_at.is_(None))
                ) or 0
        except Exception:
            pass  # mid-rebuild: the file is being replaced
        profiles.append({"name": name, "account": users[name].get("account") or "", "transactions": count,
                         "bytes": db_file_size(users[name]["db_file"])})
    return json.dumps({**_status, "has_key": _readers["list"] is not None, "profiles": profiles})


def _registry_from_manifest(rows: list[list[str]], admin_hash: str) -> dict:
    """The desktop's "Viewers" tab as a users_registry.yaml. A manifest with
    no Account column (published by an older desktop), or a profile that
    belongs to no account, gets an account of its own name with the same
    password, so the login screen can always reach it - unless a real account
    already has that name, where sharing it would open the profile to
    someone else's password. Then it stays a standalone profile."""
    entries = []
    for row in rows[1:]:
        row = list(row) + [""] * (4 - len(row))
        # The same names the desktop allows; they also end up in a filename.
        if registry_name_ok(row[0]) and row[1] and row[0] != ADMIN_USERNAME:
            entries.append(row)
    accounts = {row[3]: row[2] for row in entries if registry_name_ok(row[3])}

    admin = {"username": ADMIN_USERNAME, "db_file": f"{ADMIN_USERNAME}.db"}
    if admin_hash:
        admin["password_hash"] = admin_hash
    users = [admin]
    for name, spreadsheet_id, password_hash, account in entries:
        user = {"username": name, "db_file": _db_file_for(name), "spreadsheet_id": spreadsheet_id}
        if account not in accounts:
            account = "" if name in accounts else name
            if account:
                accounts[account] = password_hash
        if account:
            user["account"] = account
        elif password_hash:
            user["password_hash"] = password_hash
        users.append(user)
    return {
        "active": None,
        "users": users,
        "accounts": [
            {"username": name, **({"password_hash": h} if h else {})} for name, h in sorted(accounts.items())
        ],
    }


def registry_name_ok(name: str) -> bool:
    try:
        registry.validate_username(name)
    except ValueError:
        return False
    return True


def _looks_from_backup(data: dict, backup: Optional[list[list[str]]]) -> None:
    """Each profile's colour and tags, picked on the desktop, from the
    Registry Backup tab (Viewers keeps its 4 columns: older phones read
    exactly those). Backup unreadable: the ones this phone already had."""
    from app.sync.reports import _tags_cell
    if backup is None:
        known = {u["username"]: u for u in registry.list_users()}
        looks = {name: (u.get("color", ""), u.get("tags", [])) for name, u in known.items()}
    else:
        looks = {r[0]: (r[4] if len(r) >= 5 else "", _tags_cell(r)) for r in backup[1:] if r}
    for user in data["users"]:
        color, tags = looks.get(user["username"], ("", []))
        if re.fullmatch(r"#[0-9A-Fa-f]{6}", color or ""):
            user["color"] = color.upper()
        if tags:
            user["tags"] = tags


def refresh_manifest() -> bool:
    """False if there was nothing to read or it couldn't be read. Replaces the local registry with what the desktop published - a
    profile removed there disappears here on the next refresh too. Password
    hashes travel as-is (PBKDF2, salted), never the plaintext."""
    if not settings.viewer_manifest_spreadsheet_id:
        return False
    sheets = _sheets_client()
    if sheets is None:
        return False
    try:
        rows = sheets.get_rows(settings.viewer_manifest_spreadsheet_id, "Viewers")
    except Exception:
        logger.exception("Failed to read the viewer manifest")
        return False
    if not rows:
        return False  # caught between the desktop's clear and its write
    try:
        # admin isn't a viewer, so its hash only lives in the backup tab.
        backup = sheets.get_rows(settings.viewer_manifest_spreadsheet_id, "Registry Backup")
        admin_hash = next((r[2] for r in backup[1:] if len(r) >= 3 and r[0] == ADMIN_USERNAME), "")
    except Exception:
        logger.exception("Failed to read the admin password hash - keeping the last one")
        admin_hash = (registry.get_user(ADMIN_USERNAME) or {}).get("password_hash", "")
        backup = None

    data = _registry_from_manifest(rows, admin_hash)
    _looks_from_backup(data, backup)
    if len(data["users"]) == 1 and list_viewers():
        # Only admin left, yet profiles here: a desktop mistake (a test once
        # published its throwaway list here), not everyone being removed at
        # once. Keep them; the error says why.
        raise EmptyManifest(_EMPTY)
    for user in data["users"]:
        create_empty_db(user["db_file"])
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    if registry.path.exists() and registry.path.read_text() == text:
        return True
    # Swapped in whole: requests read this file while we write it.
    registry.path.parent.mkdir(parents=True, exist_ok=True)
    tmp = registry.path.with_suffix(".tmp")
    tmp.write_text(text)
    os.replace(tmp, registry.path)
    return True


def refresh_viewer_data(name: str) -> None:
    """Pulls one viewer's Transactions sheet into their own local SQLite
    file - via session_for(), NOT switch_active_db(), so refreshing in the
    background never disturbs whichever viewer is currently being served."""
    spreadsheet_id = (registry.get_user(name) or {}).get("spreadsheet_id")
    if not spreadsheet_id:
        raise ValueError(f"Unknown viewer {name!r} - call refresh_manifest() first")
    sheets = _sheets_client(name)
    if sheets is None:
        raise NoReaderKey(name)
    db_file = _db_file_for(name)
    create_empty_db(db_file)  # idempotent - safe even if this viewer already has one
    raw_rows = sheets.get_rows(spreadsheet_id, "Transactions")
    try:
        config_rows = sheets.get_rows(spreadsheet_id, "Config")
    except Exception:
        config_rows = []  # tab not created yet for this spreadsheet - nothing to apply
    with session_for(db_file) as session:
        # So /api/sync/config's google_spreadsheet_id/credentials_configured
        # reflect reality too - purely informational here (the read-only
        # frontend's subtitle only checks the read_only flag, never this),
        # but keeps this viewer's own database internally consistent.
        AppSettingRepository(session).set(SPREADSHEET_ID_KEY, spreadsheet_id)
        counts = pull(session, sheets, spreadsheet_id, raw_rows)["counts"]  # pull() itself commits
        if counts["created"] or counts["updated"]:  # every minute otherwise
            SyncRepository(session).log(f"Pulled from the Sheet: {counts['created']} new, {counts['updated']} updated")
            session.commit()
        if config_rows:
            _apply_config(session, config_rows)
            session.commit()


_session_factories: dict[str, object] = {}


def _session_factory_for(name: str):
    """One cached SQLAlchemy sessionmaker per viewer, bound to that
    viewer's own SQLite file directly - separate from app.core.db's single
    process-wide engine/SessionLocal, and separate from refresh_viewer_
    data()'s own throwaway session_for() connections (a background refresh
    and a request being served concurrently each get their own connection
    to the same file, which SQLite handles fine for this app's mostly-
    read workload)."""
    if name not in _session_factories:
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from sqlalchemy.pool import NullPool

        db_file = registry.get_db_file(name)
        create_empty_db(db_file)  # ensures the file + schema exist first
        path = BASE_DIR / "data" / db_file
        # NullPool: no connection outlives its request, so rebuild_all() can
        # replace the file without anyone still reading the old one.
        engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False}, poolclass=NullPool)
        _session_factories[name] = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    return _session_factories[name]


def get_request_session(name: str):
    """A FastAPI-dependency-shaped generator bound to ONE profile -
    server.py overrides app.core.db.get_session with a wrapper around this, so
    two devices open at once each read their own profile."""
    factory = _session_factory_for(name)
    session = factory()
    try:
        yield session
    finally:
        session.close()


class NoReaderKey(Exception):
    pass


def _pull_everyone() -> None:
    failed, no_key = [], []
    for name in list_viewers():
        try:
            refresh_viewer_data(name)
        except NoReaderKey:
            no_key.append(name)
        except Exception:
            logger.exception("Failed to refresh viewer %r", name)
            failed.append(name)
    errors = ([f"Couldn't read: {', '.join(failed)}"] if failed else []) + \
        ([f"No reader key for {', '.join(no_key)}: add one in that profile's Settings on the desktop."] if no_key else [])
    _status["error"] = " ".join(errors)
    failed += no_key
    if len(failed) < len(list_viewers()):
        _status["last_refresh"] = time.time()


_NO_KEY = "No Google keys yet - link this phone to the desktop to get them."
_NO_SHEET = "Couldn't reach Google Sheets - check the connection and the phone list's reader key."
_EMPTY = "The desktop published no profiles - kept the ones here. Open the desktop app to publish them again."


class EmptyManifest(RuntimeError):
    """The desktop published no profiles while this phone has some."""


def refresh_all() -> None:
    """Called by server.py's background loop and the app's Refresh button:
    manifest first (so a profile added/removed on desktop is reflected before
    their data is touched), then each profile's data - one failure doesn't
    stop the others."""
    with _refresh_lock:
        _status["busy"] = "refresh"
        try:
            if _readers["list"] is None:
                _status["error"] = _NO_KEY
                return
            try:
                read = refresh_manifest()
            except EmptyManifest as e:
                _pull_everyone()  # the profiles kept still get their latest rows
                _status["error"] = str(e)
                return
            if not read:
                _status["error"] = _NO_SHEET
            else:
                _pull_everyone()
        finally:
            _status["busy"] = ""


def rebuild_all() -> None:
    """Throws away every pulled profile and reads it all from the Sheets
    again. Only copies are lost: nothing is ever edited here. The Google keys and
    browser logins stay. The Sheet is read FIRST, so
    with no connection this changes nothing and says why."""
    with _refresh_lock:
        _status["busy"] = "rebuild"
        try:
            if _readers["list"] is None:
                raise RuntimeError(_NO_KEY)
            if not refresh_manifest():
                raise RuntimeError(_NO_SHEET + " Nothing was deleted.")
            _session_factories.clear()
            published = {_db_file_for(name) for name in list_viewers()}
            for path in (BASE_DIR / "data").glob("viewer_*.db"):  # also people no longer published
                delete_db_file(path.name)
            for db_file in sorted(published):
                create_empty_db(db_file)
            _pull_everyone()
        except Exception as e:
            _status["error"] = str(e)
            raise
        finally:
            _status["busy"] = ""
