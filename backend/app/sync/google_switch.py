"""Switching an account between a Google key and Google sign-in, both ways
(docs/plans/switch-google-way.md).

Key -> sign-in: every profile is synced first, then Google's sign-in runs as
for a new sign-in account. Only when it comes back does the account become a
sign-in account (finish_signin, from the sign-in's callback); the new Sheets
are made there, from the app's data (app/sync/new_sheets.py).

Sign-in -> key: the same Sheets stay. Each is shared with the key's address,
the key must open every one, and only then does the key replace the sign-in.

Tests never reach Google: the Sheets services are passed in."""
import logging
import threading
import time
from typing import Callable, Optional

from app.core.db import session_for
from app.core.errors import ShownError, describe
from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
from app.repositories.transactions import TransactionRepository
from app.security import google_signin, keys
from app.security.user_registry import registry
from app.sync import scheduler

log = logging.getLogger(__name__)

_lock = threading.Lock()
_to_signin: dict[str, float] = {}  # account -> when its switch to sign-in started


class NotReady(ShownError):
    """The switch can't go ahead; the message says why."""


def _sheet(user: dict) -> Optional[str]:
    with session_for(user["db_file"]) as session:
        return AppSettingRepository(session).get(SPREADSHEET_ID_KEY) or user.get("spreadsheet_id") or None


def _conflicts(user: dict) -> int:
    with session_for(user["db_file"]) as session:
        return TransactionRepository(session).count_waiting()[1]


def profiles(account: str) -> list[dict]:
    """Each profile of the account: its Sheet, if any, and open conflicts."""
    return [{"name": u["username"], "sheet": _sheet(u), "conflicts": _conflicts(u)}
            for u in registry.tenants_for_account(account) if u.get("db_file")]


def sync_all(account: str) -> list[dict]:
    """Every profile with a Sheet pulled and sent now; each one's error ("" if
    it went fine) and conflicts after it."""
    out = []
    for row in profiles(account):
        if not row["sheet"]:
            continue
        try:
            if registry.stored_active() == row["name"]:
                summary = scheduler.run_once(wait=60, asked=True)
                error = summary.get("error") or "; ".join(summary.get("errors") or []) \
                    or ("Another sync didn't finish in time." if summary.get("queued") else "")
            else:
                error = scheduler.sync_profile(row["name"]) or ""
        except Exception as e:
            log.exception("Couldn't sync %s before switching", row["name"])
            error = describe(e)  # the details are in the log
        user = registry.get_user(row["name"])
        out.append({"name": row["name"], "error": error, "conflicts": _conflicts(user) if user else 0})
    return out


def _check_synced(done: list[dict]) -> None:
    stuck = [f"{r['name']}: {r['error']}" for r in done if r["error"]] \
        + [f"{r['name']}: {r['conflicts']} conflict(s) to decide on the Conflicts page" for r in done if r["conflicts"]]
    if stuck:
        raise NotReady("Not switched: every profile must sync first, with no conflicts left, "
                       "or a change in an old Sheet would stay behind. " + "; ".join(stuck))


# ---------- key -> sign-in ----------

def start_signin(account: str) -> list[dict]:
    """Syncs every profile, then lets the account sign in with Google
    (signin_pending) for the next STATE_SECONDS."""
    if registry.google_way(account) == "signin":
        raise NotReady(f"{account} already signs in with Google.")
    if google_signin.read_client() is None:
        raise NotReady("Admin has to set the Google sign-in client first (Admin > Google sign-in).")
    done = sync_all(account)
    _check_synced(done)
    with _lock:
        _to_signin[account] = time.monotonic()
    return done


def signin_pending(account: str) -> bool:
    with _lock:
        started = _to_signin.get(account)
        if started is not None and time.monotonic() - started > google_signin.STATE_SECONDS:
            del _to_signin[account]
            started = None
    return started is not None


def finish_signin(account: str) -> bool:
    """The sign-in came back: a pending switch makes it a sign-in account.
    True if it switched now."""
    if not signin_pending(account):
        return False
    with _lock:
        _to_signin.pop(account, None)
    registry.set_google_way(account, "signin")
    log.info("%s switched to Google sign-in", account)
    return True


def cancel_signin(account: str) -> None:
    with _lock:
        _to_signin.pop(account, None)


# ---------- sign-in -> key ----------

def to_key(account: str, key_text: str, signed_in, with_key: Callable[[str], object]) -> list[str]:
    """signed_in: a Sheets service with the account's sign-in; with_key(text):
    one with the new key. The profiles whose Sheet moved over."""
    if registry.google_way(account) != "signin":
        raise NotReady(f"{account} already uses a service account key.")
    try:
        info = keys.check(key_text)
    except ValueError as e:
        raise NotReady(str(e)) from None
    address = info["client_email"]
    rows = [r for r in profiles(account) if r["sheet"]]
    for row in rows:
        try:
            signed_in.share_with(row["sheet"], address, "writer")
        except Exception:
            log.exception("Couldn't share %s's Sheet with the key", row["name"])
            raise NotReady(f"Not switched: {row['name']}'s Sheet couldn't be shared with {address}. "
                           "Check that you're still signed in, and try again.") from None
    key = with_key(key_text)
    for row in rows:
        try:
            key.get_sheets(row["sheet"])
        except Exception:
            raise NotReady(f"Not switched: the key can't open {row['name']}'s Sheet yet. "
                           "Google can take a minute to pass the sharing on; try again.") from None
    # The sign-in ends at Google only if no other app account uses the same
    # Google account: ending it there would sign that one out too.
    if not google_signin.same_google(account):
        google_signin.revoke(account)
    keys.set_account_key(account, "writer", key_text)
    registry.set_google_way(account, "key")
    log.info("%s switched to a service account key", account)
    return [r["name"] for r in rows]
