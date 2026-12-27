"""Signed session tokens for an Account login (see app/security/user_registry.py's
accounts). Unlike the Android read-only host's plain `viewer` cookie (just a
name, trusted because it's only ever SET right after a password check, and
only ever gates read-only viewing), this token has to be unforgeable on its
own: dropping a tenant's own password once it belongs to an account (see
UserRegistry.set_tenant_account) makes the account login the ONLY thing
standing between a request and switching into - and from then on writing
into - every tenant that account owns. A bare `account=sagnik` cookie would
let anyone with access to this browser profile just type that in and skip
the login entirely, so the token is HMAC-signed with a secret generated once
and kept server-side, the same hand-rolled PBKDF2/HMAC style already used for
password hashing in user_registry.py rather than pulling in a JWT library for
one signed string."""
import hashlib
import hmac
import json
import secrets
import threading
import time
from typing import Optional

from app.core import paths

_SECRET_PATH = paths.SESSION_SECRET
# Logins that no longer count before they expire: a name's logins from before
# its password changed ("after"), and single tokens logged out ("ended").
# Also the logins themselves, for Signed-in devices ("logins"): one per
# password typed, holding every token made from it (a tab's, a profile's).
# They keep a hash of each token's signature, never the signature: with the
# name and expiry, that would be the token itself.
_ENDED_PATH = paths.ENDED_LOGINS
_ended_lock = threading.RLock()  # verify_token may write "last used" while a change holds it
# A profile opened by another device gets a token for "profile.<name>"
# (app/security/one_login.py). Usernames can't contain ".", so it can never
# pass for an account's login.
PROFILE_PREFIX = "profile."
TOKEN_TTL_SECONDS = 30 * 24 * 60 * 60  # 30 days - matches the viewer cookie's own max_age
SEEN_EVERY = 300  # "last used" is written at most this often per login, not on every request

_secret: Optional[bytes] = None


def _secret_bytes() -> bytes:
    global _secret
    if _secret is not None:
        return _secret
    _SECRET_PATH.parent.mkdir(parents=True, exist_ok=True)
    if _SECRET_PATH.exists():
        _secret = bytes.fromhex(_SECRET_PATH.read_text().strip())
    else:
        _secret = secrets.token_bytes(32)
        _SECRET_PATH.write_text(_secret.hex())
    return _secret


_PARTS = ("after", "ended", "logins", "unlisted_after")


def _load_ended() -> dict:
    try:
        data = json.loads(_ENDED_PATH.read_text(encoding="utf-8"))
        return {part: dict(data.get(part, {})) for part in _PARTS}
    except (OSError, ValueError):
        return {part: {} for part in _PARTS}


def _save_ended(data: dict) -> None:
    now = time.time()
    data["ended"] = {sig: expiry for sig, expiry in data["ended"].items() if expiry > now}  # expired anyway
    for login in data["logins"].values():
        login["tokens"] = {h: expiry for h, expiry in login["tokens"].items() if expiry > now}
    data["logins"] = {lid: login for lid, login in data["logins"].items() if login["tokens"]}
    _ENDED_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = _ENDED_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    tmp.replace(_ENDED_PATH)


def end_logins(*names: str) -> None:
    """Every login of these names made before now stops counting: after a
    password change, on every browser and device. Whoever changed it gets a
    new token right after (create_token), which still counts."""
    with _ended_lock:
        data = _load_ended()
        for name in names:
            data["after"][name] = time.time()
        data["logins"] = {lid: login for lid, login in data["logins"].items() if login["name"] not in names}
        _save_ended(data)


def end_token(token: Optional[str]) -> None:
    """Logging out: this one login stops counting, even if a copy was kept."""
    if not token or verify_token(token) is None:
        return
    _, expiry, sig = token.split(":")
    with _ended_lock:
        data = _load_ended()
        data["ended"][sig] = float(expiry)
        for login in data["logins"].values():
            login["tokens"].pop(_hash(sig), None)
        _save_ended(data)


def _hash(sig: str) -> str:
    return hashlib.sha256(sig.encode()).hexdigest()[:32]


def _login_of(data: dict, token: Optional[str]) -> Optional[str]:
    if not token or token.count(":") != 2:
        return None
    h = _hash(token.rsplit(":", 1)[1])
    return next((lid for lid, login in data["logins"].items() if h in login["tokens"]), None)


