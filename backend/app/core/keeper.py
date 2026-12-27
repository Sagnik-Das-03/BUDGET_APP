"""Keeps the desktop app running in the background, started at login by
scripts/autostart.bat (tools.bat > Start with Windows). It runs `python -m app` and starts it again if it stops,
unless it was stopped on purpose. When a new version lands on master in this
folder (a release merged and pulled), it restarts the app on it by itself. Every start and stop is written to
data/logs/keeper-<day>.log, and what the app itself prints to
data/logs/app-<day>.log (one file per day, kept for 30 days), so a stop that
came from nowhere leaves a trace.

    python -m app.core.keeper           keep it running (what login starts)
    python -m app.core.keeper stop      stop both, until the next login or a plain start
    python -m app.core.keeper status
"""
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

from app.core import paths
from app.core.config import settings

BACKEND = Path(__file__).resolve().parents[2]
REPO = BACKEND.parent
LOGS = paths.LOGS
STOPS = paths.STOP      # "stop on purpose", in run/ and where an older keeper looks
PIDS = paths.KEEPER_PID
KEEP_DAYS = 30
CHECK_EVERY = 2
# Waits after a stop: longer while it keeps failing at once, so a broken
# start doesn't spin, back to short once it has run a while.
WAITS = (5, 15, 60, 300)
RAN_LONG_ENOUGH = 600
# A new version is taken once it has stayed the same this long: a pull, a
# tag and a build come one after another.
SETTLE = 30
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# The venv's pythonw.exe (Python 3.13.0) starts a console python.exe, and
# Windows 11 shows that console as a terminal window: closing it killed the
# keeper and the app with no trace. So everything here runs the console
# python.exe with no window at all.
def console_python() -> str:
    exe = Path(sys.executable)
    console = exe.with_name("python.exe")
    return str(console if exe.name.lower() == "pythonw.exe" and console.exists() else exe)


def hidden(command: list) -> list:
    """A console program with no window and no console anyone can close."""
    return [str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "conhost.exe"), "--headless", *command]


def log_file(name: str, day: Optional[date] = None) -> Path:
    """Today's file of one log: logs/<name>-2026-12-23.log."""
    return LOGS / f"{name}-{day or date.today():%Y-%m-%d}.log"


def write(name: str, text: str) -> None:
    """Appends to today's file, so a log that runs past midnight moves on to the
    next day's file by itself."""
    LOGS.mkdir(parents=True, exist_ok=True)
    with open(log_file(name), "a", encoding="utf-8") as f:
        f.write(text)


def prune(today: Optional[date] = None) -> None:
    """Deletes the day files older than KEEP_DAYS."""
    oldest = (today or date.today()) - timedelta(days=KEEP_DAYS)
    for f in LOGS.glob("*-????-??-??.log"):
        try:
            day = datetime.strptime(f.stem[-10:], "%Y-%m-%d").date()
        except ValueError:
            continue
        if day < oldest:
            f.unlink(missing_ok=True)


def note(text: str) -> None:
    write("keeper", f"{datetime.now():%Y-%m-%d %H:%M:%S} {text}\n")


def _copy(output) -> None:
    """What the app prints, line by line into today's app log."""
    for line in iter(output.readline, b""):
        write("app", line.decode("utf-8", "replace").replace("\r\n", "\n"))


def answering(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
                             capture_output=True, text=True, creationflags=NO_WINDOW).stdout
        return f'"{pid}"' in out
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def stopping() -> bool:
    return any(s.exists() for s in STOPS)


def running_keeper() -> Optional[int]:
    """Another keeper still running: this version's, or one started before an update."""
    return next((pid for pid in paths.read_pid(PIDS) if pid != os.getpid() and _alive(pid)), None)


def code_version(repo: Path = REPO) -> Optional[str]:
    """The commit master is at, while master is what's checked out here;
    None otherwise (another branch being worked on, or no git). Read from
    .git's own files: no git needed, and cheap enough to ask every few seconds."""
    git = repo / ".git"
    try:
        head = (git / "HEAD").read_text(encoding="utf-8").strip()
        if head != "ref: refs/heads/master":
            return None
        ref = git / "refs" / "heads" / "master"
        if ref.exists():
            return ref.read_text(encoding="utf-8").strip() or None
        for line in (git / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" refs/heads/master"):
                return line.split()[0]
    except OSError:
        pass
    return None


