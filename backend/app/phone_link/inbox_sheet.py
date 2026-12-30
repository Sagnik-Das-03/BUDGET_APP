"""The phone inbox Sheet: the phone's entries over the internet, with no
Wi-Fi link to this computer.

One Sheet per account, with an Inbox tab. The phone adds a row per entry;
this computer reads the tab every minute, puts new rows in the same inbox
as entries from the Wi-Fi link or a file (app/phone_link/desktop.py: the
same checks, the same "already there?" warning, the same Phone queue), and
writes the answer back on the row, which the phone reads to close its own.
Nothing but this computer ever writes into a profile's real Sheet.

    Sign in with Google   the app makes the Sheet in that Google Drive and
                          shares it with the phone's view-only key, if set.
    Service account key   Google gives service accounts no Drive space, so
                          the person makes an empty Sheet, shares it as
                          Editor with the writer and the reader key, and
                          pastes its link: checked at once.

The reader key can write to this one Sheet, nothing else: the worst a lost
phone could do is add rows here, and every row is still checked, and only
for this account's own profiles.

"Accept automatically" adds what comes in without asking, except an entry
that looks like one already there: that waits in the Phone queue."""
import json
import logging
import re
import threading
import time
from datetime import datetime
from typing import Optional

from app.core import paths
from app.core.config import UNDER_TEST
from app.phone_link import desktop
from app.phone_link.store import JsonFile
from app.security import keys
from app.security.user_registry import registry
from app.sheets.adapter import GoogleSheetsService

logger = logging.getLogger(__name__)

TAB = "Inbox"
HEADER = ["ID", "Account", "Profile", "Spreadsheet ID", "Transaction", "Sent at", "Answer", "Answered at"]
ANSWER_COLUMN = HEADER.index("Answer")
POLL_SECONDS = 60
SOURCE = "inbox-sheet"
_file = JsonFile(paths.STATE / "phone_inbox_sheets.json", {"accounts": {}})
_lock = threading.RLock()
_stop = threading.Event()
_thread: Optional[threading.Thread] = None
_service = GoogleSheetsService  # tests put a fake here


def title(account: str) -> str:
    """The name a signed-in account's inbox gets: a signed-in phone finds it
    by this name (android/.../viewers.py), before the desktop told it the id."""
    return f"Budget Tracker - {account} inbox"


def _read() -> dict:
    return _file.read()["accounts"]


def _update(account: str, **changes) -> dict:
    with _lock:
        data = _file.read()
        entry = {**data["accounts"].get(account, {}), **changes}
        data["accounts"][account] = entry
        _file.write(data)
        return entry


def settings_for(account: str) -> dict:
    entry = _read().get(account, {})
    sheet = entry.get("sheet")
    return {"google": registry.google_way(account), "sheet": sheet,
            "url": f"https://docs.google.com/spreadsheets/d/{sheet}" if sheet else None,
            "auto": bool(entry.get("auto")), "checked_at": entry.get("checked_at"), "error": entry.get("error", "")}


def sheet_id(account: str) -> Optional[str]:
    return _read().get(account, {}).get("sheet")


def _client(account: str, role: str):
    path = keys.account_key(account, role)
    return _service(path) if path else None


def _id_in(text: str) -> str:
    text = text.strip()
    found = re.search(r"/d/([A-Za-z0-9_-]{20,})", text) or re.fullmatch(r"([A-Za-z0-9_-]{20,})", text)
    if not found:
        raise ValueError("That isn't a Google Sheets link.")
    return found.group(1)


def _prepare(sheets, sheet: str) -> None:
    sheets.ensure_sheet(sheet, TAB)
    rows = sheets.get_rows(sheet, TAB)
    if not rows or rows[0][:len(HEADER)] != HEADER:
        sheets.update_rows(sheet, TAB, {1: HEADER})


def link_sheet(account: str, text: str) -> dict:
    """A service account key account: the Sheet the person made and shared."""
    if registry.google_way(account) == "signin":
        raise ValueError("This account signs in with Google: the app makes its inbox Sheet.")
    sheet = _id_in(text)
    writer, reader = _client(account, "writer"), _client(account, "reader")
    if writer is None or reader is None:
        raise ValueError("Set both Google keys on this page first: the writer reads the inbox, the phone writes with the reader.")
    try:
        _prepare(writer, sheet)
    except Exception:
        raise ValueError("The writer key can't edit that Sheet: share it with the writer's address as Editor.") from None
    try:
        reader.update_rows(sheet, TAB, {1: HEADER})  # the phone's key has to be able to write here
    except Exception:
        raise ValueError("The reader key can't edit that Sheet: share it with the reader's address as Editor too.") from None
    return _update(account, sheet=sheet, error="")