def create_token(account_username: str, device: str = "", where: str = "", joins: Optional[str] = None) -> str:
    """A new login, or with joins (a token that still counts) one more token
    of that login: a tab's, or a profile it opened. Signing that login out
    ends them all."""
    # To the microsecond, so a login made just after a password change is
    # told apart from one made just before it (end_logins).
    expiry = f"{time.time() + TOKEN_TTL_SECONDS:.6f}"
    payload = f"{account_username}:{expiry}"
    sig = hmac.new(_secret_bytes(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    joins = joins if verify_token(joins) else None
    with _ended_lock:
        data = _load_ended()
        lid = _login_of(data, joins)
        if lid is None:
            now = time.time()
            lid = secrets.token_hex(8)
            data["logins"][lid] = {"name": account_username, "device": device, "where": where,
                                   "created": now, "seen": now, "tokens": {}}
        data["logins"][lid]["tokens"][_hash(sig)] = float(expiry)
        _save_ended(data)
    return f"{payload}:{sig}"


def logins_of(name: str, current: Optional[str]) -> list[dict]:
    """Where name is logged in, newest use first. current: this request's
    token, to mark its own login."""
    data = _load_ended()
    here = _login_of(data, current)
    rows = [{"id": lid, "device": login["device"], "where": login["where"], "created": login["created"],
             "seen": login["seen"], "current": lid == here}
            for lid, login in data["logins"].items() if login["name"] == name]
    return sorted(rows, key=lambda r: (not r["current"], -r["seen"]))


def end_login(name: str, lid: str) -> bool:
    """Signs one login of name out: every token made from it stops counting."""
    with _ended_lock:
        data = _load_ended()
        login = data["logins"].get(lid)
        if not login or login["name"] != name:
            return False
        data["ended"].update(login["tokens"])  # by hash: a token's check looks for both
        del data["logins"][lid]
        _save_ended(data)
    return True


def end_other_logins(name: str, current: str, also: tuple = (), profiles: tuple | list = ()) -> int:
    """Every login of name but this request's (current, and the other tokens
    this browser sent: also) stops counting, with its profiles' tokens. So do
    tokens from before logins were listed, of name and of profiles."""
    with _ended_lock:
        data = _load_ended()
        here = _login_of(data, current)
        if here is None:  # this browser's own login is older than the list: list it now
            here = secrets.token_hex(8)
            now = time.time()
            data["logins"][here] = {"name": name, "device": "", "where": "", "created": now, "seen": now, "tokens": {}}
        for token in (current, *also):
            if verify_token(token):
                _, expiry, sig = token.split(":")
                data["logins"][here]["tokens"][_hash(sig)] = float(expiry)
        others = [lid for lid, login in data["logins"].items() if login["name"] == name and lid != here]
        for lid in others:
            data["ended"].update(data["logins"].pop(lid)["tokens"])
        now = time.time()
        for n in (name, *[PROFILE_PREFIX + p for p in profiles]):
            data["unlisted_after"][n] = now
        _save_ended(data)
    return len(others)


def verify_token(token: Optional[str]) -> Optional[str]:
    """Returns the account username if the token is validly signed and not
    expired, else None - account usernames can't contain ':' (see
    UserRegistry.validate_username's charset), so splitting on it is
    unambiguous."""
    if not token:
        return None
    parts = token.split(":")
    if len(parts) != 3:
        return None
    account_username, expiry_str, sig = parts
    payload = f"{account_username}:{expiry_str}"
    expected = hmac.new(_secret_bytes(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return None
    try:
        expiry = float(expiry_str)  # whole seconds in tokens made before v1.57
    except ValueError:
        return None
    if expiry < time.time():
        return None
    ended = _load_ended()
    issued = expiry - TOKEN_TTL_SECONDS
    h = _hash(sig)
    if sig in ended["ended"] or h in ended["ended"] or issued < ended["after"].get(account_username, 0):
        return None
    lid = next((lid for lid, login in ended["logins"].items() if h in login["tokens"]), None)
    if lid is None:
        # Made before logins were listed: ends with "Sign out everywhere else".
        return None if issued < ended["unlisted_after"].get(account_username, 0) else account_username
    if time.time() - ended["logins"][lid]["seen"] > SEEN_EVERY:
        with _ended_lock:
            data = _load_ended()
            if lid in data["logins"]:
                data["logins"][lid]["seen"] = time.time()
                _save_ended(data)
    return account_username
