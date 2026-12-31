"""The desktop's side. Nothing runs, and nothing is sent, until someone presses
"Look for phone"; that starts one session, which ends by itself. Collected
entries wait in an inbox file, so they can be answered with the phone long
gone, and are added to a profile only when its account says so.

Several phones can be linked, each with its own keys and its own accounts:
a new link adds a phone, never replaces one, and an account controls only
its own place on each phone."""
import http.client
import json
import logging
import secrets
import select
import socket
import threading
import time
from typing import Optional


from app.core import paths
from app.phone_link import errors, inbox, noise, wire, words
from app.phone_link.wire import Keys, Refused
from app.security import keys as google_keys
from app.security.user_registry import registry

logger = logging.getLogger("budget_tracker.phone_link")

SESSION_SECONDS = 300
CALL_EVERY = 3
PROBE_SECONDS = 0.8
NEARBY_SECONDS = 12
MAX_PHONES = 10

_LINK_PATH = paths.PHONE_LINK

_lock = threading.RLock()  # the link and the session
_wake = threading.Event()
_session: Optional[dict] = None  # {"until", "seen": {link id: time}, "errors": {link id: str}}
_pairing: Optional[dict] = None
_nearby: dict[str, dict] = {}    # address -> {"name", "port"}, from the last look
_phone_readers: dict[str, str] = {}  # link id -> which reader keys that phone said it holds
_phone_has: dict[str, set] = {}      # link id -> the profiles it holds, once it confirmed them
_phone_words: dict[str, Optional[str]] = {}  # link id -> which learned words it holds; None: an app without them


# ---------- the link ----------

def _read_links() -> list[dict]:
    """Every linked phone, oldest first. A file from before several phones
    holds one link on its own."""
    from app.security.credentials_crypto import decrypt_bytes
    if not _LINK_PATH.exists():
        return []
    try:
        saved = json.loads(decrypt_bytes(_LINK_PATH.read_bytes()))
        return [{**s, "keys": Keys(bytes.fromhex(s["root"]))} for s in saved.get("phones", [saved])]
    except Exception:
        logger.exception("The stored phone links can't be read - link the phones again")
        return []


def _read_link(phone: Optional[str] = None) -> Optional[dict]:
    """That phone's link (by its link id); with none named, the first one."""
    links = _read_links()
    return next((l for l in links if phone is None or l["keys"].id == phone), None)


def _write_links(links: list[dict]) -> None:
    from app.security.credentials_crypto import encrypt_text
    if not links:
        _LINK_PATH.unlink(missing_ok=True)
        return
    _LINK_PATH.parent.mkdir(parents=True, exist_ok=True)
    _LINK_PATH.write_bytes(encrypt_text(json.dumps({"phones": [
        {"root": l["keys"].root.hex(), "name": l["name"], "host": l["host"], "port": l["port"],
         "accounts": l.get("accounts", []), "noise": bool(l.get("noise"))} for l in links]})))


def _write_link(link: dict) -> None:
    """Keeps this phone's link: in its place if it's linked already, else as one more."""
    links = _read_links()
    ids = [l["keys"].id for l in links]
    if link["keys"].id in ids:
        i = ids.index(link["keys"].id)
        # Once by Noise, always: a copy read before the phone first answered
        # by Noise doesn't take that back.
        links[i] = {**link, "noise": bool(link.get("noise") or links[i].get("noise"))}
    else:
        links.append(link)
    _write_links(links)


def _room_for_one_more() -> None:
    if len(_read_links()) >= MAX_PHONES:
        raise ValueError(f"{MAX_PHONES} phones are linked already. Unlink one first.")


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
        answer = json.loads(body)
    except ValueError:
        raise Refused("unreadable") from None
    if not isinstance(answer, dict):
        raise Refused("unreadable")
    return answer


def _say(to: dict, message: dict) -> dict:
    """By Noise (noise.py). A phone that hasn't answered by Noise yet may run
    an app from before it: that one gets the old way, until it answers by
    Noise once. From then on its link takes nothing else, so someone on the
    Wi-Fi can't push it back to the old way."""
    try:
        answer = _say_by_noise(to, message)
    except Refused:
        if to.get("noise"):
            raise
        sealed = to["keys"].seal(wire.TO_PHONE, message)
        return to["keys"].open(wire.TO_DESKTOP, _post(to["host"], to["port"], sealed), answers=sealed["n"])
    if not to.get("noise"):
        to["noise"] = True  # a link being made is kept with it (finish_linking)
        _keep(to)
    return answer


