"""Refuses requests that don't come from this app's own pages, before any
route runs. This computer's own browser is trusted without a login
(app/security/one_login.py), so without this a web page open in that
browser could act on the app:

- **Host**: the name the request was sent to. Only this computer's names and
  plain IP addresses: a web page can point a domain of its own at
  127.0.0.1 (DNS rebinding) and then read the app as if it were that site,
  but the Host it sends is still its own domain.
- **Origin** (or Referer, or Sec-Fetch-Site) on anything that changes data:
  a page on another site may send a form to 127.0.0.1:8000, but its browser
  says where it came from.

A request with none of these (curl, the command line, the phone link) is
let through: no browser page is behind it. More names for this computer can
be allowed with ALLOWED_HOSTS in .env (comma-separated)."""
import ipaddress
import socket
from typing import Optional
from urllib.parse import urlsplit

from starlette.responses import JSONResponse

from app.core.config import UNDER_TEST, settings

SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
WRONG_HOST = "This address isn't one of this computer's, so the app doesn't answer it."
WRONG_ORIGIN = "Refused: this came from another website, not from the app's own page."


def _name_and_port(value: str) -> tuple[str, Optional[str]]:
    value = value.strip().lower()
    if value.startswith("["):  # [::1]:8000
        name, _, rest = value[1:].partition("]")
        return name, (rest[1:] or None) if rest.startswith(":") else None
    name, sep, port = value.rpartition(":")
    return (name, port) if sep and port.isdigit() else (value, None)


def _is_ip(name: str) -> bool:
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def _is_loopback_name(name: str) -> bool:
    if name == "localhost":
        return True
    try:
        return ipaddress.ip_address(name).is_loopback
    except ValueError:
        return False


def known_names() -> set[str]:
    computer = socket.gethostname().lower()
    names = {"localhost", computer, f"{computer}.local"}
    names.update(n.strip().lower() for n in settings.allowed_hosts.split(",") if n.strip())
    if UNDER_TEST:
        names.add("testserver")  # the test client's
    return names


def host_ok(host: Optional[str]) -> bool:
    if not host:
        return True  # HTTP/1.0: no name was used at all
    name, _ = _name_and_port(host)
    return _is_ip(name) or name in known_names()


def same_site(source: str, host: Optional[str]) -> bool:
    """Whether a page at `source` (an Origin or Referer) is this app's own:
    the same name and port the request went to. Pages of this computer
    (localhost, 127.0.0.1) count as one, so a development server on another
    port of this computer works too."""
    parts = urlsplit(source.strip())
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return False  # "null": a sandboxed frame or a file
    origin_name, origin_port = _name_and_port(parts.netloc)
    host_name, host_port = _name_and_port(host or "")
    if _is_loopback_name(origin_name) and _is_loopback_name(host_name):
        return True
    default = "443" if parts.scheme == "https" else "80"
    return origin_name == host_name and (origin_port or default) == (host_port or "80")


def refusal(method: str, headers: dict) -> Optional[str]:
    """Why to refuse this request, or None to let it through."""
    host = headers.get("host")
    if not host_ok(host):
        return WRONG_HOST
    if method in SAFE_METHODS:
        return None
    if headers.get("sec-fetch-site") == "cross-site":
        return WRONG_ORIGIN
    source = headers.get("origin") or headers.get("referer")
    if source is not None and not same_site(source, host):
        return WRONG_ORIGIN
    return None


# On every answer: no other site may show the app inside its own page
# (clickjacking), the browser must not guess file types, links don't tell other
# sites which page they came from, and the page may only run its own scripts
# and talk to this app. FastAPI's /docs and /redoc load from a CDN, so they
# skip the script rule.
SAFETY_HEADERS = [
    (b"x-frame-options", b"DENY"),
    (b"x-content-type-options", b"nosniff"),
    (b"referrer-policy", b"same-origin"),
]
PAGE_RULES = (b"content-security-policy", b"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
              b"img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
              b"base-uri 'self'; form-action 'self'; frame-ancestors 'none'")
_CDN_PAGES = ("/docs", "/redoc")


def _with_safety_headers(path: str, send):
    extra = SAFETY_HEADERS + ([] if path.startswith(_CDN_PAGES) else [PAGE_RULES])

    async def sending(message):
        if message["type"] == "http.response.start":
            names = {k.lower() for k, _ in message.get("headers") or []}
            message["headers"] = list(message.get("headers") or []) + [h for h in extra if h[0] not in names]
        await send(message)
    return sending


class CheckOrigin:
    """Plain ASGI, added last so it runs before everything else."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            send = _with_safety_headers(scope.get("path", ""), send)
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers") or []}
            reason = refusal(scope["method"], headers)
            if reason:
                status = 400 if reason == WRONG_HOST else 403
                return await JSONResponse({"detail": reason}, status_code=status)(scope, receive, send)
        return await self.inner(scope, receive, send)
