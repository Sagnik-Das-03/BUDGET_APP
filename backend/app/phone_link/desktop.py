"""The desktop's side. Nothing runs, and nothing is sent, until someone presses
"Look for phone"; that starts one session, which ends by itself. Collected
entries wait in an inbox file, so they can be answered with the phone long
gone, and are added to a profile only when its account says so."""
import http.client
import json
import logging
import secrets
import select
import socket
import threading
import time
from datetime import date
from typing import Optional

from sqlalchemy import select as sql_select

from app.core.config import BASE_DIR
from app.money import currency
from app.core.db import session_for
from app.models import Transaction, TransactionType
from app.phone_link import wire
from app.phone_link.store import JsonFile
from app.phone_link.wire import Keys, Refused
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import TransactionIn
from app.sync.profiles import sync_soon
from app.security import keys as google_keys
from app.security.user_registry import registry

logger = logging.getLogger("budget_tracker.phone_link")

SESSION_SECONDS = 300
CALL_EVERY = 3
PROBE_SECONDS = 0.8
NEARBY_SECONDS = 12
DUPLICATE_DAYS = 2  # a bank often books a payment later
KEEP_DONE_SECONDS = 400 * 24 * 3600

_LINK_PATH = BASE_DIR / "data" / ".phone_link"
_inbox_file = JsonFile(BASE_DIR / "data" / "phone_inbox.json", {"items": {}})

_lock = threading.RLock()        # the link and the session
_inbox_lock = threading.RLock()  # the inbox file
_wake = threading.Event()
_session: Optional[dict] = None  # {"until", "last_seen", "error"}
_pairing: Optional[dict] = None
_nearby: dict[str, dict] = {}    # address -> {"name", "port"}, from the last look
_phone_readers: dict[str, str] = {}  # link id -> which reader keys that phone said it holds
_phone_can: dict[str, list] = {}     # link id -> what that phone said it takes ("registry": the profile list)
_phone_has: dict[str, set] = {}      # link id -> the profiles it holds, once it confirmed them


# ---------- the link ----------

def _read_link() -> Optional[dict]:
    from app.security.credentials_crypto import decrypt_bytes
    if not _LINK_PATH.exists():
        return None
    try:
        saved = json.loads(decrypt_bytes(_LINK_PATH.read_bytes()))
        return {**saved, "keys": Keys(bytes.fromhex(saved["root"]))}
    except Exception:
        logger.exception("The stored phone link can't be read - link the phone again")
        return None


def _write_link(link: dict) -> None:
    from app.security.credentials_crypto import encrypt_text
    _LINK_PATH.parent.mkdir(parents=True, exist_ok=True)
    _LINK_PATH.write_bytes(encrypt_text(json.dumps(
        {"root": link["keys"].root.hex(), "name": link["name"], "host": link["host"], "port": link["port"],
         "accounts": link.get("accounts", [])})))


# ---------- finding and calling ----------

def _own_addresses() -> list[str]:
    """One per network: a broadcast leaves through a single one, and a PC with
    a virtual network (Docker, WSL) often picks that."""
    try:
        return [ip for ip in socket.gethostbyname_ex(socket.gethostname())[2] if not ip.startswith("127.")] or [""]
    except OSError:
        return [""]


def _look(keys: Optional[Keys] = None, address: str = "") -> dict[str, dict]:
    """One question to the network, then a moment of listening."""
    nonce, packet = wire.probe(keys)
    found: dict[str, dict] = {}
    sockets = []
    try:
        for own in _own_addresses() if not address else [""]:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sockets.append(s)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                s.bind((own, 0))
                s.sendto(packet, (address or "255.255.255.255", wire.PORT))
            except OSError:
                pass  # a network that is down; the others still count
        end = time.monotonic() + PROBE_SECONDS
        while (left := end - time.monotonic()) > 0:
            for s in select.select(sockets, [], [], left)[0]:
                try:
                    data, (host, _) = s.recvfrom(1024)
                except OSError:
                    continue
                reply = wire.read_packet(data)
                port = reply.get("port")
                if reply.get("n") != nonce or not isinstance(port, int) or not wire.is_local(host):
                    continue
                if keys:
                    if wire.same(reply.get("mac"), keys.mac("here", f"{nonce}:{port}")):
                        return {host: {"name": "", "port": port}}
                elif "name" in reply:
                    found[host] = {"name": wire.clean_name(reply["name"]), "port": port}
    finally:
        for s in sockets:
            s.close()
    return found


def _post(host: str, port: int, message: dict) -> dict:
    """http.client: no proxies, no redirects, just that address."""
    connection = http.client.HTTPConnection(host, port, timeout=4)
    try:
        connection.request("POST", "/api/link", json.dumps(message),
                           {"Content-Type": "application/json", "User-Agent": "BudgetTracker Desktop"})
        response = connection.getresponse()
        body = response.read(4_000_000)
    except http.client.HTTPException as e:
        raise OSError(str(e)) from e
    finally:
        connection.close()
    if response.status != 200:
        raise Refused(f"the phone answered {response.status}")
    try:
        return json.loads(body)
    except ValueError:
        raise Refused("unreadable") from None


