"""Starts the desktop app: python -m app"""
import logging
import socket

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


def wifi_address() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # sends nothing: only picks the network
            return s.getsockname()[0]
        except OSError:
            return "this computer's address"


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    chosen = host()
    if chosen == "0.0.0.0":
        logger.info("Other devices on this Wi-Fi can open http://%s:%s", wifi_address(), settings.app_port)
    uvicorn.run("app.main:app", host=chosen, port=settings.app_port)
