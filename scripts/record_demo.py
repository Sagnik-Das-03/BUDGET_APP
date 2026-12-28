"""Records the website's demo: the app's answers for each page, from a throwaway
copy with made-up data (the same guarded setup as scripts/screenshots.py:
its own home folder, no Google settings, only the demo account).

    py -3.13 scripts/record_demo.py site-out/demo/demo-api.json

A browser opens each page and clicks through the periods; every /api/ answer
it gets is saved under the key frontend/src/demo/install.ts looks up. Nothing
is written if the answers hold this computer's user name or folders.
"""
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import screenshots as s  # noqa: E402  the guarded throwaway copy

# Each page, and the periods picked on it to record their answers too.
PAGES = {
    "/": ["This Week", "This Year", "FY", "All Time", "This Month"],
    "/transactions": [],
    "/recurring": [],
    "/account": ["This Year", "All Time", "This Month"],
    "/compare": [],
    "/import": [],
    "/trash": [],
    "/conflicts": [],
    "/account-settings": [],
    **{f"/settings?tab={tab}": [] for tab in ("sync", "budgets", "categories", "appearance", "accounts", "data", "device")},
}


def key_of(method: str, url: str) -> str:
    """The same key as keyOf() in frontend/src/demo/install.ts: parameters
    decoded, sorted by name and then value."""
    parts = urlsplit(url)
    query = "&".join(f"{k}={v}" for k, v in sorted(parse_qsl(parts.query, keep_blank_values=True)))
    return f"{method.upper()} {parts.path}{'?' + query if query else ''}"


def private_words() -> list[str]:
    """What must never be published: this computer's user name and home folder."""
    home = Path.home()
    temp = tempfile.gettempdir()
    words = {home.name, str(home), str(home).replace("\\", "/"), temp, temp.replace("\\", "/"),
             os.environ.get("USERNAME", ""), os.environ.get("USER", "")}
    words |= {json.dumps(w)[1:-1] for w in words}  # as it reads inside JSON, backslashes doubled
    return sorted(w for w in words if len(w) >= 3)


def check_private(text: str, words: list[str]) -> None:
    """Refuses a recording that mentions a private word or folder."""
    found = [w for w in words if re.search(re.escape(w), text, re.IGNORECASE)]
    if found:
        raise s.Refused(f"The recording mentions {len(found)} private name(s) or folder(s); nothing was written.")


def set_the_scene(api: "s.Api") -> None:
    """A bank balance and a card, so net worth shows on All profiles, and two
    yearly costs, so Recurring shows Yearly costs."""
    accounts = api.call("GET", "/api/accounts")
    primary = next((a["name"] for a in accounts if a.get("is_default")), accounts[0]["name"])
    today = datetime.now().date().isoformat()
    api.call("POST", "/api/balances", {"account": primary, "date": today, "balance": 48250})
    api.call("POST", "/api/debts", {"name": "Credit card", "date": today, "owed": 12400})
    month = datetime.now().month
    api.call("POST", "/api/yearly", {"name": "Car insurance", "amount": 24000, "month": (month + 2) % 12 + 1, "day": 10})
    api.call("POST", "/api/yearly", {"name": "Health insurance", "amount": 18000, "month": (month + 6) % 12 + 1, "day": 1})


def record(out: Path, server_python: Path) -> int:
    from playwright.sync_api import sync_playwright  # only needed here

    answers: dict[str, dict] = {}

    def keep(response):
        if "/api/" not in response.url or response.request.method != "GET":
            return
        try:
            body = response.json()
        except Exception:
            return  # a file or an empty answer: the pages don't read it
        answers[key_of("GET", response.url)] = {"status": response.status, "body": body}

    # The demo's column of backend/app/core/features.yaml: what it shows and what it can change.
    with s.throwaway(server_python, platform="demo") as (api, password, _):
        set_the_scene(api)
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport=s.DESKTOP)
            context.request.post(f"{api.base}/api/account/login", data={"username": s.ACCOUNT, "password": password})
            page = context.new_page()
            page.add_init_script("sessionStorage.setItem('budget_tracker.loginGatePassed', '1');"
                                 "localStorage.setItem('shared:numbers.shown', 'true')")
            page.on("response", keep)
            for address, periods in PAGES.items():
                api.check()  # still only the demo account, before every page
                page.goto(api.base + address, wait_until="networkidle")
                page.wait_for_timeout(1200)
                for name in periods:
                    # The period choices are radio items (components/RangeToggle.tsx).
                    page.get_by_role("radio", name=name, exact=True).first.click()
                    page.wait_for_load_state("networkidle")
                    page.wait_for_timeout(800)
            # Every transaction once: the demo filters them itself, so any search or month works.
            page.evaluate("fetch('/api/transactions').then((r) => r.json())")
            page.wait_for_load_state("networkidle")
            browser.close()

    text = json.dumps({"recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "answers": answers},
                      ensure_ascii=False, separators=(",", ":"))
    check_private(text, private_words())
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(f"Recorded {len(answers)} answers ({len(text) / 1e6:.1f} MB) into {out}")
    return len(answers)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    venv = s.BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    try:
        record(Path(sys.argv[1]), venv if venv.exists() else Path(sys.executable))
    except s.Refused as e:
        print(f"Refused: {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
