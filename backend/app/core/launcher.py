"""Opens the installed app: what its Start menu shortcut runs (installer/).

    pythonw -m app.core.launcher          start it if needed, open the browser
    pythonw -m app.core.launcher start    start it without the browser (with Windows)
    pythonw -m app.core.launcher stop     sync and close (before an update or removal)
    pythonw -m app.core.launcher restart  sync and close, then start it again (Admin > Wi-Fi sharing)

Not the keeper (keeper.py): that one starts the app again whenever it stops, so
"Sync and close" would only restart it. No console here, so messages are boxes."""
import ctypes
import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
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


def same_file(a: str, b: str) -> bool:
    """Windows names a process by its real path, with links (a junction to a
    shared .venv, say) already followed: so are both here."""
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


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
                or not same_file(name.value, keeper.console_python()):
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
    """As "Sync and close" does, so the open profile's unsent changes go out
    first (the other profiles' after the next start). 0 only once the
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
            # others: false: only the open profile now. All of them took up to
            # five minutes, longer than this waits, and the update failed.
            close = urllib.request.Request(f"{URL}/api/sync/close", data=b'{"force": true, "others": false}', method="POST",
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


# The app's logo (frontend/public/favicon.svg, kept the same by a test): the
# page shows before the app answers, so nothing can be fetched from it.
LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><clipPath id="k"><path d="M-60,-60h220v220h-220zM58.5,53a16.5,16.5 0,0 0,-16.5 16.5v7.0a16.5,16.5 0,0 0,16.5 16.5h21.0a16.5,16.5 0,0 0,16.5 -16.5v-7.0a16.5,16.5 0,0 0,-16.5 -16.5z"/></clipPath><rect width="100" height="100" rx="25" fill="#064E3B"/><g clip-path="url(#k)"><g transform="translate(9 7) scale(2.9)" fill="none" stroke="#fff" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M19,7V4a1,1 0,0 0,-1 -1H5a2,2 0,0 0,0 4h15a1,1 0,0 1,1 1v4h-3a2,2 0,0 0,0 4h3a1,1 0,0 0,1 -1v-2a1,1 0,0 0,-1 -1"/><path d="M3,5v14a2,2 0,0 0,2 2h15a1,1 0,0 0,1 -1v-4"/></g></g><path d="M58.5,58h21.0a11.5,11.5 0,0 1,11.5 11.5v7.0a11.5,11.5 0,0 1,-11.5 11.5h-21.0a11.5,11.5 0,0 1,-11.5 -11.5v-7.0a11.5,11.5 0,0 1,11.5 -11.5z" fill="#6EE7B7"/><g transform="translate(54.5 64.5) scale(1.25)" fill="none" stroke="#064E3B" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M9,3.2C8.3,1.7 6.9,1 5.1,1C2.8,1 1.2,2.2 1.2,4C1.2,8 9.2,6 9.2,10C9.2,11.9 7.4,13 5.1,13C3,13 1.5,12.2 1,10.6"/><path d="M14,1h2.6a6,6 0,0 1,0 12H14z"/></g></svg>"""