class Updates:
    """Whether the code changed since the app started, and has settled."""

    def __init__(self, version: Optional[str], clock=time.monotonic):
        self.running, self.clock = version, clock
        self.seen, self.since = version, clock()

    def due(self, version: Optional[str]) -> bool:
        if version != self.seen:
            self.seen, self.since = version, self.clock()
        return version is not None and version != self.running and self.clock() - self.since >= SETTLE


def _stop(child: subprocess.Popen) -> None:
    if os.name == "nt":
        # The venv's python.exe is a small launcher with the real Python under
        # it: end the whole tree, or the real one keeps the port.
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(child.pid)], capture_output=True, creationflags=NO_WINDOW)
    else:
        child.terminate()
    try:
        child.wait(15)
    except subprocess.TimeoutExpired:
        child.kill()
        child.wait()


def keep() -> int:
    if os.name == "nt" and Path(sys.executable).name.lower() == "pythonw.exe":
        # Started the old way (a Start with Windows shortcut made before this):
        # start again without a window, and let this one end.
        subprocess.Popen(hidden([console_python(), "-m", "app.core.keeper"]), cwd=BACKEND, creationflags=NO_WINDOW)
        return 0
    if running_keeper():
        return 0  # already kept by another one
    for s in STOPS:
        s.unlink(missing_ok=True)
    paths.write_here(PIDS, str(os.getpid()))
    note(f"keeper started (pid {os.getpid()})")
    prune()
    failures = 0
    try:
        while not stopping():
            if answering(settings.app_port):
                # Started some other way (run.bat): leave it, look again later.
                time.sleep(30)
                continue
            prune()
            write("app", f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} starting =====\n")
            started = time.monotonic()
            updates = Updates(code_version())
            child = subprocess.Popen([console_python(), "-m", "app"], cwd=BACKEND, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)
            copier = threading.Thread(target=_copy, args=(child.stdout,), daemon=True)
            copier.start()
            note(f"app started (pid {child.pid})")
            while child.poll() is None and not stopping() and not updates.due(code_version()):
                time.sleep(CHECK_EVERY)
            if child.poll() is None and not stopping():
                _stop(child)
                copier.join(5)
                note(f"new version {updates.seen[:7]} on master: app restarted on it")
                failures = 0
                continue
            if child.poll() is None:
                _stop(child)
                copier.join(5)
                note("app stopped on purpose")
                break
            copier.join(5)
            ran = time.monotonic() - started
            failures = 0 if ran > RAN_LONG_ENOUGH else failures + 1
            wait = WAITS[min(failures, len(WAITS)) - 1] if failures else WAITS[0]
            note(f"app stopped by itself after {ran:.0f} s, exit code {child.returncode}: "
                 f"see logs/{log_file('app').name}; starting again in {wait} s")
            end = time.monotonic() + wait
            while time.monotonic() < end and not stopping():
                time.sleep(1)
    finally:
        PIDS[0].unlink(missing_ok=True)
        note("keeper stopped")
    return 0


def stop() -> int:
    pid = running_keeper()
    if not pid:
        print("It isn't running in the background.")
        return 0
    for s in STOPS:  # an older keeper looks in the old place
        s.parent.mkdir(parents=True, exist_ok=True)
        s.write_text("stop")
    for _ in range(30):
        if not _alive(pid):
            print("Stopped.")
            return 0
        time.sleep(1)
    print(f"It didn't stop within 30 seconds: see data/logs/{log_file('keeper').name}.")
    return 1


def status() -> int:
    pid, port = running_keeper(), settings.app_port
    print(f"Background keeper: {'running (pid %d)' % pid if pid else 'not running'}")
    print(f"App on port {port}: {'answering' if answering(port) else 'not answering'}")
    days = sorted(LOGS.glob("keeper-????-??-??.log"))
    if days:
        log = days[-1]
        print(f"Last entries in data/logs/{log.name}:")
        for line in log.read_text(encoding="utf-8").splitlines()[-5:]:
            print("  " + line)
    return 0


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "keep"
    sys.exit({"keep": keep, "stop": stop, "status": status}.get(command, lambda: print(__doc__) or 2)())
