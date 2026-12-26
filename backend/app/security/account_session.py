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
from pathlib import Path
from typing import Optional

from app.core.config import BASE_DIR

_SECRET_PATH = BASE_DIR / "data" / ".account_session_secret"
# Logins that no longer count before they expire: a name's logins from before
# its password changed ("after"), and single tokens logged out ("ended").
_ENDED_PATH = BASE_DIR / "data" / ".ended_logins.json"
_ended_lock = threading.Lock()
# A profile opened by another device gets a token for "profile.<name>"
# (app/security/one_login.py). Usernames can't contain ".", so it can never
# pass for an account's login.
PROFILE_PREFIX = "profile."
TOKEN_TTL_SECONDS = 30 * 24 * 60 * 60  # 30 days - matches the viewer cookie's own max_age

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


def _load_ended() -> dict:
    try:
        data = json.loads(_ENDED_PATH.read_text(encoding="utf-8"))
        return {"after": dict(data.get("after", {})), "ended": dict(data.get("ended", {}))}
    except (OSError, ValueError):
        return {"after": {}, "ended": {}}


def _save_ended(data: dict) -> None:
    now = time.time()
    data["ended"] = {sig: expiry for sig, expiry in data["ended"].items() if expiry > now}  # expired anyway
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
        _save_ended(data)


def end_token(token: Optional[str]) -> None:
    """Logging out: this one login stops counting, even if a copy was kept."""
    if not token or verify_token(token) is None:
        return
    _, expiry, sig = token.split(":")
    with _ended_lock:
        data = _load_ended()
        data["ended"][sig] = float(expiry)
        _save_ended(data)


def create_token(account_username: str) -> str:
    # To the microsecond, so a login made just after a password change is
    # told apart from one made just before it (end_logins).
    expiry = f"{time.time() + TOKEN_TTL_SECONDS:.6f}"
    payload = f"{account_username}:{expiry}"
    sig = hmac.new(_secret_bytes(), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{payload}:{sig}"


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
    if sig in ended["ended"] or issued < ended["after"].get(account_username, 0):
        return None
    return account_username
