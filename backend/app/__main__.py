"""Starts the desktop app: python -m app"""
import logging
import sys

import uvicorn

from app.core.config import settings
from app.core.wifi_sharing import wifi_address

logger = logging.getLogger("budget_tracker.start")


def host() -> str:
    """Every address if Wi-Fi sharing is on (Admin page, or SHARE_ON_WIFI until
    it was switched there), else only this computer. Other devices log in with
    their account (app/security/one_login.py)."""
    return "0.0.0.0" if settings.share_on_wifi else "127.0.0.1"


def addresses(chosen: str) -> str:
    """What the window shows once the app is ready."""
    lines = [f"This computer:  http://127.0.0.1:{settings.app_port}"]
    if chosen == "0.0.0.0":
        address = wifi_address()
        lines.append(f"Other devices:  http://{address}:{settings.app_port}  (same Wi-Fi, log in with your account)" if address
                     else "Other devices:  not now, this computer isn't on a network")
    else:
        lines.append("Other devices:  no, Wi-Fi sharing is off (Admin page > Wi-Fi sharing)")
    bar = "=" * 60
    return "\n".join(["", bar, " Budget Tracker is ready", *(f"   {line}" for line in lines), bar, ""])


# How long closing waits for requests still under way. Without a limit, one
# that never finishes (a phone or browser that stalled half way through
# sending) kept the program running after it stopped answering: the update's
# setup then couldn't replace its files and rolled back.
CLOSE_GRACE_SECONDS = 5


class Server(uvicorn.Server):
    """Shows the addresses after the start-up messages, not above them."""

    async def startup(self, sockets=None) -> None:
        await super().startup(sockets=sockets)
        if self.started:
            print(addresses(self.config.host), flush=True)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    from app.core import wifi_sharing
    wifi_sharing.apply()  # before host(): what the Admin page chose
    server = Server(uvicorn.Config("app.main:app", host=host(), port=settings.app_port,
                                   timeout_graceful_shutdown=CLOSE_GRACE_SECONDS))
    from app.core import shutdown
    shutdown.set_stopper(lambda: setattr(server, "should_exit", True))  # "Sync and close"
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    if not server.started:
        sys.exit(3)
