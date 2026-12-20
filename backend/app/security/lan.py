"""The password other devices on the Wi-Fi need while SHARE_ON_WIFI is on. This
computer itself is never asked. The phone app has its own (auth.py)."""
import hashlib
import ipaddress
import time
from base64 import b64decode
from collections import defaultdict
from typing import Optional

from app.security.user_registry import registry

MAX_WRONG, FORGET_AFTER = 10, 300  # wrong passwords per device, in seconds

_wrong: dict[str, list[float]] = defaultdict(list)
# Checking a password is slow on purpose, and a page makes a dozen requests.
_right: set[str] = set()


def is_this_computer(host: Optional[str]) -> bool:
    try:
        address = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    return (getattr(address, "ipv4_mapped", None) or address).is_loopback


def refusal(host: Optional[str], authorization: Optional[str]) -> Optional[int]:
    """None lets the request in; otherwise the status to answer with."""
    if is_this_computer(host):
        return None
    stored = registry.get_lan_auth()
    if not stored:
        return 403
    seen = hashlib.sha256(f"{stored['username']}:{stored['password_hash']}:{authorization}".encode()).hexdigest()
    if seen in _right:
        return None
    now, device = time.monotonic(), host or ""
    _wrong[device] = [t for t in _wrong[device] if now - t < FORGET_AFTER]
    if len(_wrong[device]) >= MAX_WRONG:
        return 429
    if not authorization:  # the browser's first request, before it asks
        return 401
    try:
        username, _, password = b64decode(authorization.split(" ", 1)[1], validate=True).decode("utf-8").partition(":")
    except (IndexError, ValueError):
        username = password = ""
    if not registry.verify_lan_auth(username, password):
        _wrong[device].append(now)
        return 401
    _wrong.pop(device, None)
    if len(_right) > 100:
        _right.clear()
    _right.add(seen)
    return None
