"""Lets the app stop itself ("Sync and close"): the server started by
`python -m app` (app/__main__.py) hands over how to stop it. Stopping runs the
usual shutdown, which sends every profile's unsent changes first
(app/main.py on_shutdown)."""
import threading
from typing import Callable, Optional

_stop: Optional[Callable[[], None]] = None


def set_stopper(stop: Callable[[], None]) -> None:
    global _stop
    _stop = stop


def available() -> bool:
    return _stop is not None


def stop_soon(delay: float = 0.5) -> None:
    """After `delay`, so the answer to the request that asked still gets out."""
    if _stop is not None:
        timer = threading.Timer(delay, _stop)
        timer.daemon = True
        timer.start()
