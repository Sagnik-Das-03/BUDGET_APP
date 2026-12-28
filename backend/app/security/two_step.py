"""Two-step login: a 6-digit code from an authenticator app (RFC 6238 TOTP:
SHA-1, 30 seconds, 6 digits), asked after the password.

Who has it on, the secret (encrypted with this computer's key, like the
Google keys: app/security/credentials_crypto.py) and the hashed recovery codes
live in keys/.two_step.json. `who` is "account:<name>" or "admin".

A code counts once: the step it belongs to is kept, and an older or the same
step is refused, so a code seen over someone's shoulder can't be used again.
Wrong codes are limited for every device, this computer too: a code is short.
"""
import base64
import hashlib
import hmac
import secrets
import struct
import threading
import time
from collections import defaultdict
from typing import Optional
from urllib.parse import quote

from app.core import paths
from app.phone_link.store import JsonFile
from app.security import credentials_crypto

STEP, DIGITS, DRIFT = 30, 6, 1  # a step either side: the phone's clock may be a little off
RECOVERY_CODES = 10
PENDING_FOR = 600  # seconds to scan the QR code and type the first code
MAX_WRONG, WRONG_WINDOW = 5, 300
ISSUER = "Budget Tracker"

_lock = threading.Lock()
_pending: dict[str, tuple[str, float]] = {}  # who -> (secret, started)
_wrong: dict[str, list[float]] = defaultdict(list)


class TooManyTries(Exception):
    pass


TOO_MANY = "Too many wrong codes. Try again in a few minutes."
CODE_NEEDED = "Enter the 6-digit code from your authenticator app."
WRONG_CODE = "Wrong code."


def account(name: str) -> str:
    return f"account:{name}"


ADMIN = "admin"


def _file() -> JsonFile:
    return JsonFile(paths.KEYS / ".two_step.json", {})


# ---------- the code itself ----------

def code_at(secret: str, step: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    digest = hmac.new(key, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** DIGITS).zfill(DIGITS)


def _matching_step(secret: str, typed: str, now: float) -> Optional[int]:
    here = int(now // STEP)
    for step in range(here - DRIFT, here + DRIFT + 1):
        if hmac.compare_digest(code_at(secret, step), typed):
            return step
    return None


def _clean(typed: str) -> str:
    return "".join(c for c in (typed or "") if c.isalnum()).upper()


def _hash_recovery(code: str, salt: bytes) -> str:
    return salt.hex() + ":" + hashlib.pbkdf2_hmac("sha256", code.encode(), salt, 200_000).hex()


def _recovery_matches(code: str, stored: str) -> bool:
    salt, _, digest = stored.partition(":")
    return hmac.compare_digest(_hash_recovery(code, bytes.fromhex(salt)).partition(":")[2], digest)


def _new_recovery() -> tuple[list[str], list[str]]:
    shown = [f"{secrets.token_hex(2)}-{secrets.token_hex(2)}".upper() for _ in range(RECOVERY_CODES)]
    return shown, [_hash_recovery(c.replace("-", ""), secrets.token_bytes(16)) for c in shown]


# ---------- turning it on and off ----------

def is_on(who: str) -> bool:
    return who in _file().read()


def recovery_left(who: str) -> int:
    return len((_file().read().get(who) or {}).get("recovery", []))


def begin(who: str, label: str) -> dict:
    """A new secret, kept in memory until the first code proves the app has it."""
    secret = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
    with _lock:
        _pending[who] = (secret, time.monotonic())
    uri = (f"otpauth://totp/{quote(ISSUER)}:{quote(label)}?secret={secret}&issuer={quote(ISSUER)}"
           f"&algorithm=SHA1&digits={DIGITS}&period={STEP}")
    return {"secret": secret, "uri": uri}


def confirm(who: str, typed: str, now: Optional[float] = None) -> list[str]:
    """Turns it on when the code matches the pending secret. The recovery
    codes are shown this once; only their hashes are kept."""
    now = time.time() if now is None else now
    with _lock:
        pending = _pending.get(who)
        if not pending or time.monotonic() - pending[1] > PENDING_FOR:
            _pending.pop(who, None)
            raise ValueError("Start again: the setup timed out.")
        _count_check(who)
        step = _matching_step(pending[0], _clean(typed), now)
        if step is None:
            _count_wrong(who)
            raise ValueError(WRONG_CODE)
        del _pending[who]
        shown, kept = _new_recovery()
        data = _file().read()
        data[who] = {"secret": credentials_crypto.encrypt_text(pending[0]).decode(), "recovery": kept,
                     "last_step": step}
        _file().write(data)
        _wrong.pop(who, None)
    return shown


def turn_off(who: str) -> None:
    with _lock:
        _pending.pop(who, None)
        data = _file().read()
        if data.pop(who, None) is not None:
            _file().write(data)


def rename(old: str, new: str) -> None:
    with _lock:
        data = _file().read()
        if old in data:
            data[new] = data.pop(old)
            _file().write(data)


def new_recovery_codes(who: str) -> list[str]:
    with _lock:
        data = _file().read()
        if who not in data:
            raise ValueError("Two-step login is off.")
        shown, data[who]["recovery"] = _new_recovery()
        _file().write(data)
    return shown


# ---------- checking a code ----------

def _count_check(who: str) -> None:
    now = time.monotonic()
    _wrong[who][:] = [t for t in _wrong[who] if now - t < WRONG_WINDOW]
    if len(_wrong[who]) >= MAX_WRONG:
        raise TooManyTries()


def _count_wrong(who: str) -> None:
    _wrong[who].append(time.monotonic())


def verify(who: str, typed: str, now: Optional[float] = None) -> bool:
    """True for a fresh code from the app or an unused recovery code (which
    is used up). Raises TooManyTries after too many wrong ones."""
    now = time.time() if now is None else now
    typed = _clean(typed)
    with _lock:
        _count_check(who)
        data = _file().read()
        entry = data.get(who)
        if entry is None:
            return True
        if len(typed) == DIGITS and typed.isdigit():
            step = _matching_step(credentials_crypto.decrypt_bytes(entry["secret"].encode()), typed, now)
            if step is not None and step > entry.get("last_step", -1):
                entry["last_step"] = step
                _file().write(data)
                _wrong.pop(who, None)
                return True
        else:
            for stored in entry.get("recovery", []):
                if _recovery_matches(typed, stored):
                    entry["recovery"].remove(stored)
                    _file().write(data)
                    _wrong.pop(who, None)
                    return True
        _count_wrong(who)
        return False
