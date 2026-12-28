"""Wi-Fi sharing, switched on the Admin page (app/api/wifi_sharing.py) rather
than SHARE_ON_WIFI in .env, which stays the value until it's switched there
once. Saved in the data folder, so it survives updates.

Which addresses the app answers on is fixed when it starts (app/__main__.py),
so a change takes effect at the next start. The installed app restarts itself:
its launcher closes it the usual way (every profile's changes sent first) and
starts it again."""
import socket
import subprocess
from typing import Optional

from app.core import keeper, paths
from app.core.config import INSTALLED, settings
from app.phone_link.store import JsonFile
from app.security.user_registry import ADMIN_USERNAME, registry

_file = JsonFile(paths.STATE / "wifi_sharing.json", {})
_FROM_ENV = settings.share_on_wifi  # before apply() changes it


def saved() -> bool:
    """What the Admin page chose; SHARE_ON_WIFI until it chose anything."""
    try:
        on = _file.read().get("on")
    except (OSError, ValueError):
        return _FROM_ENV
    return on if isinstance(on, bool) else _FROM_ENV


def save(on: bool) -> None:
    _file.write({"on": bool(on)})


def apply() -> None:
    """At the start, before the addresses are chosen. Not on the phone, which
    has its own sharing."""
    if not settings.read_only_mode:
        settings.share_on_wifi = saved()


def wifi_address() -> Optional[str]:
    """This computer's address on the network, or None without one."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9))  # sends nothing: only picks the network
            return s.getsockname()[0]
        except OSError:
            return None


def who_can_log_in() -> list[dict]:
    """From another device, an account or a profile of its own needs a real
    password (one_login.fit_for_other_devices): without one it can't log in
    from there. admin isn't listed: it manages, and has no money of its own."""
    out = [{"name": a["username"], "kind": "account", "can": bool(a.get("password_hash"))}
           for a in registry.list_accounts()]
    out += [{"name": u["username"], "kind": "profile", "can": bool(u.get("password_hash"))}
            for u in registry.list_users() if not u.get("account") and u["username"] != ADMIN_USERNAME]
    return out


def status() -> dict:
    """on: how it runs now. saved: how it will after the next start."""
    running = settings.share_on_wifi
    address = wifi_address() if running else None
    return {"on": running, "saved": saved(),
            "address": f"http://{address}:{settings.app_port}" if address else None,
            "can_restart": INSTALLED, "who": who_can_log_in()}


def restart() -> None:
    """The launcher, on its own, closes this app the usual way and starts it
    again (app/core/launcher.py, restart). It outlives this process."""
    subprocess.Popen([keeper.console_python(), "-m", "app.core.launcher", "restart"], cwd=keeper.BACKEND,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=keeper.NO_WINDOW | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
