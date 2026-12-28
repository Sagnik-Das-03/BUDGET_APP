"""The development copy in Docker (docker-compose.dev.yml), in one command:

    py scripts/docker_dev.py up      build, start, wait until both answer
    py scripts/docker_dev.py check   prove a saved file reaches both containers
    py scripts/docker_dev.py logs    follow what they print
    py scripts/docker_dev.py down    stop it (its data stays)
    py scripts/docker_dev.py reset   stop it and throw its data away

The copy has only the demo account with made-up data, in a volume of its own
inside Docker. `up` makes a .env next to the compose file with new passwords
for demo and admin the first time (git ignores it), and prints them."""
import argparse
import secrets
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = ["docker", "compose", "-f", str(ROOT / "docker-compose.dev.yml")]
API, WEB = "http://127.0.0.1:8200", "http://127.0.0.1:8201"
ENV = ROOT / ".env"
KEYS = ("DEV_DEMO_PASSWORD", "DEV_ADMIN_PASSWORD")


def _answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=3) as r:
            return r.status == 200
    except OSError:
        return False


def _wait(url: str, seconds: int = 600) -> None:
    end = time.time() + seconds
    while time.time() < end:
        if _answers(url):
            return
        time.sleep(2)
    sys.exit(f"{url} didn't answer. See: py scripts/docker_dev.py logs")


def _compose(*args: str) -> None:
    subprocess.run([*COMPOSE, *args], cwd=ROOT, check=True)


def _passwords() -> dict[str, str]:
    """From .env, made there first if missing. Only DEV_ lines are added."""
    found = {}
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() in KEYS:
                found[key.strip()] = value.strip()
    missing = [k for k in KEYS if not found.get(k)]
    if missing:
        made = {k: secrets.token_urlsafe(12) for k in missing}
        with ENV.open("a", encoding="utf-8") as f:
            f.writelines(f"{k}={v}\n" for k, v in made.items())
        found |= made
    return found


def _remove_old_images() -> None:
    """Earlier builds of this copy, left nameless when a rebuild took the name."""
    old = subprocess.run(["docker", "images", "-q", "--filter", "dangling=true",
                          "--filter", "label=com.docker.compose.project=budget-tracker-dev"],
                         capture_output=True, text=True).stdout.split()
    old += [i for name in ("budget-tracker-dev-api", "budget-tracker-dev-web")  # the two-container layout before
            for i in subprocess.run(["docker", "images", "-q", name], capture_output=True, text=True).stdout.split()]
    if old:
        subprocess.run(["docker", "rmi", *sorted(set(old))], capture_output=True)
        print(f"Removed {len(set(old))} older image(s) of this copy.")


def up() -> None:
    if _answers(API + "/health") and not _answers(WEB):
        sys.exit("Something else answers on port 8200: not this copy, so not started.")
    passwords = _passwords()
    _compose("up", "--build", "-d", "--remove-orphans")  # orphans: containers of an older layout of this copy
    _remove_old_images()
    print("Waiting for the backend and the pages (the first build takes a few minutes)...")
    _wait(API + "/health")
    _wait(WEB)
    print(f"\nReady: {WEB.replace('127.0.0.1', 'localhost')}")
    print(f"  demo account password:  {passwords['DEV_DEMO_PASSWORD']}")
    print(f"  admin password:         {passwords['DEV_ADMIN_PASSWORD']}")
    print("  (in .env; `reset` then `up` makes the copy again with them)")


def check() -> None:
    """A new file in each code folder: both containers see it, the backend
    restarts and the page server serves it. The files are removed after."""
    _wait(API + "/health", 10)
    mark = secrets.token_hex(4)
    backend_file = ROOT / "backend/app/_live_check.py"
    page_file = ROOT / "frontend/public/_live_check.txt"
    try:
        backend_file.write_text(f'MARK = "{mark}"  # made by docker_dev.py check, removed again\n', encoding="utf-8")
        page_file.write_text(mark, encoding="utf-8")
        start, seen = time.time(), {"backend": False, "pages": False}
        while time.time() - start < 30 and not all(seen.values()):
            time.sleep(1)
            logs = subprocess.run([*COMPOSE, "logs", "--since", "60s", "dev"], cwd=ROOT, capture_output=True, text=True).stdout
            seen["backend"] = seen["backend"] or "_live_check.py" in logs
            try:
                with urllib.request.urlopen(WEB + "/_live_check.txt", timeout=3) as r:
                    seen["pages"] = r.read().decode() == mark
            except OSError:
                pass
        for side, ok in seen.items():
            print(f"{side}: {'picked up the change' if ok else 'did NOT pick up the change'}")
        if not all(seen.values()):
            sys.exit(1)
        print(f"Both in {time.time() - start:.0f} s.")
    finally:
        backend_file.unlink(missing_ok=True)
        page_file.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=["up", "check", "logs", "down", "reset"])
    command = parser.parse_args().command
    if command == "up":
        up()
    elif command == "check":
        check()
    elif command == "logs":
        _compose("logs", "-f")
    elif command == "down":
        _compose("down")
    else:
        _compose("down", "-v")


if __name__ == "__main__":
    main()
