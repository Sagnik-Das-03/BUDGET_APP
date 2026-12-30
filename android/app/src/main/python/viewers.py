"""Host-glue for the Android app's viewers - NOT part of the real backend
(app/), and never reachable over HTTP (server.py's read-only middleware
blocks every write route; this module has no route of its own at all). A
viewer only ever appears here via the profile list the linked desktop sends,
for this phone's own accounts (backend/app/security/keys.py's for_phone) -
this phone has no "add viewer" capability of its own, by design: onboarding
a person only ever happens on the desktop app.

Each viewer gets their own local SQLite file (db.py's existing per-user-file
convention, reused here for per-viewer instead - `viewer_<name>.db`),
refreshed by calling the REAL app.sync.engine.pull() - the exact same
Sheets-row-parsing and upsert-into-SQLAlchemy logic the desktop uses. Never
push() - nothing local ever changes (writes are blocked at the HTTP layer),
so there's nothing to push, and the Viewer-only credentials couldn't push
even if something tried to. Sheets API calls are already rate-limited
process-wide by app/sheets/adapter.py's with_retry().

That list is mirrored into the REAL registry (app.security.user_registry - the
same users_registry.yaml the desktop has, just with viewer_<name>.db files),
so the desktop's own login, profile switcher, Admin and Docs endpoints work
here unchanged. WHO is looking is decided per browser (server.py), never
stored in that file: its `active` is always empty.
"""
import env_setup  # noqa: F401 - side effect: sets env vars app.* reads, see its docstring

import json
from datetime import datetime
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
from app.core import paths, timings
from app.money.currency import parse_amount
from app.dashboard import recurring, upcoming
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


# What the linked desktop sends (app/security/keys.py's for_phone there),
# for this phone's accounts only: "registry", their profiles and accounts,
# and "profiles", each profile's own read-only Google key by name. There is
# no default key. In memory only; on disk they exist solely as KeyVault.kt's
# copy, encrypted by the phone's own keystore, and Kotlin hands them over
# each time the process starts.
_readers: dict = {"registry": None, "profiles": {}}
_save_readers = None  # link_glue.py: keeps them in the KeyVault
# link_glue.py: a fresh Google access token from this phone's own sign-in
# (GoogleAuth.kt), or None when it isn't signed in. Used for a profile the
# desktop sent no reader key for: an account that signs in with Google.
_google_token = None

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
            percent = parse_amount(row[3]) if len(row) >= 4 and row[3] else None  # older Config tabs have none
            budget_repo.set_goal(cat, amount, row[1] or None, percent if percent and 0 < percent <= 100 else None)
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
    """What the desktop link (app/phone_link/host.py) hands the profile list
    and keys to."""

    @staticmethod
    def take(readers: dict) -> None:
        """Keeps the keys that are service account keys (a wrong one is left
        out) and the profile list, and puts that list in place at once."""
        global _readers
        profiles = readers.get("profiles") if isinstance(readers.get("profiles"), dict) else {}
        listed = readers.get("registry")
        kept = {"registry": listed if isinstance(listed, dict) else None,
                "profiles": {name: text for name, text in profiles.items() if isinstance(name, str) and _is_key(text)}}
        if kept != _readers:
            _readers = kept
            if _save_readers:
                _save_readers(json.dumps(kept))
        _apply_list()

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


def _sheets_client(name: str) -> Optional[GoogleSheetsService]:
    """The named profile's own reader key; without one, this phone's Google
    sign-in. Both only read the real Sheets; the one thing they write to is the
    account's inbox Sheet (post_inbox)."""
    text = _readers["profiles"].get(name)
    if text:
        return GoogleSheetsService(key_text=text)
    token = _google_token() if _google_token else None
    return GoogleSheetsService(key_text=json.dumps({"type": "access_token", "token": token})) if token else None


def _account_client(account: str) -> Optional[GoogleSheetsService]:
    """For the account's inbox Sheet: a profile's reader key (it can write
    there), or this phone's Google sign-in."""
    names = [p.get("username") for p in (_readers["registry"] or {}).get("profiles") or []
             if isinstance(p, dict) and p.get("account") == account]
    return _sheets_client(next((n for n in names if _readers["profiles"].get(n)), ""))


_found_inbox: dict[str, str] = {}  # account -> the inbox Sheet found by name, this run