def _say(to: dict, message: dict) -> dict:
    sealed = to["keys"].seal(wire.TO_PHONE, message)
    return to["keys"].open(wire.TO_DESKTOP, _post(to["host"], to["port"], sealed), answers=sealed["n"])


# ---------- linking ----------

def look_for_new(address: str = "") -> list[dict]:
    global _nearby
    if address and not wire.is_local(address):
        raise ValueError("That isn't an address on your own network, like 192.168.0.12.")
    _nearby = _look(address=address)
    return [{"address": host, "name": p["name"]} for host, p in sorted(_nearby.items())]


def start_linking(address: str, account: str) -> None:
    """`account`: who is linking it, logged in here. The phone gets that
    account's profiles; another account adds itself later (add_account)."""
    global _pairing
    phone = _nearby.get(address)
    if not phone:
        raise ValueError("That phone isn't there any more. Look for it again.")
    private, public = wire.crypto.new_key()
    mine = (public, secrets.token_bytes(16))
    theirs = _post(address, phone["port"], {"step": "hello", "commitment": wire.commitment(*mine)})
    peer = (wire.unb64(theirs.get("public")), wire.unb64(theirs.get("nonce")))
    keys = wire.agree(private, peer[0], mine, peer)
    _post(address, phone["port"], {"step": "reveal", "public": wire.b64(mine[0]), "nonce": wire.b64(mine[1]),
                                   "name": wire.clean_name(socket.gethostname())})
    with _lock:
        _pairing = {"keys": keys, "host": address, "port": phone["port"], "name": wire.clean_name(theirs.get("name")),
                    "until": time.time() + wire.CODE_SECONDS, "accounts": [account]}


def start_qr(account: str) -> dict:
    """A code for the phone to scan. Linked once the person says both show
    the same number."""
    global _pairing
    with _lock:
        if _read_link():
            raise ValueError("A phone is linked already. Unlink it first.")
        secret = secrets.token_bytes(32)
        keys = wire.qr_keys(secret)
        # The phone's address comes later: the desktop finds it on the Wi-Fi, if ever.
        _pairing = {"keys": keys, "host": "", "port": wire.PORT, "name": "Phone", "qr": True,
                    "until": time.time() + wire.QR_SECONDS, "accounts": [account]}
        return {"text": wire.qr_text(secret, socket.gethostname()), "code": keys.code, "seconds": wire.QR_SECONDS}


def finish_qr(code: str) -> None:
    global _pairing
    with _lock:
        pairing = _pairing
        if not pairing or not pairing.get("qr") or time.time() > pairing["until"]:
            _pairing = None
            raise ValueError("That took too long. Show a new code.")
        if not wire.same(code, pairing["keys"].code):
            raise ValueError("That isn't the code shown.")
        _write_link(pairing)
        _pairing = None


def finish_linking() -> bool:
    """The person says the numbers match. False until they've said so on the
    phone as well."""
    global _pairing
    with _lock:
        pairing = _pairing
    if not pairing or pairing.get("qr"):
        raise ValueError("Nothing is being linked.")
    if time.time() > pairing["until"]:
        _pairing = None
        raise ValueError("That took too long. Try linking again.")
    try:
        answer = _say(pairing, {"op": "exchange"})
    except Refused:
        _pairing = None
        raise ValueError("The phone said no, or took too long. Try linking again.") from None
    if answer.get("wait"):
        return False
    with _lock:
        _write_link(pairing)
        _pairing = None
    _collect(answer)
    start_session()
    return True


def cancel_linking() -> None:
    global _pairing
    with _lock:
        pairing, _pairing = _pairing, None
    _tell_unlinked(pairing)


def _tell_unlinked(other: Optional[dict]) -> None:
    if other and other.get("host"):
        try:
            _say(other, {"op": "unlink"})
        except (OSError, Refused):
            pass  # not there: it's unlinked in its own app


def add_account(account: str) -> None:
    """The logged-in account puts itself on the linked phone. Only itself:
    nobody adds another account's profiles to a phone."""
    with _lock:
        link = _read_link()
        if not link:
            raise ValueError("No phone is linked.")
        if account not in link.get("accounts", []):
            _write_link({**link, "accounts": [*link.get("accounts", []), account]})
    _wake.set()


def remove_account(account: str) -> None:
    """The logged-in account takes itself off the linked phone: its profiles
    and keys go from the phone at the next exchange."""
    with _lock:
        link = _read_link()
        if link and account in link.get("accounts", []):
            _write_link({**link, "accounts": [a for a in link["accounts"] if a != account]})
    _wake.set()