def _say_by_noise(to: dict, message: dict) -> dict:
    """Two calls: the handshake (-> psk, e / <- e, ee), then the message and
    its answer in the session it made."""
    keys = to["keys"]
    handshake = noise.Initiator(keys.noise_psk, keys.noise_prologue)
    reply = _post(to["host"], to["port"], {"step": "noise", "id": keys.id, "m": wire.b64(handshake.first())})
    _, session = handshake.second(wire.unb64(reply.get("m")))
    if not isinstance(reply.get("s"), str):
        raise Refused("unreadable")
    reply = _post(to["host"], to["port"], {"step": "noise data", "s": reply["s"],
                                           "c": wire.b64(session.send(json.dumps(message).encode()))})
    try:
        answer = json.loads(session.receive(wire.unb64(reply.get("c"))))
    except ValueError:
        raise Refused("unreadable") from None
    if not isinstance(answer, dict):
        raise Refused("unreadable")
    return answer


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
    with _lock:
        _room_for_one_more()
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
        _room_for_one_more()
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
    if inbox.collect(answer, phone=pairing["keys"].id):
        _keep_looking()
    start_session()
    return True


def cancel_linking() -> None:
    global _pairing
    with _lock:
        pairing, _pairing = _pairing, None
    _tell_unlinked(pairing)


def _tell_unlinked(other: Optional[dict]) -> bool:
    if other and other.get("host"):
        try:
            _say(other, {"op": "unlink"})
            return True
        except (OSError, Refused):
            pass  # not there: it's unlinked in its own app
    return False


def add_account(account: str, phone: Optional[str] = None) -> None:
    """The logged-in account puts itself on a linked phone. Only itself:
    nobody adds another account's profiles to a phone."""
    with _lock:
        link = _read_link(phone)
        if not link:
            raise ValueError("That phone isn't linked.")
        if account not in link.get("accounts", []):
            _write_link({**link, "accounts": [*link.get("accounts", []), account]})
    _wake.set()


def remove_account(account: str, phone: Optional[str] = None) -> None:
    """The logged-in account takes itself off a linked phone: its profiles
    and keys go from the phone at the next exchange."""
    with _lock:
        link = _read_link(phone)
        if link and account in link.get("accounts", []):
            _write_link({**link, "accounts": [a for a in link["accounts"] if a != account]})
    _wake.set()


def phone_view(account: str) -> dict:
    """What the logged-in account may know about each phone: whether it's on
    it, and which of its profiles that phone doesn't have yet (known once the
    phone has answered since this app started). Never other accounts. The
    top-level on_phone and not_on_phone sum up every phone."""
    with _lock:
        links = _read_links()
    mine = None
    phones = []
    for link in links:
        on = account in link.get("accounts", [])
        held = _phone_has.get(link["keys"].id) if on else None
        if held is not None and mine is None:
            mine = [p["username"] for p in google_keys.for_phone([account])["registry"]["profiles"]]
        phones.append({"id": link["keys"].id, "name": link["name"], "on_phone": on,
                       "not_on_phone": sorted(p for p in mine if p not in held) if held is not None else []})
    return {"phones": phones, "on_phone": any(p["on_phone"] for p in phones),
            "not_on_phone": sorted({n for p in phones for n in p["not_on_phone"]})}


def unlink(account: Optional[str] = None, phone: Optional[str] = None) -> bool:
    """Whether the phone heard it. With other accounts still on that phone,
    `account` only takes itself off it: one account doesn't cut the phone off
    for the rest. Otherwise the phone is forgotten here; one that didn't hear
    keeps its link, profiles and reader keys until it's unlinked in its own
    app. No account (the CLI, tests): forgotten whoever is on it."""
    with _lock:
        link = _read_link(phone)
        if not link:
            return True
        others = [a for a in link.get("accounts", []) if a != account]
        if account is not None and others:
            _write_link({**link, "accounts": others})
            link = None
        else:
            _write_links([l for l in _read_links() if l["keys"].id != link["keys"].id])
            errors.forget(link["keys"].id)
            if _session is not None:
                _session["seen"].pop(link["keys"].id, None)
    _wake.set()
    return _tell_unlinked(link) if link else True


# ---------- a session ----------

def start_session() -> None:
    global _session
    with _lock:
        if not _read_links():
            raise ValueError("Link your phone first.")
        if _session is None:
            _session = {"seen": {}, "errors": {}}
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
            links = _read_links()
            if _session is not session:
                return
            if not links or time.time() > session["until"]:
                _session = None
                return
        _wake.clear()
        _round(session, links)
        _wake.wait(CALL_EVERY)


def _round(session: dict, links: list[dict]) -> None:
    """Every phone at once: one that's away (seconds of timeouts) doesn't
    make the others miss NEARBY_SECONDS."""
    def call(link: dict) -> None:
        error = ""
        try:
            _call(link)
        except OSError:
            error = "not found"
        except Refused:
            error = "refused"
        except Exception:
            logger.exception("Couldn't collect from a phone")
            error = "failed"
        with _lock:
            session["errors"][link["keys"].id] = error
            if not error:
                session["seen"][link["keys"].id] = time.time()

    calls = [threading.Thread(target=call, args=(link,), name="phone-call", daemon=True) for link in links]
    for thread in calls:
        thread.start()
    for thread in calls:
        thread.join()


