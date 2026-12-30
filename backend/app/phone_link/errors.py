"""What failed on the phone, for Speed and errors on the desktop's Admin page.

The phone times its own requests and Sheets reads like the desktop does
(app/core/timings.py); with each exchange over the link it sends the rows
that failed, today's and the last DAYS days', newest first and at most MOST
of each. The desktop keeps the latest from each phone, until it's unlinked.
Inside the link's encryption like everything else on it; never anywhere else."""
import time
from typing import Optional

from app.core import paths, timings
from app.phone_link.store import JsonFile

WINDOWS = (1, timings.DAYS)
MOST = 30
_file = JsonFile(paths.PHONE_ERRORS, {"phones": {}})


def to_send() -> dict[str, list[dict]]:
    """On the phone: {"1": rows, "7": rows}, each row a timings row whose key
    says what kind it was ("sync · Asha-HDFC")."""
    out = {}
    for days in WINDOWS:
        summary = timings.summary(days)
        rows = [{**r, "key": f"{kind} · {r['key']}"} for kind in timings.KINDS for r in summary.get(kind, []) if r["errors"]]
        rows.sort(key=lambda r: -(r["last_error"] or {}).get("at", 0))
        out[str(days)] = rows[:MOST]
    return out


_NUMBERS = ("count", "errors", "refused", "average_ms", "typical_ms", "slow_ms", "max_ms")


def _clean(row) -> Optional[dict]:
    """A row as the desktop shows it, or None: what a phone sends is checked."""
    if not isinstance(row, dict) or not isinstance(row.get("key"), str):
        return None
    if not all(isinstance(row.get(n), int) and not isinstance(row.get(n), bool) and row[n] >= 0 for n in _NUMBERS):
        return None
    last = row.get("last_error")
    if last is not None:
        if not (isinstance(last, dict) and isinstance(last.get("at"), int) and isinstance(last.get("what"), str)):
            return None
        last = {"at": last["at"], "what": last["what"][:timings.MAX_ERROR]}
    return {"key": row["key"][:200], **{n: row[n] for n in _NUMBERS}, "last_error": last}


def take(phone: str, name: str, sent) -> None:
    """On the desktop: what one phone sent. Nothing sent (an app from before
    this) leaves what was there."""
    if not isinstance(sent, dict):
        return
    windows = {str(days): [r for r in map(_clean, sent.get(str(days)) or [] if isinstance(sent.get(str(days)), list) else [])
                           if r][:MOST] for days in WINDOWS}
    data = _file.read()
    before = data["phones"].get(phone, {})
    if before.get("windows") == windows and before.get("name") == name:
        return  # not a write per exchange
    data["phones"][phone] = {"name": name, "at": round(time.time()), "windows": windows}
    _file.write(data)


def forget(phone: str) -> None:
    data = _file.read()
    if data["phones"].pop(phone, None) is not None:
        _file.write(data)


def shown(days: int) -> list[dict]:
    """Every linked phone's rows for Today (1) or the week, its name in front."""
    window = "1" if days == 1 else str(timings.DAYS)
    return [{**r, "key": f"{p['name']} · {r['key']}"}
            for p in _file.read()["phones"].values() for r in p["windows"].get(window, [])]