def phone_view(account: str) -> dict:
    """What the logged-in account may know about the phone: whether it's on
    it, and which of its profiles the phone doesn't have yet (known once the
    phone has answered since this app started). Never other accounts."""
    with _lock:
        link = _read_link()
    if not link or account not in link.get("accounts", []):
        return {"on_phone": False, "not_on_phone": []}
    held = _phone_has.get(link["keys"].id)
    if held is None:
        return {"on_phone": True, "not_on_phone": []}
    mine = google_keys.for_phone([account], with_list=False)["registry"]["profiles"]
    return {"on_phone": True, "not_on_phone": sorted(p["username"] for p in mine if p["username"] not in held)}


def unlink() -> None:
    global _session
    with _lock:
        link, _session = _read_link(), None
        _LINK_PATH.unlink(missing_ok=True)
    _wake.set()
    _tell_unlinked(link)


# ---------- a session ----------

def start_session() -> None:
    global _session
    with _lock:
        if not _read_link():
            raise ValueError("Link your phone first.")
        if _session is None:
            _session = {"last_seen": 0.0, "error": ""}
            threading.Thread(target=_run_session, args=(_session,), name="phone-session", daemon=True).start()
        _session["until"] = time.time() + SESSION_SECONDS


def stop_session() -> None:
    global _session
    with _lock:
        _session = None
    _wake.set()


def _run_session(session: dict) -> None:
    """Ends with its own session, not one started after it was stopped."""
    global _session
    while True:
        with _lock:
            link = _read_link()
            if _session is not session:
                return
            if not link or time.time() > session["until"]:
                _session = None
                return
        _wake.clear()
        error, seen = "", False
        try:
            _call(link)
            seen = True
        except OSError:
            error = "not found"
        except Refused:
            error = "refused"
        except Exception:
            logger.exception("Couldn't collect from the phone")
            error = "failed"
        with _lock:
            session["error"] = error
            if seen:
                session["last_seen"] = time.time()
        _wake.wait(CALL_EVERY)


def _call(link: dict) -> None:
    sent = _unsent_answers()
    message = {"op": "exchange", "answers": sent}
    # The phone's accounts' profiles and reader keys, never another
    # account's: sent inside the link's own encryption, only when the phone
    # doesn't hold these already. A link from before accounts were in it
    # gets nothing new (and keeps what it has) until an account adds itself.
    # Nor does a phone before its first answer since this app started: only
    # then is it known whether it's too old to take the profile list from the
    # link, and so needs the phone list Sheet's key.
    link_id, accounts = link["keys"].id, link.get("accounts") or []
    can = _phone_can.get(link_id)
    readers = google_keys.for_phone(accounts, with_list="registry" not in can) if accounts and can is not None else None
    if readers is not None and _phone_readers.get(link_id) != wire.readers_hash(readers):
        message["readers"] = readers
    try:
        if not link["host"]:
            raise OSError("not found yet")  # linked by QR code, never seen on the Wi-Fi
        answer = _say(link, message)
    except (OSError, Refused):
        # Its address changes now and then; someone else may have the old one.
        found = _look(link["keys"]) or (link["host"] and _look(link["keys"], link["host"]))
        if not found:
            raise
        host, phone = next(iter(found.items()))
        link = {**link, "host": host, "port": phone["port"]}
        answer = _say(link, message)
        _keep(link)
    _named(link, answer.get("name"))
    _phone_readers[link_id] = answer.get("readers")
    _phone_can[link_id] = answer.get("can") if isinstance(answer.get("can"), list) else []
    if readers is not None and answer.get("readers") == wire.readers_hash(readers):
        _phone_has[link_id] = {p["username"] for p in readers["registry"]["profiles"]}
    _collect(answer, sent)


def _keep(link: dict) -> None:
    with _lock:
        if _LINK_PATH.exists():
            _write_link(link)


def _named(link: dict, name) -> None:
    """A phone linked by QR code tells its name the first time it's heard from."""
    if isinstance(name, str) and name and wire.clean_name(name) != link["name"]:
        _keep({**link, "name": wire.clean_name(name)})


def status() -> dict:
    with _lock:
        link, session, pairing = _read_link(), _session, _pairing
        if pairing and time.time() > pairing["until"]:
            pairing = None
        return {
            "phone": link["name"] if link else "",
            "looking": session is not None,
            "nearby": bool(session) and time.time() - session["last_seen"] < NEARBY_SECONDS,
            "error": session["error"] if session else "",
            "linking": {"name": pairing["name"], "code": pairing["keys"].code} if pairing and not pairing.get("qr") else None,
        }


# ---------- the inbox ----------

