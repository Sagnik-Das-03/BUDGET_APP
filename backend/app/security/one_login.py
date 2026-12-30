"""One login for the other devices on the Wi-Fi: their account (or a profile's
own password, for one without an account). No separate LAN password.

- Until a browser has logged in it gets the page itself and the few calls the
  login screen makes; every other /api/ call is refused.
- Each browser then works in its own profile (PROFILE_COOKIE), so one device
  opening a profile never moves another, nor this computer.
- Wrong passwords are limited per device and per account.
- Each tab of this computer's own browser keeps its own profile too: the tab
  sends the token it got when it opened one (TAB_HEADER, from sessionStorage),
  so opening a profile in one tab doesn't move the others. Its account login
  too (ACCOUNT_HEADER), so two tabs can be logged into two accounts.

The desktop never asks this computer itself, and only asks the others while
SHARE_ON_WIFI is on. The phone (read-only mode) asks everyone, its own app
included."""
import ipaddress
import re
import threading
import time
from collections import defaultdict
from contextvars import ContextVar
from typing import Optional

from app.core.config import settings
from app.security.account_session import PROFILE_PREFIX as _PROFILE_PREFIX, create_token, verify_token
from app.security.user_registry import registry

PROFILE_COOKIE = "profile_session"

# What the login screen needs before anyone has logged in. Nothing here shows
# money or settings: the account names, whether this server is read-only.
_OPEN = [(method, re.compile(path)) for method, path in (
    ("GET", r"/health"),
    ("GET", r"/api/capabilities"),
    ("GET", r"/api/account"),
    ("GET", r"/api/account/me"),
    ("POST", r"/api/account/login"),
    ("POST", r"/api/account/logout"),
    ("POST", r"/api/users/[A-Za-z0-9_-]+/activate"),
    ("POST", r"/api/link"),  # the phone link proves itself with its own key
    # Updates, on the login screen too. All three answer this computer only
    # (app/api/update.py): another device gets nothing, can't ask or start one.
    ("GET", r"/api/update"),
    ("POST", r"/api/update"),
    ("POST", r"/api/update/check"),
)]

MAX_PER_DEVICE, DEVICE_WINDOW = 10, 300
MAX_PER_NAME, NAME_WINDOW = 20, 900

_other_device: ContextVar[bool] = ContextVar("other_device", default=False)
_profile_token: ContextVar[Optional[str]] = ContextVar("profile_token", default=None)
_tab_token: ContextVar[Optional[str]] = ContextVar("tab_token", default=None)
TAB_HEADER = "x-profile-token"
_host: ContextVar[Optional[str]] = ContextVar("host", default=None)


def applies() -> bool:
    return settings.read_only_mode or settings.share_on_wifi


def is_this_computer(host: Optional[str]) -> bool:
    try:
        address = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    return (getattr(address, "ipv4_mapped", None) or address).is_loopback


def trusted(host: Optional[str]) -> bool:
    """The desktop's own browser. The phone trusts nobody: its own app's page
    logs in like any other."""
    return not settings.read_only_mode and is_this_computer(host)


# ---------- per browser ----------

def profile_token(name: str, joins: Optional[str] = None) -> str:
    """joins: the account login that opened it, so signing that out ends this too."""
    return create_token(_PROFILE_PREFIX + name, joins=joins)


def profile_in(token: Optional[str]) -> Optional[str]:
    value = verify_token(token)
    if not value or not value.startswith(_PROFILE_PREFIX):
        return None
    name = value[len(_PROFILE_PREFIX):]
    return name if registry.exists(name) else None


ACCOUNT_COOKIE = "account_session"
ACCOUNT_HEADER = "x-account-token"


def with_tab_account(scope: dict, host: Optional[str]) -> dict:
    """A tab of this computer that logged into its own account sends that
    login with each call: it stands in for the browser's one login cookie, so
    every check that reads the cookie sees this tab's account. Only here, as
    the tab's profile: another device keeps one profile per browser."""
    headers = scope.get("headers") or []
    token = next((v.decode("latin-1") for k, v in headers if k == ACCOUNT_HEADER.encode()), None)
    account = verify_token(token) if token and trusted(host) else None
    if not account or not registry.account_exists(account):
        return scope
    cookies = [c for k, v in headers if k == b"cookie" for c in v.decode("latin-1").split(";")
               if c.strip() and c.split("=", 1)[0].strip() != ACCOUNT_COOKIE]
    cookie = "; ".join([c.strip() for c in cookies] + [f"{ACCOUNT_COOKIE}={token}"])
    return {**scope, "headers": [(k, v) for k, v in headers if k != b"cookie"] + [(b"cookie", cookie.encode("latin-1"))]}


def begin(host: Optional[str], cookies: dict, headers=None) -> bool:
    """For each request: whether it comes from another device. Remembered for
    the length of the request (ContextVars, copied into route threads)."""
    other = applies() and not trusted(host)
    _other_device.set(other)
    _host.set(host)
    _profile_token.set(cookies.get(PROFILE_COOKIE) if other else None)
    _tab_token.set((headers or {}).get(TAB_HEADER) if trusted(host) else None)
    return other


def tab_profile() -> Optional[str]:
    """The profile this tab of this computer's browser has open, if it said."""
    return profile_in(_tab_token.get())


def other_device() -> bool:
    return _other_device.get()


def host() -> Optional[str]:
    """The address this request came from."""
    return _host.get()


def request_profile() -> Optional[str]:
    """The profile this other device has open, if any."""
    return profile_in(_profile_token.get())


def allowed(method: str, path: str, cookies: dict) -> bool:
    if path not in ("/health", "/openapi.json") and not path.startswith("/api/"):
        return True  # the page itself: it shows nothing until a login
    if any(m == method and p.fullmatch(path) for m, p in _OPEN):
        return True
    account = verify_token(cookies.get(ACCOUNT_COOKIE))
    return bool(account and registry.account_exists(account)) or profile_in(cookies.get(PROFILE_COOKIE)) is not None


# The one every account gets at setup until its owner picks their own
# (frontend/src/pages/Login.tsx): known to everyone, so never enough here.
SETUP_PASSWORD = "password"


def fit_for_other_devices(password_hash: Optional[str], typed: str) -> bool:
    """"No password yet = open" is for this computer, not the whole Wi-Fi."""
    return bool(password_hash) and typed != SETUP_PASSWORD


# ---------- wrong passwords ----------

class TooManyTries(Exception):
    pass


_lock = threading.Lock()
_wrong_device: dict[str, list[float]] = defaultdict(list)
_wrong_name: dict[str, list[float]] = defaultdict(list)


def _recent(times: list[float], window: int, now: float) -> list[float]:
    times[:] = [t for t in times if now - t < window]
    return times


def check(host: Optional[str], name: str) -> None:
    """Before a password is checked. This computer is never held back."""
    if trusted(host):
        return
    now = time.monotonic()
    with _lock:
        if len(_recent(_wrong_device[host or ""], DEVICE_WINDOW, now)) >= MAX_PER_DEVICE \
                or len(_recent(_wrong_name[name.casefold()], NAME_WINDOW, now)) >= MAX_PER_NAME:
            raise TooManyTries()


def wrong(host: Optional[str], name: str) -> None:
    if trusted(host):
        return
    now = time.monotonic()
    with _lock:
        _wrong_device[host or ""].append(now)
        _wrong_name[name.casefold()].append(now)


def right(host: Optional[str]) -> None:
    with _lock:
        _wrong_device.pop(host or "", None)


TOO_MANY = "Too many wrong passwords. Try again in a few minutes."