STARTING_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Starting Budget Tracker</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:image/svg+xml,__LOGO_URL__">
<style>
  :root { --bg: #f6f7f5; --card: #fff; --line: #e3e6e1; --text: #1b1d1a; --soft: #5d635b; --green: #10b981; }
  @media (prefers-color-scheme: dark) { :root { --bg: #121413; --card: #1c1f1d; --line: #2c312d; --text: #eceee9; --soft: #a3aaa1; } }
  * { box-sizing: border-box; }
  body { font: 15px system-ui, sans-serif; margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: radial-gradient(60rem 40rem at 50% 30%, color-mix(in srgb, var(--green) 10%, transparent), transparent), var(--bg);
         color: var(--text); }
  .card { background: var(--card); border: 1px solid var(--line); border-radius: 18px; padding: 36px 40px 30px;
          width: min(26rem, 92vw); text-align: center; box-shadow: 0 10px 40px -18px rgb(0 0 0 / 0.25);
          animation: rise 0.6s cubic-bezier(.2,.8,.2,1) both; }
  .logo { position: relative; width: 76px; height: 76px; margin: 0 auto 20px; }
  .logo > svg { width: 76px; height: 76px; display: block; position: relative; animation: breathe 2.4s ease-in-out infinite;
              filter: drop-shadow(0 6px 14px rgb(6 78 59 / 0.35)); }
  .ring { position: absolute; inset: 0; border-radius: 22px; border: 2px solid var(--green); opacity: 0;
          animation: ring 2.4s ease-out infinite; }
  .ring.two { animation-delay: 1.2s; }
  .check { position: absolute; right: -6px; bottom: -6px; width: 28px; height: 28px; border-radius: 50%;
           background: var(--green); color: #fff; display: grid; place-items: center; transform: scale(0);
           box-shadow: 0 0 0 3px var(--card); }
  .ready .check { animation: pop 0.45s cubic-bezier(.3,1.6,.5,1) forwards; }
  .ready .ring, .ready .logo > svg { animation: none; }
  h1 { font-size: 19px; margin: 0 0 6px; letter-spacing: -0.01em; }
  p { margin: 0; color: var(--soft); line-height: 1.45; } code { word-break: break-all; font-size: 12px; }
  .bar { height: 4px; border-radius: 99px; background: color-mix(in srgb, var(--green) 15%, transparent);
         overflow: hidden; margin: 22px auto 0; width: 70%; }
  .bar i { display: block; height: 100%; width: 40%; border-radius: inherit;
           background: linear-gradient(90deg, transparent, var(--green), transparent); animation: slide 1.3s ease-in-out infinite; }
  .ready .bar i { width: 100%; animation: none; background: var(--green); transition: width .3s; }
  @keyframes rise { from { opacity: 0; transform: translateY(14px) scale(.98); } }
  @keyframes breathe { 50% { transform: scale(1.06); } }
  @keyframes ring { 0% { opacity: .55; transform: scale(1); } 100% { opacity: 0; transform: scale(1.7); } }
  @keyframes slide { from { transform: translateX(-110%); } to { transform: translateX(260%); } }
  @keyframes pop { to { transform: scale(1); } }
  @media (prefers-reduced-motion: reduce) { *, *::before, *::after { animation: none !important; } .ready .check { transform: scale(1); } }
</style></head>
<body><main class="card" id="card" role="status" aria-live="polite">
  <div class="logo" aria-hidden="true"><span class="ring"></span><span class="ring two"></span>__LOGO__
    <span class="check"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3"
      stroke-linecap="round" stroke-linejoin="round"><path d="M5 12l5 5L20 7"/></svg></span></div>
  <h1 id="title">Starting Budget Tracker</h1>
  <p id="text">Getting your profiles ready. It opens here by itself.</p>
  <div class="bar" aria-hidden="true"><i></i></div>
</main>
<script>
  const app = "__URL__/", started = Date.now();
  async function look() {
    try {
      await fetch("__URL__/health", { mode: "no-cors", cache: "no-store" });  // answers once it's up
      document.getElementById("card").classList.add("ready");
      document.getElementById("title").textContent = "Ready";
      document.getElementById("text").textContent = "Opening the app…";
      setTimeout(() => location.replace(app), 650);
      return;
    } catch (e) {}
    if (Date.now() - started > __SLOW_MS__) {
      document.getElementById("title").textContent = "Still starting";
      document.getElementById("text").innerHTML = "It's taking longer than usual. If it doesn't open, what went wrong is at the end of <code>__LOG__</code>";
    }
    setTimeout(look, 1000);
  }
  look();
</script></body></html>
"""


def starting_page() -> Path:
    """Shown at once while the app starts, so a click on the shortcut never
    seems to do nothing: it opens the app by itself once that answers."""
    page = paths.RUN / "starting.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    text = (STARTING_PAGE.replace("__LOGO_URL__", urllib.parse.quote(LOGO)).replace("__LOGO__", LOGO)
            .replace("__URL__", URL).replace("__SLOW_MS__", str(START_WITHIN * 1000))
            .replace("__LOG__", html.escape(str(keeper.log_file("app")))))
    page.write_text(text, encoding="utf-8")
    return page


def main(command: str = "open") -> int:
    if command == "stop":
        return stop()
    if command == "restart":
        return restart()
    if command == "open" and not keeper.answering(settings.app_port):
        # Nothing on the port: it will start. The page at once; it opens the app when that answers.
        webbrowser.open(starting_page().as_uri())
        problem = start()
        if problem:
            tell(problem)
            return 1
        return 0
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
