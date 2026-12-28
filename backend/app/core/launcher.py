"""Opens the installed app: what its Start menu shortcut runs (installer/).

    pythonw -m app.core.launcher          start it if needed, open the browser
    pythonw -m app.core.launcher start    start it without the browser (with Windows)
    pythonw -m app.core.launcher stop     sync and close (before an update or removal)
    pythonw -m app.core.launcher restart  sync and close, then start it again (Admin > Wi-Fi sharing)

Not the keeper (keeper.py): that one starts the app again whenever it stops, so
"Sync and close" would only restart it. No console here, so messages are boxes."""
import ctypes
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Optional

from app.core import keeper
from app.core import paths
from app.core.config import BASE_DIR, HOME_ID, INSTALLED_PORT, settings

BACKEND = Path(__file__).resolve().parents[2]
URL = f"http://127.0.0.1:{settings.app_port}"
START_WITHIN = 90  # seconds: the first start on a slow disk takes a while
ANSWER_WITHIN = 20
CLOSE_WITHIN = 150
PIDS = paths.APP_PID


def who() -> str:
    """Who answers on the port: "ours" (this installed copy), "other" (another
    Budget Tracker, one run from the code say, with data of its own), or "".
    The other copy is never opened, closed or updated from here."""
    try:
        with urllib.request.urlopen(f"{URL}/health", timeout=2) as answer:
            said = json.load(answer)
    except (OSError, ValueError):
        return ""
    if not isinstance(said, dict) or said.get("status") != "ok":
        return ""
    return "ours" if said.get("home") == HOME_ID else "other"


def healthy() -> bool:
    """Is it this copy of Budget Tracker that answers there?"""
    return who() == "ours"


def tell(text: str) -> None:
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, text, "Budget Tracker", 0x40)
    else:
        print(text)


def prepare() -> None:
    """The first start: the data folder, and a settings file to edit."""
    paths.DATA.mkdir(parents=True, exist_ok=True)
    example = BACKEND / ".env.example"
    if example.exists() and not (BASE_DIR / ".env").exists():
        # With this copy's own port, not the 8000 of a copy run from the code.
        text = re.sub(r"(?m)^APP_PORT=.*$", f"APP_PORT={INSTALLED_PORT}", example.read_text(encoding="utf-8"))
        (BASE_DIR / ".env").write_text(text, encoding="utf-8")


def launch() -> subprocess.Popen:
    keeper.prune()
    log = keeper.log_file("app")
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        child = subprocess.Popen([keeper.console_python(), "-m", "app"], cwd=BACKEND, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, creationflags=keeper.NO_WINDOW)
    paths.write_here(PIDS, str(child.pid))
    return child


def start() -> str:
    """Empty once it runs, else what to tell the person."""
    if healthy():
        return ""
    if who() == "other":
        return (f"Another copy of Budget Tracker is already running on port {settings.app_port}, "
                f"with data of its own (one started from the code, say). Close that one first, "
                f"or change APP_PORT in\n{BASE_DIR / '.env'}")
    if keeper.answering(settings.app_port):
        return (f"Another program already uses port {settings.app_port}, so Budget Tracker can't start.\n\n"
                f"Close that program, or change APP_PORT in\n{BASE_DIR / '.env'}")
    prepare()
    child = launch()
    end = time.monotonic() + START_WITHIN
    while time.monotonic() < end:
        if healthy():
            return ""
        if child.poll() is not None:
            break
        time.sleep(0.3)
    return f"Budget Tracker didn't start. What went wrong is at the end of\n{keeper.log_file('app')}"


def _process(pid: int, end: bool = False) -> bool:
    """Is this process still our app (and not another one that got its number
    later)? `end` ends it."""
    if os.name != "nt":
        return keeper._alive(pid)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.restype = ctypes.c_void_p
    handle = kernel.OpenProcess(0x1000 | 0x100000 | (1 if end else 0), False, pid)  # query, wait, terminate
    if not handle:
        return False
    handle = ctypes.c_void_p(handle)
    try:
        name, size = ctypes.create_unicode_buffer(1024), ctypes.c_ulong(1024)
        if not kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)) \
                or os.path.normcase(name.value) != os.path.normcase(keeper.console_python()):
            return False
        if end:
            kernel.TerminateProcess(handle, 1)
        return kernel.WaitForSingleObject(handle, 0) != 0  # 0: it has ended
    finally:
        kernel.CloseHandle(handle)


def running() -> Optional[int]:
    return next((pid for pid in paths.read_pid(PIDS) if _process(pid)), None)


def _wait(until, seconds: float) -> bool:
    end = time.monotonic() + seconds
    while not until():
        if time.monotonic() > end:
            return False
        time.sleep(0.3)
    return True


def stop() -> int:
    """As "Sync and close" does, so unsent changes go out first. 0 only once the
    program itself has ended: until then the setup can't replace its files, and
    a busy computer may take a while to answer, so one silence means nothing."""
    pid = running()
    if not pid and not keeper.answering(settings.app_port):
        return 0
    if not pid and who() == "other":
        return 0  # another copy's: its files aren't the ones being replaced
    if not _wait(healthy, ANSWER_WITHIN):
        if not pid:
            return 0  # another program's port, nothing of ours
        keeper.note("asked to close, but the app doesn't answer")
    else:
        keeper.note("asked to close")
        try:
            # force: an update or removal closes it even if a Sheet didn't take the changes;
            # they stay waiting for the next start. It answers once they're sent.
            close = urllib.request.Request(f"{URL}/api/sync/close", data=b'{"force": true}', method="POST",
                                           headers={"Content-Type": "application/json"})
            urllib.request.urlopen(close, timeout=CLOSE_WITHIN).close()
        except OSError as e:
            keeper.note(f"it didn't take the request to close: {e}")
            if not pid:
                return 1
        # A sync already running gets up to two minutes (sync/profiles.py).
        if _wait(lambda: not (running() if pid else keeper.answering(settings.app_port)), CLOSE_WITHIN):
            keeper.note("closed")
            return 0
        if not pid:
            return 1
    # Stuck. What it saved is safe, and what it hadn't sent goes out next time.
    _process(pid, end=True)
    keeper.note("it didn't close by itself: ended")
    return 0 if _wait(lambda: not running(), 10) else 1


def restart() -> int:
    """For a setting read only at the start: what the app asks for itself
    (app/core/wifi_sharing.py), so it runs apart from it."""
    if stop():
        tell("Budget Tracker didn't close, so it wasn't restarted.")
        return 1
    problem = start()
    if problem:
        tell(problem)
        return 1
    return 0


def main(command: str = "open") -> int:
    if command == "stop":
        return stop()
    if command == "restart":
        return restart()
    problem = start()
    if problem:
        if command == "open":  # with Windows, nobody asked for it just now
            tell(problem)
        return 1
    if command == "open":
        webbrowser.open(URL)
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