def _sent_inbox(account: str) -> Optional[str]:
    """The id the desktop sent over the Wi-Fi link."""
    for a in (_readers["registry"] or {}).get("accounts") or []:
        if isinstance(a, dict) and a.get("username") == account and isinstance(a.get("inbox"), str) and a["inbox"]:
            return a["inbox"]
    return None


def _signs_in(account: str) -> bool:
    """The desktop marks a signed-in account's profiles with whose Google made their Sheets."""
    return any(isinstance(p, dict) and p.get("account") == account and p.get("google")
               for p in (_readers["registry"] or {}).get("profiles") or [])


def _find_inbox(account: str) -> Optional[str]:
    """A signed-in account's inbox, by its name, when the desktop made it
    after the last Wi-Fi contact. Google lets the phone see only Sheets this
    app made or opened, and exactly one with the inbox tab has to match."""
    from app.phone_link import inbox_sheet
    if account in _found_inbox:
        return _found_inbox[account]
    sheets = _sheets_client("")  # this phone's own sign-in: a view-only key can't look through Drive
    if sheets is None:
        return None
    matches = []
    for sheet in sheets.find_spreadsheets(inbox_sheet.title(account)):
        try:
            if sheets.get_rows(sheet, inbox_sheet.TAB)[:1] == [inbox_sheet.HEADER]:
                matches.append(sheet)
        except Exception:
            continue  # no inbox tab
    if len(matches) == 1:
        _found_inbox[account] = matches[0]
        return matches[0]
    return None


def has_inbox(account: str) -> bool:
    return bool(_sent_inbox(account) or _found_inbox.get(account))


def post_inbox() -> int:
    """Sent entries to each account's inbox Sheet, and the desktop's answers
    back (app/phone_link/inbox_sheet.py): needs only the internet, not the
    desktop's Wi-Fi. How many were posted."""
    from app.phone_link import inbox_sheet, queue
    posted = 0
    for account in (_readers["registry"] or {}).get("accounts") or []:
        name = account.get("username") if isinstance(account, dict) else None
        sheet = _sent_inbox(name)
        if not sheet and not _signs_in(name):
            continue
        try:
            sheets = _account_client(name)
            if sheets is None:
                continue
            sheet = sheet or _find_inbox(name)
            if not sheet:
                continue
            going = queue.to_post(name)
            if going:
                now = datetime.now().isoformat(timespec="seconds")
                sheets.append_rows(sheet, inbox_sheet.TAB, [
                    [i["id"], i["account"], i["profile"], i["spreadsheet_id"], json.dumps(i["transaction"]), now, "", ""]
                    for i in going])
                queue.mark_posted({i["id"] for i in going})
                posted += len(going)
            rows = sheets.get_rows(sheet, inbox_sheet.TAB)
            queue.answer({str(r[0]): str(r[inbox_sheet.ANSWER_COLUMN]).strip()
                          for r in rows[1:] if len(r) > inbox_sheet.ANSWER_COLUMN and r[0]})
        except Exception:
            _found_inbox.pop(name, None)  # look for it again next time
            logger.exception("The inbox Sheet of %r couldn't be reached", name)
    return posted


def _made_by(name: str) -> str:
    """The Google account whose sign-in made the profile's Sheet, as the desktop sent it."""
    for p in (_readers["registry"] or {}).get("profiles") or []:
        if isinstance(p, dict) and p.get("username") == name and isinstance(p.get("google"), str):
            return p["google"]
    return ""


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
    return json.dumps({**_status, "has_key": _readers["registry"] is not None, "profiles": profiles})


