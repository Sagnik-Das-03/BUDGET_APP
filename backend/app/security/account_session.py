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
import secrets
import time
from pathlib import Path
from typing import Optional

from app.core.config import BASE_DIR

_SECRET_PATH = BASE_DIR / "data" / ".account_session_secret"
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


def create_token(account_username: str) -> str:
    expiry = int(time.time()) + TOKEN_TTL_SECONDS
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
        if int(expiry_str) < time.time():
            return None
    except ValueError:
        return None
    return account_username
