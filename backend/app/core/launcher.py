"""Opens the installed app: what its Start menu shortcut runs (installer/).

    pythonw -m app.core.launcher          start it if needed, open the browser
    pythonw -m app.core.launcher start    start it without the browser (with Windows)
    pythonw -m app.core.launcher stop     sync and close (before an update or removal)

Not the keeper (keeper.py): that one starts the app again whenever it stops, so
"Sync and close" would only restart it. No console here, so messages are boxes."""
import ctypes
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from app.core import keeper
from app.core.config import BASE_DIR, settings

BACKEND = Path(__file__).resolve().parents[2]
URL = f"http://127.0.0.1:{settings.app_port}"
START_WITHIN = 90  # seconds: the first start on a slow disk takes a while


def healthy() -> bool:
    """Is it Budget Tracker that answers there, not some other program?"""
    try:
        with urllib.request.urlopen(f"{URL}/health", timeout=2) as answer:
            return json.load(answer) == {"status": "ok"}
    except (OSError, ValueError):
        return False


def tell(text: str) -> None:
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, text, "Budget Tracker", 0x40)
    else:
        print(text)


def prepare() -> None:
    """The first start: the data folder, and a settings file to edit."""
    (BASE_DIR / "data").mkdir(parents=True, exist_ok=True)
    example = BACKEND / ".env.example"
    if example.exists() and not (BASE_DIR / ".env").exists():
        shutil.copyfile(example, BASE_DIR / ".env")


def launch() -> subprocess.Popen:
    keeper.prune()
    log = keeper.log_file("app")
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "ab") as out:
        return subprocess.Popen([keeper.console_python(), "-m", "app"], cwd=BACKEND, stdin=subprocess.DEVNULL,
                                stdout=out, stderr=subprocess.STDOUT, creationflags=keeper.NO_WINDOW)


def start() -> str:
    """Empty once it runs, else what to tell the person."""
    if healthy():
        return ""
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


def stop() -> int:
    """As "Sync and close" does, so unsent changes go out first."""
    if not healthy():
        return 0
    try:
        urllib.request.urlopen(urllib.request.Request(f"{URL}/api/sync/close", method="POST"), timeout=10).close()
    except (OSError, urllib.error.URLError):
        return 1
    end = time.monotonic() + 60
    while time.monotonic() < end:
        if not keeper.answering(settings.app_port):
            time.sleep(1)  # the port closes a moment before the program ends
            return 0
        time.sleep(0.3)
    return 1


def main(command: str = "open") -> int:
    if command == "stop":
        return stop()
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
