"""Who is using this phone's server, for the app's Connections card. Kept in
memory only and gone when the app stops: this is a glance at the last few
hours, not a log of anyone's browsing - so paths aren't recorded, only counts.

Blocked devices are the exception: that list is a file, so a block outlives a
restart. It goes by network address, which every browser on a device shares. A
router can hand a device a new address later, so it's a way to turn someone
away, not a replacement for changing the LAN password.
"""
import ipaddress
import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger("budget_tracker.traffic")

ACTIVE_SECONDS = 60  # a page left open polls at least this often
MAX_DEVICES = 50

_lock = threading.Lock()
_devices: dict[tuple[str, str], dict] = {}
_blocked: Optional[set[str]] = None  # None until first read from its file

_SYSTEMS = [("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Windows", "Windows"),
            ("CrOS", "ChromeOS"), ("Mac OS X", "Mac"), ("Linux", "Linux")]
# Order matters: Edge and Samsung Internet also say "Chrome", Chrome also says "Safari".
_BROWSERS = [("Edg", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"), ("MiuiBrowser", "Mi Browser"),
             ("Firefox", "Firefox"), ("FxiOS", "Firefox"), ("CriOS", "Chrome"), ("Chrome", "Chrome"), ("Safari", "Safari")]


def describe(user_agent: str) -> str:
    system = next((name for mark, name in _SYSTEMS if mark in user_agent), "")
    browser = next((name for mark, name in _BROWSERS if mark in user_agent), "")
    if browser and system:
        return f"{browser} on {system}"
    if browser or system:
        return browser or system
    # A script or a tool names itself first ("curl/8.5"). Plain characters only:
    # this is text a stranger on the network chose.
    return re.sub(r"[^A-Za-z0-9 ._-]", "", user_agent.split("/")[0])[:30] or "Unknown"


def _is_loopback(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def _blocked_file() -> Path:
    import env_setup  # noqa: F401 - sets BUDGET_TRACKER_HOME
    return Path(os.environ["BUDGET_TRACKER_HOME"]) / "blocked_devices.json"


def _blocked_ips() -> set[str]:
    """Call with _lock held."""
    global _blocked
    if _blocked is None:
        path = _blocked_file()
        try:
            _blocked = set(json.loads(path.read_text())) if path.exists() else set()
        except (OSError, ValueError, TypeError):
            logger.exception("Couldn't read %s - nobody is blocked", path)
            _blocked = set()
    return _blocked


def is_blocked(ip: str) -> bool:
    with _lock:
        return ip in _blocked_ips()


def set_blocked(ip: str, blocked: bool) -> None:
    global _blocked
    if blocked and _is_loopback(ip):
        raise ValueError("This phone can't block itself.")
    with _lock:
        ips = _blocked_ips() | {ip} if blocked else _blocked_ips() - {ip}
        path = _blocked_file()
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(sorted(ips)))
        os.replace(temporary, path)
        _blocked = ips


def clear_history() -> None:
    """Forgets who connected. Blocked devices stay blocked."""
    with _lock:
        _devices.clear()


def record(ip: str, user_agent: str, profile: Optional[str] = None,
           wrong_lan_password: Optional[bytes] = None, wrong_login: bool = False) -> None:
    """`profile` is None when the request says nothing about who is logged in."""
    now = time.time()
    with _lock:
        key = (ip, describe(user_agent))
        device = _devices.get(key)
        if device is None:
            if len(_devices) >= MAX_DEVICES:
                del _devices[min(_devices, key=lambda k: _devices[k]["last_seen"])]
            device = _devices[key] = {"first_seen": now, "requests": 0, "wrong_passwords": 0, "profile": "",
                                      "last_wrong": None}
        device["last_seen"] = now
        device["requests"] += 1
        # A page sends the same wrong LAN password with every request it makes,
        # so a repeat isn't another guess. Only its hash is kept.
        wrong = hash(wrong_lan_password) if wrong_lan_password else None
        if wrong_login or (wrong is not None and wrong != device["last_wrong"]):
            device["wrong_passwords"] += 1
        if wrong is not None:
            device["last_wrong"] = wrong
        if profile is not None:
            device["profile"] = profile


def snapshot() -> list[dict]:
    now = time.time()
    with _lock:
        blocked = _blocked_ips()
        rows = [
            {"ip": ip, "device": device, "loopback": _is_loopback(ip), "blocked": ip in blocked,
             "active": ip not in blocked and now - d["last_seen"] < ACTIVE_SECONDS,
             **{k: v for k, v in d.items() if k != "last_wrong"}}
            for (ip, device), d in _devices.items()
        ]
        # Still listed after the history is cleared, or it couldn't be undone.
        rows += [
            {"ip": ip, "device": "Blocked device", "loopback": False, "blocked": True, "active": False,
             "first_seen": 0, "last_seen": 0, "requests": 0, "wrong_passwords": 0, "profile": ""}
            for ip in sorted(blocked - {ip for ip, _ in _devices})
        ]
    return sorted(rows, key=lambda r: -r["last_seen"])


def traffic_json() -> str:
    return json.dumps(snapshot())


class TrafficMiddleware:
    """Outermost, so refused requests are seen too. `profile_of` turns the
    request's cookies into the profile it has open, or None."""

    def __init__(self, app, profile_of):
        self.app = app
        self.profile_of = profile_of

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        ip = (scope.get("client") or ("unknown",))[0]
        agent = dict(scope["headers"]).get(b"user-agent", b"").decode("latin-1")[:400]
        if is_blocked(ip):
            record(ip, agent, profile="")
            await send({"type": "http.response.start", "status": 403,
                        "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
            return await send({"type": "http.response.body", "body": b"This device has been blocked."})
        status = 500

        async def watch(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, watch)
        finally:
            headers = dict(scope["headers"])
            path = scope["path"]
            is_api = path.startswith("/api/")
            # /api/account/me also answers 401 for "not logged in yet".
            refused = is_api and status == 401 and path != "/api/account/me"
            record(
                ip, agent,
                profile=(self.profile_of(scope) or "") if is_api and status < 400 else None,
                wrong_lan_password=headers.get(b"authorization") if refused else None,
                wrong_login=status == 403 and path in ("/api/account/login", "/api/users/admin/activate"),
            )
