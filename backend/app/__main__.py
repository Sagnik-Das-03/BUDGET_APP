"""Starts the desktop app: python -m app"""
import logging
import socket
import sys
from typing import Optional

import uvicorn

from app.core.config import settings
from app.security.user_registry import registry

logger = logging.getLogger("budget_tracker.start")


def host() -> str:
    """Every address if SHARE_ON_WIFI is on and has a password, else only this
    computer."""
    if not settings.share_on_wifi:
        return "127.0.0.1"
    if not registry.get_lan_auth():
        logger.warning("SHARE_ON_WIFI is on, but there is no password for it, so the app is open on this computer only. "
                       "Set one: python -m app.cli set-lan-password --username <name>")
        return "127.0.0.1"
    return "0.0.0.0"


def wifi_address() -> Optional[str]:
    """This computer's address on the network, or None without one."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # sends nothing: only picks the network
            return s.getsockname()[0]
        except OSError:
            return None


def addresses(chosen: str) -> str:
    """What the window shows once the app is ready."""
    lines = [f"This computer:  http://127.0.0.1:{settings.app_port}"]
    if chosen == "0.0.0.0":
        address = wifi_address()
        lines.append(f"Other devices:  http://{address}:{settings.app_port}  (same Wi-Fi, asks for the password)" if address
                     else "Other devices:  not now, this computer isn't on a network")
    elif settings.share_on_wifi:
        lines.append("Other devices:  no, sharing has no password yet (python -m app.cli set-lan-password --username <name>)")
    else:
        lines.append("Other devices:  no, Wi-Fi sharing is off (SHARE_ON_WIFI in backend\\.env)")
    bar = "=" * 60
    return "\n".join(["", bar, " Budget Tracker is ready", *(f"   {line}" for line in lines), bar, ""])


class Server(uvicorn.Server):
    """Shows the addresses after the start-up messages, not above them."""

    async def startup(self, sockets=None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            print(addresses(self.config.host), flush=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    server = Server(uvicorn.Config("app.main:app", host=host(), port=settings.app_port))
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    if not server.started:
        sys.exit(3)