def make_sheet(account: str) -> dict:
    """A Sign in with Google account: the app makes the inbox in that Drive."""
    if registry.google_way(account) != "signin":
        raise ValueError("Paste the link of the Sheet you made instead.")
    writer = _client(account, "writer")
    if writer is None:
        raise ValueError("Sign in with Google first.")
    sheet = sheet_id(account) or writer.create_spreadsheet(title(account))
    _prepare(writer, sheet)
    _update(account, sheet=sheet, error="")
    share_with_reader(account)
    return settings_for(account)


def share_with_reader(account: str) -> None:
    """A signed-in account's inbox, shared as Editor with the phone's view-only key (if set)."""
    sheet = sheet_id(account)
    reader = keys.email(keys.account_key(account, "reader"))
    if not sheet or not reader or registry.google_way(account) != "signin" or _read()[account].get("shared") == reader:
        return
    writer = _client(account, "writer")
    if writer is not None:
        writer.share_with(sheet, reader, "writer")
        _update(account, shared=reader)


def unlink(account: str) -> None:
    """A signed-in account's old inbox is renamed, so a phone looking for it
    by name never finds one that's no longer read."""
    sheet = sheet_id(account)
    if sheet and registry.google_way(account) == "signin":
        try:
            writer = _client(account, "writer")
            if writer is not None:
                writer.rename_spreadsheet(sheet, f"{title(account)} (not used)")
        except Exception:
            logger.warning("Couldn't rename the old phone inbox Sheet", exc_info=True)
    with _lock:
        data = _file.read()
        data["accounts"].pop(account, None)
        _file.write(data)


def set_auto(account: str, on: bool) -> dict:
    _update(account, auto=on)
    return settings_for(account)


def _row(cells: list) -> Optional[dict]:
    cells = list(cells) + [""] * (len(HEADER) - len(cells))
    item_id = str(cells[0]).strip()
    if not (len(item_id) == 32 and item_id.isalnum()):
        return None
    try:
        transaction = json.loads(cells[4])
    except ValueError:
        transaction = None
    return {"id": item_id, "account": cells[1], "profile": cells[2], "spreadsheet_id": cells[3],
            "transaction": transaction, "answer": str(cells[ANSWER_COLUMN]).strip()}


def poll(account: str) -> dict:
    """Reads the account's inbox: new rows in, answers back. {new, added}."""
    sheet = sheet_id(account)
    writer = _client(account, "writer")
    if not sheet or writer is None:
        return {"new": 0, "added": 0}
    rows = writer.get_rows(sheet, TAB)
    found = {}
    for number, cells in enumerate(rows[1:], start=2):
        item = _row(cells)
        if item:
            found[item["id"]] = (number, cells, item)
    # Only this account's own profiles, whatever a row says: anything else is refused.
    fresh = [item for _, _, item in found.values() if not item["answer"]]
    mine = [i for i in fresh if desktop.owner_account(i) == account]
    refused = {i["id"] for i in fresh if i not in mine}
    new = desktop.collect_rows(mine, SOURCE)
    added = 0
    if _read().get(account, {}).get("auto"):
        waiting = {w["id"]: w for w in desktop.waiting_for(account)["items"]}
        # Never an edit or a delete: those always wait for a yes.
        go = [(i["id"], True, None) for i in mine if i["id"] in waiting
              and not waiting[i["id"]].get("duplicate") and "change" not in waiting[i["id"]]]
        if go:
            added = desktop.decide(account, go)["added"]
    answers = desktop.answers_for({i for i, (_, _, item) in found.items() if not item["answer"]})
    answers.update({i: "declined" for i in refused})
    now = datetime.now().isoformat(timespec="seconds")
    updates = {}
    for item_id, answer in answers.items():
        number, cells, _ = found[item_id]
        updates[number] = (list(cells) + [""] * len(HEADER))[:ANSWER_COLUMN] + [answer, now]
    if updates:
        writer.update_rows(sheet, TAB, updates)
        desktop.forget(set(answers) - refused)
    return {"new": new, "added": added}


def poll_all() -> None:
    for account in list(_read()):
        if not registry.account_exists(account):
            continue
        try:
            poll(account)
            _update(account, checked_at=time.time(), error="")
        except Exception as e:
            logger.warning("Phone inbox Sheet of %s couldn't be read: %s", account, e)
            _update(account, checked_at=time.time(), error="Couldn't read the inbox Sheet. Check the connection and that it's still shared.")


def _loop() -> None:
    while not _stop.wait(POLL_SECONDS):
        poll_all()


def start() -> None:
    global _thread
    if UNDER_TEST or (_thread and _thread.is_alive()):
        return
    _stop.clear()
    _thread = threading.Thread(target=_loop, name="phone-inbox-sheet", daemon=True)
    _thread.start()


def stop() -> None:
    _stop.set()
