"""The one process of docker-compose.dev.yml's container: the backend, which
restarts when a saved file arrives, and the Vite page server, which shows page
changes at once; and the demo account in a new data folder, once.

Only inside that container: it refuses to run without DEV_CONTAINER=1, with
the real app's folder, or with any Google setting, so it can't fill or serve a
real copy."""
import http.cookiejar
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

ACCOUNT, PROFILE = "demo", "Household"
URL = "http://127.0.0.1:8000"
LEFT_OUT = ("GOOGLE", "SHEET", "SPREADSHEET")
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))  # keeps the login


def refuse_unless_dev_container(env=os.environ) -> None:
    if env.get("DEV_CONTAINER") != "1":
        sys.exit("Only for docker-compose.dev.yml (DEV_CONTAINER=1).")
    if not env.get("BUDGET_TRACKER_HOME", "").startswith("/dev-home"):
        sys.exit("Its data has to be the dev-home volume, never a real folder.")
    if any(k.upper().startswith(LEFT_OUT) for k in env):
        sys.exit("No Google settings in the dev container.")


def _call(method: str, path: str, body: dict | None = None) -> int:
    request = urllib.request.Request(URL + path, method=method, data=json.dumps(body or {}).encode(),
                                     headers={"Content-Type": "application/json"})
    try:
        with _opener.open(request, timeout=30) as answer:
            return answer.status
    except urllib.error.HTTPError as e:
        return e.code


def _wait() -> None:
    for _ in range(120):
        try:
            urllib.request.urlopen(URL + "/health", timeout=2)
            return
        except OSError:
            time.sleep(1)
    sys.exit("The backend didn't start.")


def seed(env=os.environ) -> None:
    """The demo account and its profile with made-up data; nothing if it's there already.
    DEV_DEMO_PASSWORD / DEV_ADMIN_PASSWORD, from the shell or an ignored .env
    next to docker-compose.dev.yml, give them passwords; without, there are none."""
    made = _call("POST", "/api/account", {"username": ACCOUNT}) < 400  # or there from an earlier start
    demo, admin = env.get("DEV_DEMO_PASSWORD", ""), env.get("DEV_ADMIN_PASSWORD", "")
    if made and demo:
        _call("POST", f"/api/account/{ACCOUNT}/set_password", {"new_password": demo})
    _call("POST", "/api/account/login", {"username": ACCOUNT, "password": demo})
    if made and admin:
        _call("POST", "/api/users/admin/set_password", {"new_password": admin})
    if _call("POST", f"/api/account/{ACCOUNT}/tenants", {"username": PROFILE, "seed_demo_data": True}) >= 400:
        if made:
            sys.exit("Couldn't make the demo profile.")
        return  # there already
    print(f"Made the {ACCOUNT} account with made-up data: http://localhost:8201", flush=True)


def main() -> None:
    refuse_unless_dev_container()
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000",
                               "--reload", "--reload-dir", "app"])
    pages = subprocess.Popen(["npx", "vite", "--host", "0.0.0.0", "--port", "5173", "--strictPort"], cwd="/app/frontend")
    try:
        _wait()
        seed()
        while server.poll() is None and pages.poll() is None:  # one stopping ends the container
            time.sleep(1)
        sys.exit(server.returncode or pages.returncode or 0)
    finally:
        for process in (server, pages):
            process.terminate()


if __name__ == "__main__":
    main()
