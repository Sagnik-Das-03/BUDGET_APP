"""Report a problem (Admin → Speed and errors): the text of a GitHub issue,
for the person to read, change and send themselves. The app sends nothing.

It holds the version, what this is running on, the recent failures from
Speed and errors (app/core/timings.py, and a linked phone's) and the end of
the last error in today's or yesterday's app log. A GitHub issue is public,
so names are taken out before anyone sees it: every profile, account and
phone name, this computer's user name, email addresses, long numbers and
long ids (a Sheet's, a key's) become [hidden]."""
import platform
import re
import sys
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import quote

from app.core import keeper, timings, updater
from app.core.config import settings

HIDDEN = "[hidden]"
HIDDEN_VERSION = "@@VERSION@@"  # put back after hiding: "v1.71+3-gabc123…" isn't a name
MAX_URL = 7500  # GitHub turns away a longer address; past it, the text is copied instead
LOG_LINES = 30
ERRORS = 10


def repo() -> str:
    """The project's page on GitHub, from the address updates are read from."""
    found = re.match(r"https://api\.github\.com/repos/([^/]+/[^/]+)/", settings.update_url)
    return f"https://github.com/{found.group(1)}" if found else ""


def _names() -> list[str]:
    from app.phone_link import desktop
    from app.security.user_registry import registry
    names = [u["username"] for u in registry.list_users(include_trashed=True)]
    names += [a["username"] for a in registry.list_accounts(include_deleted=True)]
    try:
        names += [link["name"] for link in desktop._read_links()]
    except Exception:  # quiet: an unreadable link file mustn't stop a report about it
        pass
    names += [Path.home().name, str(Path.home())]
    # Longest first, so "Asha-HDFC" goes whole before "Asha".
    return sorted({n for n in names if n and len(n) >= 2}, key=len, reverse=True)


def hide(text: str, names: list[str]) -> str:
    text = re.sub(r"[\w.+-]+@[\w-]+(\.[\w-]+)+", HIDDEN, text)  # emails, before a name inside one
    for name in names:
        text = re.sub(re.escape(name), HIDDEN, text, flags=re.IGNORECASE)
    text = re.sub(r"\b[A-Za-z0-9_-]*\d[A-Za-z0-9_-]*\b", lambda m: HIDDEN if len(m.group()) >= 20 else m.group(), text)  # ids
    return re.sub(r"\d{6,}", HIDDEN, text)  # account and card numbers, phone numbers


def _failures(days: int = timings.DAYS) -> list[str]:
    from app.phone_link import errors
    summary = timings.summary(days)
    rows = [{**r, "key": f"{kind} · {r['key']}"} for kind in timings.KINDS for r in summary.get(kind, []) if r["errors"]]
    rows += errors.shown(days)
    rows.sort(key=lambda r: -(r["last_error"] or {}).get("at", 0))
    return [f"- {r['key']}: {r['errors']} of {r['count']} failed"
            + (f"; last: {r['last_error']['what']}" if r["last_error"] else "") for r in rows[:ERRORS]]


def _last_error_in_log(today: date) -> list[str]:
    for day in (today, today - timedelta(days=1)):
        try:
            lines = keeper.log_file("app", day).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        starts = [i for i, line in enumerate(lines) if line.startswith("Traceback") or " ERROR " in line]
        if starts:
            return lines[starts[-1]:starts[-1] + LOG_LINES]
    return []


def prepare(shown_version: str = "", today: date | None = None) -> dict:
    """{"body", "url" (to open the issue form with it filled in; empty when
    the text is too long for one), "repo"}. `shown_version`: the one the page
    shows next to the app's name (read from the tag when it was built)."""
    shown = shown_version if re.fullmatch(r"v?[\w.+-]{1,40}", shown_version or "") else ""
    version = updater.installed_version() or shown or "run from source"
    where = "phone" if settings.read_only_mode else f"{platform.system()} {platform.release()}"
    failures = _failures()
    log = _last_error_in_log(today or date.today())
    body = "\n".join([
        "**What happened**", "", "(What you did, and what went wrong.)", "",
        "**What you expected**", "", "", "---",
        f"Version: {HIDDEN_VERSION} · {where} · Python {sys.version.split()[0]}", "",
        "Failures in the last 7 days (Speed and errors):",
        *(failures or ["- none"]), "",
        *(["The last error in the app log:", "```", *log, "```"] if log else []),
    ])
    body = hide(body, _names()).replace(HIDDEN_VERSION, version)
    page = repo()
    url = f"{page}/issues/new?body={quote(body)}" if page else ""
    return {"body": body, "url": url if len(url) <= MAX_URL else "", "repo": page}