def _registry_from_link(listed: dict) -> dict:
    """The desktop's profile list for this phone's accounts, as a
    users_registry.yaml. Only well-formed names (they end up in filenames)
    and only profiles of an account that came with it. admin is there, with
    no password: admin login is off on the phone."""
    accounts = {}
    for a in listed.get("accounts") or []:
        if isinstance(a, dict) and isinstance(a.get("username"), str) and registry_name_ok(a["username"]):
            hash_ = a.get("password_hash")
            accounts[a["username"]] = hash_ if isinstance(hash_, str) else ""
    users = [{"username": ADMIN_USERNAME, "db_file": f"{ADMIN_USERNAME}.db"}]
    for p in listed.get("profiles") or []:
        if not isinstance(p, dict):
            continue
        name, sheet, account = p.get("username"), p.get("spreadsheet_id"), p.get("account")
        if not (isinstance(name, str) and registry_name_ok(name) and name != ADMIN_USERNAME
                and isinstance(sheet, str) and sheet and account in accounts):
            continue
        user = {"username": name, "db_file": _db_file_for(name), "spreadsheet_id": sheet, "account": account}
        color, tags = p.get("color"), p.get("tags")
        if isinstance(color, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", color):
            user["color"] = color.upper()
        if isinstance(tags, list) and tags and all(isinstance(x, str) for x in tags):
            user["tags"] = tags
        users.append(user)
    return {"active": None, "users": users,
            "accounts": [{"username": n, **({"password_hash": h} if h else {})} for n, h in sorted(accounts.items())]}


def registry_name_ok(name: str) -> bool:
    try:
        registry.validate_username(name)
    except ValueError:
        return False
    return True


def _apply_list() -> None:
    """The phone shows exactly the profiles the linked desktop sent for its
    accounts: none before it has sent any (a phone updated from a version
    that read the phone list Sheet, or unlinked), and an account taken off
    takes its profiles with it."""
    _write_registry(_registry_from_link(_readers["registry"] or {}))


def _write_registry(data: dict) -> None:
    """Puts the profile list in place, and deletes the copy of any profile no
    longer on it: what isn't listed doesn't stay on the phone. Swapped in
    whole: requests read this file while it's written."""
    for user in data["users"]:
        create_empty_db(user["db_file"])
    text = yaml.safe_dump(data, sort_keys=False, allow_unicode=True)
    if not (registry.path.exists() and registry.path.read_text() == text):
        registry.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = registry.path.with_suffix(".tmp")
        tmp.write_text(text)
        os.replace(tmp, registry.path)
    listed = {user["db_file"] for user in data["users"]}
    for name in [n for n in _session_factories if _db_file_for(n) not in listed]:
        _session_factories.pop(name).kw["bind"].dispose()
    for path in (paths.PROFILES).glob("viewer_*.db"):
        if path.name not in listed:
            delete_db_file(path.name)


def refresh_viewer_data(name: str) -> Optional[dict]:
    """Pulls one viewer's Transactions sheet into their own local SQLite
    file - via session_for(), NOT switch_active_db(), so refreshing in the
    background never disturbs whichever viewer is currently being served.
    Returns the Config tab's Profile row, if it has one (_profile_updates)."""
    spreadsheet_id = (registry.get_user(name) or {}).get("spreadsheet_id")
    if not spreadsheet_id:
        raise ValueError(f"Unknown viewer {name!r} - not in the list the desktop sent")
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
    for row in config_rows:
        if row and row[0].strip() == "Profile" and len(row) >= 2:
            try:
                found = json.loads(row[1])
            except ValueError:
                return None
            return {**found, "spreadsheet_id": spreadsheet_id} if isinstance(found, dict) else None
    return None


def _profile_updates(found: list[dict]) -> bool:
    """What each profile's own Config tab says about it (a rename, a colour,
    tags, a new password), applied to the list the desktop sent, matched by
    Sheet. Only to a profile already on it and in the same account: a Config
    tab never adds a profile or moves it to another account. A rename moves
    its copy and key along. Returns whether anything changed."""
    listed = _readers["registry"]
    if not listed:
        return False
    changed = False
    for f in found:
        entry = next((p for p in listed.get("profiles") or [] if p.get("spreadsheet_id") == f.get("spreadsheet_id")), None)
        if entry is None or f.get("account") != entry.get("account"):
            continue
        name, color, tags, hash_ = f.get("name"), f.get("color"), f.get("tags"), f.get("password_hash")
        if isinstance(name, str) and name != entry["username"] and registry_name_ok(name) and name != ADMIN_USERNAME \
                and not any(p.get("username") == name for p in listed["profiles"]):
            old = entry["username"]
            if old in _readers["profiles"]:
                _readers["profiles"][name] = _readers["profiles"].pop(old)
            _session_factories.pop(old, None)
            src, dst = paths.PROFILES / _db_file_for(old), paths.PROFILES / _db_file_for(name)
            if src.exists() and not dst.exists():
                delete_db_file(_db_file_for(name))  # its -wal/-shm leftovers, if any
                os.replace(src, dst)
            entry["username"], changed = name, True
        if isinstance(color, str) and color != entry.get("color") and (not color or re.fullmatch(r"#[0-9A-Fa-f]{6}", color)):
            entry["color"], changed = color, True
        if isinstance(tags, list) and all(isinstance(x, str) for x in tags) and tags != entry.get("tags"):
            entry["tags"], changed = tags, True
        account = next((a for a in listed.get("accounts") or [] if a.get("username") == entry.get("account")), None)
        if account is not None and isinstance(hash_, str) and re.fullmatch(r"[0-9a-f]+:[0-9a-f]+", hash_) \
                and hash_ != account.get("password_hash"):
            account["password_hash"], changed = hash_, True
    if changed and _save_readers:
        _save_readers(json.dumps(_readers))
    return changed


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
        path = paths.PROFILES / db_file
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
    failed, no_key, found = [], [], []
    for name in list_viewers():
        try:
            with timings.timed("sync", name):  # for Speed and errors on the desktop (app/phone_link/errors.py)
                profile = refresh_viewer_data(name)
            if profile:
                found.append(profile)
        except NoReaderKey:
            no_key.append(name)
        except Exception:
            logger.exception("Failed to refresh viewer %r", name)
            failed.append(name)
    if _profile_updates(found):
        _apply_list()
    _write_bills_due()
    google = sorted({_made_by(n) for n in failed + no_key} - {""})
    errors = ([f"Couldn't read: {', '.join(failed)}"] if failed else []) + \
        ([f"No reader key for {', '.join(no_key)}: add one on the desktop, or sign in with Google here."] if no_key else []) + \
        ([f"Their Sheets belong to {', '.join(google)}: sign in with that Google account here."] if google else [])
    _status["error"] = " ".join(errors)
    failed += no_key
    if len(failed) < len(list_viewers()):
        _status["last_refresh"] = time.time()


def _write_bills_due() -> None:
    """For the morning reminder (BillReminder.kt), which reads the file itself."""
    try:
        upcoming.write_for_phone(paths.BILLS_DUE, [(n, _db_file_for(n)) for n in list_viewers()], date_type.today())
    except Exception:
        logger.exception("Couldn't write the bills due")


_NO_KEY = "No profiles yet - link this phone to the desktop, and add your account to it there."
_NO_SHEET = "Couldn't reach Google Sheets - check the connection."


def refresh_all() -> None:
    """Called by server.py's background loop and the app's Refresh button:
    the profile list the desktop sent first (a profile removed there
    disappears here), then each profile's data - one failure doesn't stop
    the others."""
    with _refresh_lock:
        _status["busy"] = "refresh"
        try:
            _apply_list()
            if _readers["registry"] is None:
                _status["error"] = _NO_KEY
                return
            _pull_everyone()
            post_inbox()
        finally:
            _status["busy"] = ""


def _reachable() -> bool:
    """Whether Google answers for one of the profiles: checked before rebuild
    deletes anything."""
    users = {u["username"]: u for u in registry.list_users()}
    for name in list_viewers():
        sheets = _sheets_client(name)
        if sheets is not None:
            try:
                sheets.get_rows(users[name]["spreadsheet_id"], "Transactions")
                return True
            except Exception:
                return False
    return False


def rebuild_all() -> None:
    """Throws away every pulled profile and reads it all from the Sheets
    again. Only copies are lost: nothing is ever edited here. The Google keys and
    browser logins stay. A Sheet is read FIRST, so
    with no connection this changes nothing and says why."""
    with _refresh_lock:
        _status["busy"] = "rebuild"
        try:
            _apply_list()
            if _readers["registry"] is None:
                raise RuntimeError(_NO_KEY)
            if not _reachable():
                raise RuntimeError(_NO_SHEET + " Nothing was deleted.")
            _session_factories.clear()
            published = {_db_file_for(name) for name in list_viewers()}
            for path in (paths.PROFILES).glob("viewer_*.db"):  # also people no longer published
                delete_db_file(path.name)
            for db_file in sorted(published):
                create_empty_db(db_file)
            _pull_everyone()
        except Exception as e:
            _status["error"] = str(e)
            raise
        finally:
            _status["busy"] = ""
