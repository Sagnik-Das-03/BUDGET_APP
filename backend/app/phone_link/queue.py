"""The phone's queue. It is not part of any profile's data: queued entries
count in no total until the desktop has added them and they come back through
the Sheet.

    waiting     only here
    sent        the person tapped Send; goes out while the two are connected
    delivered   the desktop has it and is asking
    filed       put in a file to send by mail, WhatsApp or Bluetooth. The
                phone hears no answer to a file: it closes one when it turns
                up in its profile (from the Sheet), or when the two meet on
                the Wi-Fi
    added / declined   the answer, kept for a month"""
import threading
import time
import uuid
from typing import Callable

from app.core.config import BASE_DIR
from app.phone_link.store import JsonFile

KEEP_ANSWERED_SECONDS = 30 * 24 * 3600
MAX_OPEN = 500
OPEN = ("waiting", "sent", "delivered", "filed")
_file = JsonFile(BASE_DIR / "data" / "phone_queue.json", {"items": []})
_lock = threading.Lock()


_skipped = JsonFile(BASE_DIR / "data" / "phone_queue_skipped.json", {})


def skipped(account: str, month: str) -> set[str]:
    """Repeating payments answered "not this month", as profile|series."""
    return set(_skipped.read().get(account, {}).get(month, []))


def skip(account: str, month: str, what: str) -> None:
    with _lock:
        data = _skipped.read()
        # Only this month counts: earlier answers are forgotten.
        data[account] = {month: sorted(set(data.get(account, {}).get(month, [])) | {what})}
        _skipped.write(data)


def _save(items: list[dict]) -> None:
    old = time.time() - KEEP_ANSWERED_SECONDS
    _file.write({"items": [i for i in items if i["state"] in OPEN or i["answered_at"] > old]})


def items_for(account: str) -> list[dict]:
    with _lock:
        return [i for i in reversed(_file.read()["items"]) if i["account"] == account]


def add(account: str, profile: str, spreadsheet_id: str, transaction: dict) -> dict:
    item = {"id": uuid.uuid4().hex, "account": account, "profile": profile, "spreadsheet_id": spreadsheet_id,
            "transaction": transaction, "created_at": time.time(), "state": "waiting", "answered_at": 0}
    with _lock:
        items = _file.read()["items"]
        if sum(i["state"] in OPEN for i in items) >= MAX_OPEN:
            raise OverflowError(f"The queue is full ({MAX_OPEN}). Send it to the desktop first.")
        _save(items + [item])
    return item


def remove(account: str, item_id: str) -> bool:
    """Not once the desktop has it: then it's declined there instead."""
    with _lock:
        items = _file.read()["items"]
        kept = [i for i in items if not (i["id"] == item_id and i["account"] == account and i["state"] != "delivered")]
        if len(kept) == len(items):
            return False
        _save(kept)
        return True


def send(account: str) -> int:
    with _lock:
        items = _file.read()["items"]
        going = [i for i in items if i["account"] == account and i["state"] == "waiting"]
        for item in going:
            item["state"] = "sent"
        _save(items)
        return len(going)


def file_out(account: str, already_there: Callable[[dict], int]) -> list[dict]:
    """What goes in a file: everything the desktop doesn't have yet, also
    what went in an earlier file, in case that one never arrived.
    `already_there` counts the same transaction in its profile now, so that
    one entered there before doesn't close this one."""
    with _lock:
        items = _file.read()["items"]
        going = [i for i in items if i["account"] == account and i["state"] in ("waiting", "sent", "filed")]
        for item in going:
            if item["state"] != "filed":
                item.update(state="filed", there_before=already_there(item))
        if going:
            _save(items)
        return [_out(i) for i in going]


def settle_filed(account: str, already_there: Callable[[dict], int]) -> None:
    """Closes the filed ones that have since turned up in their profile."""
    with _lock:
        items = _file.read()["items"]
        done = [i for i in items if i["account"] == account and i["state"] == "filed"
                and already_there(i) > i.get("there_before", 0)]
        for item in done:
            item.update(state="added", answered_at=time.time())
        if done:
            _save(items)


def _out(item: dict) -> dict:
    return {k: item[k] for k in ("id", "account", "profile", "spreadsheet_id", "transaction", "created_at")}


def exchange(answers: dict) -> list[dict]:
    """Takes the desktop's answers and returns what is still open. Repeating
    it changes nothing, so a lost reply is simply asked for again."""
    with _lock:
        items = _file.read()["items"]
        before = [i["state"] for i in items]
        for item in items:
            answer = answers.get(item["id"])
            if item["state"] in ("sent", "delivered", "filed") and answer in ("added", "declined"):
                item.update(state=answer, answered_at=time.time())
            elif item["state"] in ("sent", "filed"):
                item["state"] = "delivered"
        if [i["state"] for i in items] != before:
            _save(items)
        return [_out(i) for i in items if i["state"] == "delivered"]
