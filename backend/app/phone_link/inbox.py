"""Entries from the phone wait here, in a file, until their account answers:
added to its profile, or declined. They come over the Wi-Fi
(app/phone_link/desktop.py), in a file the phone sent, or from the phone
inbox Sheet (app/phone_link/inbox_sheet.py); whose they are is decided by
this computer's own list, not by what the phone says."""
import logging
import threading
import time
from datetime import date
from typing import Optional

from sqlalchemy import select as sql_select

from app.core import paths
from app.core.db import session_for
from app.models import Transaction, TransactionType
from app.money import currency, renames, transfers
from app.phone_link import changes
from app.phone_link.store import JsonFile
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import TransactionIn
from app.security.user_registry import registry
from app.sync.profiles import sync_soon

logger = logging.getLogger("budget_tracker.phone_link")

DUPLICATE_DAYS = 2  # a bank often books a payment later
KEEP_DONE_SECONDS = 400 * 24 * 3600

_inbox_file = JsonFile(paths.PHONE_INBOX, {"items": {}})
_inbox_lock = threading.RLock()


def _checked(transaction) -> Optional[dict]:
    """What the phone sent, held to the same rules as the Add form."""
    if changes.of(transaction) is not None:  # an edit or a delete (changes.py)
        change = changes.checked(changes.of(transaction))
        return {"change": change} if change else None
    try:
        t = TransactionIn(**transaction)
        if not t.category.strip() or len(t.category) > 64 or len(t.account or "") > 64 or not t.amount < 1e12:
            return None
        out = {"date": t.date.isoformat(), "description": t.description, "amount": t.amount,
               "transaction_type": t.transaction_type, "category": t.category.strip(), "account": t.account,
               "notes": t.notes}
        to = transaction.get("to_profile")
        if to is not None:  # money moved to another profile (quick add's Transfer)
            if not isinstance(to, str) or not 0 < len(to) <= 64 or t.transaction_type != "Expense":
                return None
            out["to_profile"] = to
        return out
    except Exception:
        logger.warning("Something from the phone was left out: it didn't pass the checks", exc_info=True)
        return None


def unsent_answers(phone: str) -> dict:
    """The answers that phone hasn't heard: to what it sent (or what came
    before phones were told apart)."""
    with _inbox_lock:
        return {i["id"]: i["state"] for i in _inbox_file.read()["items"].values()
                if i["state"] != "waiting" and i.get("phone") in (phone, "", None)}


def collect(answer: dict, told: Optional[dict] = None, phone: str = "") -> int:
    """How many are new. `phone`: the link id they came from."""
    with _inbox_lock:
        inbox = _inbox_file.read()
        items = inbox["items"]
        # Answered and forgotten here, so an old file can't bring one back.
        done = {k: v for k, v in inbox.get("done", {}).items() if v > time.time() - KEEP_DONE_SECONDS}
        for item_id in told or {}:
            items.pop(item_id, None)  # the phone knows; done with it
            done[item_id] = time.time()
        inbox["done"] = done
        added = 0
        for row in answer.get("items") or []:
            item_id = str(row.get("id"))
            if item_id in items or item_id in done or not (len(item_id) == 32 and item_id.isalnum()):
                continue
            transaction = _checked(row.get("transaction"))
            items[item_id] = {
                "id": item_id, "phone": phone, "account": str(row.get("account")), "profile": str(row.get("profile")),
                "spreadsheet_id": str(row.get("spreadsheet_id") or ""), "transaction": transaction,
                "received_at": time.time(), "state": "waiting" if transaction else "declined",
            }
            added += 1
        if added or told:
            _inbox_file.write(inbox)
    return added


def owner_account(item: dict) -> Optional[str]:
    """Whose profile an entry is for, by this computer's own list."""
    owner = _owner({"spreadsheet_id": str(item.get("spreadsheet_id") or ""), "profile": str(item.get("profile"))})
    return owner.get("account") if owner else None


def forget(ids: set[str]) -> None:
    """Answered and the answer is in the inbox Sheet: done here, like once the
    phone was told over the Wi-Fi."""
    if ids:
        collect({}, told=dict.fromkeys(ids))


def answers_for(ids: set[str]) -> dict[str, str]:
    """The answer given here to each of these entries, once there is one."""
    with _inbox_lock:
        items = _inbox_file.read()["items"]
        return {i: items[i]["state"] for i in ids if i in items and items[i]["state"] in ("added", "declined")}


def _owner(item: dict) -> Optional[dict]:
    """The profile here. By its Sheet first: that survives a rename."""
    users = registry.list_users()
    sheet = item["spreadsheet_id"]
    matches = [u for u in users if sheet and u.get("spreadsheet_id") == sheet] or users
    named = next((u for u in matches if u["username"] == item["profile"]), None)
    return named or (matches[0] if len(matches) == 1 and matches is not users else None)


def waiting_count(account: str) -> int:
    """How many entries from the phone wait for this account's answer."""
    with _inbox_lock:
        return len(_for_account(_inbox_file.read(), account))