def _checked(transaction) -> Optional[dict]:
    """What the phone sent, held to the same rules as the Add form."""
    try:
        t = TransactionIn(**transaction)
        if not t.category.strip() or len(t.category) > 64 or len(t.account or "") > 64 or not t.amount < 1e12:
            return None
        return {"date": t.date.isoformat(), "description": t.description, "amount": t.amount,
                "transaction_type": t.transaction_type, "category": t.category.strip(), "account": t.account,
                "notes": t.notes}
    except Exception:
        return None


def _unsent_answers() -> dict:
    with _inbox_lock:
        return {i["id"]: i["state"] for i in _inbox_file.read()["items"].values() if i["state"] != "waiting"}


def _collect(answer: dict, told: Optional[dict] = None) -> int:
    """How many are new."""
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
                "id": item_id, "account": str(row.get("account")), "profile": str(row.get("profile")),
                "spreadsheet_id": str(row.get("spreadsheet_id") or ""), "transaction": transaction,
                "received_at": time.time(), "state": "waiting" if transaction else "declined",
            }
            added += 1
        if added or told:
            _inbox_file.write(inbox)
    with _lock:
        if added and _session is not None:
            _session["until"] = time.time() + SESSION_SECONDS
    return added


def import_file(data: bytes) -> dict:
    """A queue the phone sent as a file. Its entries wait here like those that
    came over the Wi-Fi."""
    link = _read_link()
    if not link:
        raise ValueError("Link your phone first: the file can only be opened with that link.")
    try:
        sealed = json.loads(data[:wire.FILE_LIMIT + 1]) if len(data) <= wire.FILE_LIMIT else None
    except ValueError:
        sealed = None
    if not isinstance(sealed, dict) or sealed.get("app") != wire.FILE_APP:
        raise Refused("not a queue file")
    if sealed.get("id") != link["keys"].id:
        raise Refused("from another phone")
    opened = link["keys"].open(wire.IN_A_FILE, sealed, answers="file")
    rows = opened.get("items")
    if not isinstance(rows, list):
        raise Refused("unreadable")
    _named(link, opened.get("name"))
    new = _collect({"items": rows})
    return {"new": new, "already": len(rows) - new}


def _owner(item: dict) -> Optional[dict]:
    """The profile here. By its Sheet first: that survives a rename."""
    users = registry.list_users()
    sheet = item["spreadsheet_id"]
    matches = [u for u in users if sheet and u.get("spreadsheet_id") == sheet] or users
    named = next((u for u in matches if u["username"] == item["profile"]), None)
    return named or (matches[0] if len(matches) == 1 and matches is not users else None)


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
    profiles, duplicates, currencies = {}, {}, {}
    for owner in {o["username"]: o for _, o in rows if o}.values():
        with session_for(owner["db_file"]) as session:
            profiles[owner["username"]] = [c.name for c in CategoryRepository(session).choosable()]
            currencies[owner["username"]] = currency.get(session).shown
            for item in (i for i, o in rows if o and o["username"] == owner["username"]):
                duplicates[item["id"]] = _already_there(session, item)
    return {
        "items": [{"id": i["id"], "received_at": i["received_at"], **i["transaction"],
                   "profile": o["username"] if o else i["profile"], "profile_exists": o is not None,
                   "duplicate": duplicates.get(i["id"]), "currency": currencies.get(o["username"]) if o else None} for i, o in rows],
        "categories": profiles,
    }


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
            if not accept:
                item["state"], declined = "declined", declined + 1
            elif not owner:
                problems.append(f"There is no profile {item['profile']} here any more.")
                continue
            else:
                try:
                    _add(item, owner, category)
                except Exception:
                    logger.exception("Couldn't add a queued transaction")
                    problems.append(f"{item['transaction']['description']} couldn't be saved. Try it again.")
                    continue
                item["state"], added = "added", added + 1
                touched.add(owner["username"])
            _inbox_file.write(inbox)  # after each, so a crash repeats nothing
    sync_soon(n for n in touched if n != registry.get_active())  # that one syncs by itself
    with _lock:
        if _session is not None:
            _session["until"] = time.time() + SESSION_SECONDS
    _wake.set()
    return {"added": added, "declined": declined, "problems": problems}


def _add(item: dict, owner: dict, category: Optional[str]) -> None:
    t = TransactionIn(**{**item["transaction"], **({"category": category} if category else {})})
    with session_for(owner["db_file"]) as session:
        if session.scalar(sql_select(Transaction.id).where(Transaction.phone_queue_id == item["id"])) is not None:
            return  # added just before a crash
        txn = TransactionRepository(session).create(
            date=t.date, description=t.description, amount=t.amount, transaction_type=TransactionType(t.transaction_type),
            category=CategoryRepository(session).add(t.category), account=AccountRepository(session).resolve(t.account),
            notes=t.notes,
        )
        txn.phone_queue_id = item["id"]
        session.commit()
