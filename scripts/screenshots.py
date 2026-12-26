"""Screenshots of the app for the README and pull requests, taken from a
throwaway copy with made-up data, never from the app you use.

    python scripts/screenshots.py <out folder> [page ...]

Needs Playwright (pip install playwright) and Chrome. Pages: dashboard,
transactions, recurring, import, settings, account (all of them if none are named).

The guards are code, not good intentions (tests/test_screenshots_guard.py):
- the data folder is a NEW empty folder this script makes in the system's
  temp folder: never backend/data, never a folder that already has anything;
- its own copy of the app on its own port, never 8000 (the app you use);
- no Google settings reach it: no .env, and every GOOGLE_*/SHEET variable
  is left out of its environment;
- the only account is `demo`, made here with a random one-time password,
  with one profile of made-up data; before every screenshot the app is asked
  again, and anything else (another account, a logged-in user other than
  demo) stops the run;
- a fresh browser with no cookies or sign-ins of yours.
"""
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
REAL_HOME = BACKEND  # where the app you use keeps data/ and .env
REAL_PORT = 8000
PORT = 8765
ACCOUNT = "demo"
PROFILE = "Household"
PAGES = {"dashboard": "/", "transactions": "/transactions", "recurring": "/recurring",
         "import": "/import", "settings": "/settings", "account": "/account"}
LEFT_OUT = ("GOOGLE", "SHEET", "SPREADSHEET", "BUDGET_TRACKER_HOME", "APP_PORT", "AUTH_")


class Refused(RuntimeError):
    """A guard said no: nothing was started or nothing more is shown."""


def check_home(home: Path) -> None:
    home = home.resolve()
    temp = Path(tempfile.gettempdir()).resolve()
    if home == REAL_HOME.resolve() or REAL_HOME.resolve() in home.parents or home in REAL_HOME.resolve().parents:
        raise Refused(f"{home} is the real app's folder.")
    if temp not in home.parents:
        raise Refused(f"{home} isn't inside the temp folder {temp}.")
    if home.exists() and any(home.iterdir()):
        raise Refused(f"{home} already holds files: only a new, empty folder is used.")


def check_port(port: int) -> None:
    if port == REAL_PORT:
        raise Refused(f"Port {REAL_PORT} is the app you use.")
    with socket.socket() as s:
        if s.connect_ex(("127.0.0.1", port)) == 0:
            raise Refused(f"Something already answers on port {port}: not ours, so not used.")


def clean_env(home: Path, port: int) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(LEFT_OUT)}
    env.update(BUDGET_TRACKER_HOME=str(home), APP_PORT=str(port), PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    return env


def check_only_demo(accounts: list[str], logged_in: str | None) -> None:
    if set(accounts) != {ACCOUNT}:
        raise Refused(f"Accounts other than {ACCOUNT} are here: {sorted(set(accounts) - {ACCOUNT})}.")
    if logged_in != ACCOUNT:
        raise Refused(f"Logged in as {logged_in!r}, not {ACCOUNT}.")


class Api:
    """Talks to the throwaway copy only: the port is fixed at the start."""

    def __init__(self, port: int):
        self.base = f"http://127.0.0.1:{port}"
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def call(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=30) as r:
                return json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"{method} {path}: {e.code} {e.read().decode(errors='replace')[:300]}") from None

    def wait(self, seconds: int = 60) -> None:
        end = time.time() + seconds
        while time.time() < end:
            try:
                self.call("GET", "/api/account")
                return
            except OSError:
                time.sleep(0.5)
        raise RuntimeError("The throwaway copy didn't start.")

    def check(self) -> None:
        accounts = [a["username"] for a in self.call("GET", "/api/account")]
        try:
            me = self.call("GET", "/api/account/me")["username"]
        except OSError:
            me = None
        check_only_demo(accounts, me)


def run(out: Path, pages: list[str], server_python: Path) -> list[Path]:
    from playwright.sync_api import sync_playwright  # only needed here

    home = Path(tempfile.mkdtemp(prefix="budget-screenshots-"))
    check_home(home)
    check_port(PORT)
    server = subprocess.Popen([str(server_python), "-m", "app"], cwd=BACKEND, env=clean_env(home, PORT),
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    saved = []
    try:
        api = Api(PORT)
        api.wait()
        password = secrets.token_urlsafe(16)  # made now, used once, never stored
        api.call("POST", "/api/account", {"username": ACCOUNT})
        api.call("POST", f"/api/account/{ACCOUNT}/set_password", {"new_password": password})
        api.call("POST", "/api/account/login", {"username": ACCOUNT, "password": password})
        api.call("POST", f"/api/account/{ACCOUNT}/tenants", {"username": PROFILE, "seed_demo_data": True})
        api.check()

        out.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport={"width": 1400, "height": 900}, device_scale_factor=1, color_scheme="light")
            page = context.new_page()
            # Errors in the page (a script or style the browser refused, say) are printed.
            page.on("console", lambda m: m.type == "error" and print(f"page error: {m.text}", file=sys.stderr))
            page.on("pageerror", lambda e: print(f"page error: {e}", file=sys.stderr))
            # The browser's own login cookie and profile, in this fresh browser only.
            context.request.post(f"{api.base}/api/account/login", data={"username": ACCOUNT, "password": password})
            context.request.post(f"{api.base}/api/users/{PROFILE}/activate", data={})
            page.add_init_script("sessionStorage.setItem('budget_tracker.loginGatePassed', '1');"
                                 # Amounts shown: they're all made up (frontend/src/lib/numbers.ts).
                                 "localStorage.setItem('shared:numbers.shown', 'true')")
            for name in pages:
                api.check()  # before every picture
                page.goto(api.base + PAGES[name], wait_until="networkidle")
                page.wait_for_timeout(1500)  # charts animate in
                path = out / f"{name}.png"
                page.screenshot(path=str(path), full_page=name == "account")  # its Sync card is lower down
                saved.append(path)
            browser.close()
    finally:
        server.terminate()
        try:
            server.wait(timeout=15)
        except subprocess.TimeoutExpired:
            server.kill()
        shutil.rmtree(home, ignore_errors=True)
    return saved


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    pages = sys.argv[2:] or list(PAGES)
    unknown = [p for p in pages if p not in PAGES]
    if unknown:
        print(f"Unknown page(s): {', '.join(unknown)}. Known: {', '.join(PAGES)}")
        return 2
    venv = BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        for path in run(Path(sys.argv[1]), pages, venv):
            print(path)
    except Refused as e:
        print(f"Refused: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