def _for_account(inbox: dict, account: str) -> list[tuple[dict, Optional[dict]]]:
    """Whose it is gets decided by this computer, not by what the phone says."""
    out = []
    for item in inbox["items"].values():
        if item["state"] == "waiting":
            owner = _owner(item)
            if (owner.get("account") if owner else item["account"]) == account:
                out.append((item, owner))
    return out


def _already_there(session, item: dict) -> Optional[dict]:
    """Probably the same purchase, e.g. from a bank import."""
    t = item["transaction"]
    if "change" in t:
        return None
    day = date.fromisoformat(t["date"])
    found = TransactionRepository(session).find_duplicates(
        date=day, amount=t["amount"], transaction_type=t["transaction_type"], days=DUPLICATE_DAYS)
    if not found:
        return None
    closest = min(found, key=lambda f: abs(f.date - day))
    return {"date": closest.date.isoformat(), "description": closest.description}


def waiting_for(account: str) -> dict:
    with _inbox_lock:
        rows = _for_account(_inbox_file.read(), account)
    profiles, duplicates, currencies, now = {}, {}, {}, {}
    for owner in {o["username"]: o for _, o in rows if o}.values():
        with session_for(owner["db_file"]) as session:
            profiles[owner["username"]] = [c.name for c in CategoryRepository(session).choosable()]
            currencies[owner["username"]] = currency.get(session).shown
            for item in (i for i, o in rows if o and o["username"] == owner["username"]):
                duplicates[item["id"]] = _already_there(session, item)
                if "change" in item["transaction"]:
                    current, problem = changes.now(session, item["transaction"]["change"])
                    now[item["id"]] = {"now": current, "problem": problem}
    return {
        "items": [{"id": i["id"], "received_at": i["received_at"], **i["transaction"],
                   "profile": o["username"] if o else i["profile"], "profile_exists": o is not None,
                   "duplicate": duplicates.get(i["id"]), "currency": currencies.get(o["username"]) if o else None,
                   **now.get(i["id"], {})} for i, o in rows],
        "categories": profiles,
    }


def _what(item: dict) -> str:
    """The entry's name in a problem: its description."""
    t = item["transaction"]
    return t["change"]["before"]["description"] if "change" in t else t["description"]


def _add(item: dict, owner: dict, category: Optional[str]) -> None:
    """An edit or a delete from the phone (changes.py) is made as it was asked.
    A transfer (`to_profile`) becomes both sides at once, and only between
    two profiles of the same account by this computer's own list: what the
    phone says about whose they are counts for nothing."""
    if "change" in item["transaction"]:
        change = item["transaction"]["change"]
        with session_for(owner["db_file"]) as session:
            if not changes.landed(session, change):  # made just before a crash
                changes.apply(session, change)
        return
    to = item["transaction"].get("to_profile")
    t = TransactionIn(**{**item["transaction"], **({"category": category} if category and not to else {})})
    with session_for(owner["db_file"]) as session:
        if session.scalar(sql_select(Transaction.id).where(Transaction.phone_queue_id == item["id"])) is not None:
            return  # added just before a crash
        if to:
            transfers.check_other(owner["username"], to)
        txn = TransactionRepository(session).create(
            date=t.date, description=renames.apply(session, t.description), amount=t.amount, transaction_type=TransactionType(t.transaction_type),
            category=CategoryRepository(session).add("Other" if to else t.category),
            account=AccountRepository(session).resolve(t.account), notes=t.notes,
        )
        txn.phone_queue_id = item["id"]
        if to:
            session.flush()
            transfers.mark(session, owner["username"], txn.transaction_id, to, create=True)  # commits both
        else:
            session.commit()


def decide(account: str, decisions: list[tuple[str, bool, Optional[str]]]) -> dict:
    """(id, add it?, another category)"""
    added, declined, problems, touched = 0, 0, [], set()
    with _inbox_lock:
        inbox = _inbox_file.read()
        mine = {item["id"]: (item, owner) for item, owner in _for_account(inbox, account)}
        for item_id, accept, category in decisions:
            if item_id not in mine:
                problems.append("One was already answered.")
                continue
            item, owner = mine.pop(item_id)
            to = item["transaction"].get("to_profile")
            if not accept:
                item["state"], declined = "declined", declined + 1
            elif not owner:
                problems.append(f"There is no profile {item['profile']} here any more.")
                continue
            else:
                try:
                    _add(item, owner, category)
                except transfers.TransferError as e:
                    problems.append(f"{_what(item)}: {e.message}")
                    continue
                except changes.ChangeError as e:
                    problems.append(f"{_what(item)}: {e}")
                    continue
                except Exception:
                    logger.exception("Couldn't add a queued transaction")
                    problems.append(f"{_what(item)} couldn't be saved. Try it again.")
                    continue
                item["state"], added = "added", added + 1
                touched.update([owner["username"], *([to] if to else [])])
            _inbox_file.write(inbox)  # after each, so a crash repeats nothing
    sync_soon(n for n in touched if n != registry.get_active())  # that one syncs by itself
    return {"added": added, "declined": declined, "problems": problems}