def _call(link: dict) -> None:
    sent = inbox.unsent_answers(link["keys"].id)
    message = {"op": "exchange", "answers": sent}
    # The phone's accounts' profiles and reader keys, never another
    # account's: sent inside the link's own encryption, only when the phone
    # doesn't hold these already. A link from before accounts were in it
    # gets nothing new (and keeps what it has) until an account adds itself.
    link_id, accounts = link["keys"].id, link.get("accounts") or []
    readers = google_keys.for_phone(accounts) if accounts else None
    if readers is not None and _phone_readers.get(link_id) != wire.readers_hash(readers):
        message["readers"] = readers
    learned = None
    if accounts and _phone_words.get(link_id, "") is not None:
        learned = words.for_phone([u for a in accounts for u in registry.tenants_for_account(a)])
    if learned is not None and _phone_words.get(link_id) != words.words_hash(learned):
        message["words"] = learned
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
    name = answer.get("name")
    errors.take(link_id, wire.clean_name(name) if isinstance(name, str) and name else link["name"], answer.get("errors"))
    _phone_readers[link_id] = answer.get("readers")
    if learned is not None:
        _phone_words[link_id] = answer.get("words")  # None from an app before words.py: not sent again
    if readers is not None and answer.get("readers") == wire.readers_hash(readers):
        _phone_has[link_id] = {p["username"] for p in readers["registry"]["profiles"]}
    if inbox.collect(answer, sent, link["keys"].id):
        _keep_looking()


def _keep(link: dict) -> None:
    """Only while it's still linked: an unlink in the meantime wins."""
    with _lock:
        if _read_link(link["keys"].id):
            _write_link(link)


def _named(link: dict, name) -> None:
    """A phone linked by QR code tells its name the first time it's heard from."""
    if isinstance(name, str) and name and wire.clean_name(name) != link["name"]:
        _keep({**link, "name": wire.clean_name(name)})


def status() -> dict:
    """Each phone's news in `phones`; `phone`, `nearby` and `error` sum them up
    (the first phone's name, any phone there, the first problem)."""
    with _lock:
        links, session, pairing = _read_links(), _session, _pairing
        if pairing and time.time() > pairing["until"]:
            pairing = None
        now = time.time()
        phones = [{"id": l["keys"].id, "name": l["name"],
                   "nearby": bool(session) and now - session["seen"].get(l["keys"].id, 0) < NEARBY_SECONDS,
                   "error": session["errors"].get(l["keys"].id, "") if session else ""} for l in links]
        return {
            "phone": phones[0]["name"] if phones else "",
            "phones": phones,
            "looking": session is not None,
            "nearby": any(p["nearby"] for p in phones),
            "error": next((p["error"] for p in phones if p["error"] and not p["nearby"]), ""),
            "linking": {"name": pairing["name"], "code": pairing["keys"].code} if pairing and not pairing.get("qr") else None,
        }


# ---------- the inbox (app/phone_link/inbox.py) ----------

def _keep_looking() -> None:
    """Something new came, or was answered: the session stays on a while longer."""
    with _lock:
        if _session is not None:
            _session["until"] = time.time() + SESSION_SECONDS


def collect_rows(rows: list[dict], source: str) -> int:
    """Entries from the phone inbox Sheet (app/phone_link/inbox_sheet.py): they wait here like the others."""
    added = inbox.collect({"items": rows}, phone=source)
    if added:
        _keep_looking()
    return added


def import_file(data: bytes) -> dict:
    """A queue the phone sent as a file. Its entries wait here like those that
    came over the Wi-Fi."""
    links = _read_links()
    if not links:
        raise ValueError("Link your phone first: the file can only be opened with that link.")
    try:
        sealed = json.loads(data[:wire.FILE_LIMIT + 1]) if len(data) <= wire.FILE_LIMIT else None
    except ValueError:
        sealed = None
    if not isinstance(sealed, dict) or sealed.get("app") != wire.FILE_APP:
        raise Refused("not a queue file")
    link = next((l for l in links if l["keys"].id == sealed.get("id")), None)
    if not link:
        raise Refused("from a phone that isn't linked")
    opened = link["keys"].open(wire.IN_A_FILE, sealed, answers="file")
    rows = opened.get("items")
    if not isinstance(rows, list):
        raise Refused("unreadable")
    _named(link, opened.get("name"))
    new = inbox.collect({"items": rows}, phone=link["keys"].id)
    if new:
        _keep_looking()
    return {"new": new, "already": len(rows) - new}


def decide(account: str, decisions: list[tuple[str, bool, Optional[str]]]) -> dict:
    """(id, add it?, another category). The answers go to the phone soon:
    the session stays on, and calls it now."""
    result = inbox.decide(account, decisions)
    _keep_looking()
    _wake.set()
    return result
