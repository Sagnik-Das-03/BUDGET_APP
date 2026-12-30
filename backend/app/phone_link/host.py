"""The phone's side of the link. Off until someone taps the button: the rest of
the time it doesn't listen for a desktop and refuses one that calls. Once
linked, it answers only that desktop, even while it's on."""
import json
import logging
import secrets
import socket
import threading
import time
from typing import Callable, Optional

from app.core import paths
from app.phone_link import errors, noise, queue, wire, words
from app.phone_link.wire import Keys, Refused

logger = logging.getLogger("budget_tracker.phone_link")

ACTIVE_SECONDS = 300
STAY_SECONDS = 60  # after the last word from the desktop
NEARBY_SECONDS = 20  # the desktop calls every few seconds

_PLAIN = paths.PHONE_LINK_HOST


class PlainStore:
    """For running the phone's server on a computer. The phone itself keeps
    the key in its keystore (android/.../server.py)."""

    load = staticmethod(lambda: _PLAIN.read_text("utf-8") if _PLAIN.exists() else None)

    @staticmethod
    def save(text: str) -> None:
        _PLAIN.parent.mkdir(parents=True, exist_ok=True)  # a new home has no keys folder yet
        _PLAIN.write_text(text, "utf-8")

    clear = staticmethod(lambda: _PLAIN.unlink(missing_ok=True))


_lock = threading.RLock()
_store = PlainStore
_name: Callable[[], str] = socket.gethostname
_link: Optional[dict] = None  # {"keys", "name", "noise"}
_loaded = False
_active_until = 0.0
_switched_on = threading.Event()
_pairing: Optional[dict] = None
_last_contact = 0.0
_saved_contact = 0.0  # the last contact kept with the link, so it outlives a restart
SAVE_CONTACT_EVERY = 3600
_on_wifi = True
_readers = None
NO_READERS = {"registry": None, "profiles": {}}
# Noise handshakes waiting for their one message: id -> {"keys", "session", "until"}
_handshakes: dict[str, dict] = {}
HANDSHAKE_SECONDS = 15
MAX_HANDSHAKES = 8


def setup(store=None, name: Optional[Callable[[], str]] = None, readers=None) -> None:
    """`readers`: where the reader keys the desktop sends go - take(dict)
    keeps them, hash() says which are held (viewers.py on the phone)."""
    global _store, _name, _readers
    _store, _name, _readers = store or _store, name or _name, readers or _readers


def _current() -> Optional[dict]:
    """Call with _lock held."""
    global _link, _loaded, _saved_contact
    if not _loaded:
        _loaded = True
        try:
            text = _store.load()
            if text:
                saved = json.loads(text)
                _link = {"keys": Keys(bytes.fromhex(saved["root"])), "name": saved["name"],
                         "noise": bool(saved.get("noise"))}
                _saved_contact = float(saved.get("last_contact") or 0)
        except Exception:
            logger.exception("The stored link can't be read - the desktop has to be linked again")
    return _link


def _save_link(link: dict, last_contact: float = 0.0) -> None:
    """`noise`: the desktop speaks Noise to this link, so nothing else is taken
    for it from then on."""
    saved = {"root": link["keys"].root.hex(), "name": link["name"], "noise": bool(link.get("noise"))}
    if last_contact:
        saved["last_contact"] = round(last_contact)
    _store.save(json.dumps(saved))


def _open_pairing() -> Optional[dict]:
    global _pairing
    if _pairing and time.time() > _pairing["until"]:
        _pairing = None
    return _pairing


# ---------- for the phone's own screen ----------

def set_on_wifi(on: bool) -> None:
    """Without it no desktop can reach this phone, so it doesn't look either."""
    global _on_wifi
    _on_wifi = on
    if not on:
        switch_off()


def switch_on() -> None:
    """The button. Finds the linked desktop, or lets a new one link if there
    is none."""
    global _active_until
    if not _on_wifi:
        raise ValueError("Switch on \"Share on Wi-Fi\" in the phone app first.")
    with _lock:
        _active_until = time.time() + ACTIVE_SECONDS
        _switched_on.set()


def switch_off() -> None:
    """Also the answer to "these numbers differ"."""
    global _active_until, _pairing
    with _lock:
        _active_until, _pairing = 0.0, None


def confirm(code: str) -> None:
    """`code` is the one the person was looking at, in case another took its
    place in between."""
    with _lock:
        pairing = _open_pairing()
        if not pairing or not pairing.get("keys") or pairing["keys"].code != code:
            raise ValueError("That took too long. Try linking again.")
        pairing["confirmed"] = True


def link_from_qr(text: str) -> dict:
    """The desktop's QR code, scanned. Linked at once; the desktop waits for
    the person to see the same number on both."""
    global _link, _saved_contact
    secret, name = wire.read_qr(text)
    with _lock:
        if _current():
            raise ValueError("Unlink the desktop first.")
        keys = wire.qr_keys(secret)
        _link, _saved_contact = {"keys": keys, "name": name, "noise": False}, 0.0
        _save_link(_link)
    return {"desktop": name, "code": keys.code}


def link_from_qr_json(text: str) -> str:
    try:
        return json.dumps(link_from_qr(text))
    except Refused:
        raise ValueError("That isn't a Budget Tracker link code. On the desktop open Account settings, press Link with a QR code under Phone, and scan that.") from None


def unlink() -> None:
    global _link, _last_contact, _saved_contact
    with _lock:
        _current()
        _store.clear()
        _link, _last_contact, _saved_contact = None, 0.0, 0.0
        _handshakes.clear()
        if _readers:
            _readers.take(NO_READERS)  # they came from that desktop
        words.forget()
        switch_off()


def _forget_if_unlinked(link: Optional[dict]) -> None:
    """Not linked, yet holding a profile list and reader keys (kept from a
    link that ended without this phone hearing): they came from a desktop
    this phone no longer has, so they go, and with them its profiles."""
    if link is None and _readers and _readers.hash() != wire.readers_hash(NO_READERS):
        logger.info("Not linked: dropping the profile list and reader keys of the last link")
        _readers.take(NO_READERS)


def status() -> dict:
    with _lock:
        link, pairing, now = _current(), _open_pairing(), time.time()
        _forget_if_unlinked(link)
        keys = pairing.get("keys") if pairing else None
        return {
            "desktop": link["name"] if link else "", "nearby": bool(link) and now - _last_contact < NEARBY_SECONDS,
            "last_contact": round(max(_last_contact, _saved_contact)) if link else 0,
            "seconds_left": max(0, round(_active_until - now)),
            "code": keys.code if keys else "", "code_from": pairing["name"] if keys else "",
            "confirmed": bool(pairing and pairing["confirmed"]),
        }


def status_json() -> str:
    return json.dumps(status())


def queue_file(account: str) -> bytes:
    """The queue sealed for the linked desktop, to send another way when the
    Wi-Fi keeps the two apart. Nobody else can read or change it."""
    from app.phone_link.entry import already_there
    with _lock:
        link = _current()
    if not link:
        raise LookupError("Link a desktop in the phone app first: only that desktop can open the file.")
    items = queue.file_out(account, already_there)
    if not items:
        raise ValueError("There's nothing to send.")
    message = {"items": items, "made_at": time.time(), "name": wire.clean_name(_name())}
    sealed = link["keys"].seal(wire.IN_A_FILE, message, answers="file")
    return json.dumps({"app": wire.FILE_APP, **sealed}).encode()


# ---------- for the desktop ----------

def handle(message: dict) -> dict:
    with _lock:
        if time.time() >= _active_until:
            raise Refused("switched off")
        if message.get("step") == "hello":
            return _hello(message)
        if message.get("step") == "reveal":
            return _reveal(message)
        if message.get("step") == "noise":
            return _noise_start(message)
        if message.get("step") == "noise data":
            return _noise_data(message)
        return _sealed(message)


def _hello(message: dict) -> dict:
    global _pairing
    current = _open_pairing()
    if _current() or (current and current.get("keys")):
        raise Refused("not linking now")
    if not isinstance(message.get("commitment"), str):
        raise Refused("unreadable")
    private, public = wire.crypto.new_key()
    _pairing = {"private": private, "mine": (bytes(public), secrets.token_bytes(16)),
                "commitment": message["commitment"], "confirmed": False, "until": time.time() + 20}
    return {"public": wire.b64(_pairing["mine"][0]), "nonce": wire.b64(_pairing["mine"][1]),
            "name": wire.clean_name(_name())}


def _reveal(message: dict) -> dict:
    global _pairing
    pairing = _open_pairing()
    if not pairing or pairing.get("keys"):
        raise Refused("not linking now")
    public, nonce = wire.unb64(message.get("public")), wire.unb64(message.get("nonce"))
    if not wire.same(pairing["commitment"], wire.commitment(public, nonce)):
        _pairing = None
        raise Refused("the keys were swapped on the way")
    pairing["keys"] = wire.agree(pairing.pop("private"), public, (public, nonce), pairing["mine"])
    pairing.update(name=wire.clean_name(message.get("name")), until=time.time() + wire.CODE_SECONDS)
    return {"ok": True}


def _keys_for(link_id) -> Keys:
    """The linked desktop's keys, or those of the one being linked."""
    link, pairing = _current(), _open_pairing()
    if link and link_id == link["keys"].id:
        return link["keys"]
    if pairing and pairing.get("keys") and link_id == pairing["keys"].id:
        return pairing["keys"]
    raise Refused("not linked")


def _noise_start(message: dict) -> dict:
    """-> psk, e from the desktop; <- e, ee back. The session waits a few
    seconds for the one message it carries."""
    keys = _keys_for(message.get("id"))
    _, answer, session = noise.respond(keys.noise_psk, keys.noise_prologue, wire.unb64(message.get("m")))
    now = time.time()
    for old in [k for k, h in _handshakes.items() if h["until"] < now]:
        del _handshakes[old]
    while len(_handshakes) >= MAX_HANDSHAKES:
        del _handshakes[next(iter(_handshakes))]  # the oldest
    handshake = secrets.token_hex(16)
    _handshakes[handshake] = {"keys": keys, "session": session, "until": now + HANDSHAKE_SECONDS}
    return {"s": handshake, "m": wire.b64(answer)}


def _noise_data(message: dict) -> dict:
    """The desktop's message in that session, and the answer in it: one each,
    so neither can be sent again."""
    waiting = _handshakes.pop(message.get("s"), None) if isinstance(message.get("s"), str) else None
    if not waiting or waiting["until"] < time.time():
        raise Refused("no such handshake")
    keys, session = waiting["keys"], waiting["session"]
    if _keys_for(keys.id) is not keys:
        raise Refused("not linked")  # unlinked or linked again meanwhile
    try:
        request = json.loads(session.receive(wire.unb64(message.get("c"))))
    except ValueError:
        raise Refused("unreadable") from None
    if not isinstance(request, dict):
        raise Refused("unreadable")
    answer = _answer(keys, request, by_noise=True)
    return {"c": wire.b64(session.send(json.dumps(answer).encode()))}


def _sealed(message: dict) -> dict:
    """The way before Noise, for a desktop that doesn't speak it yet. Once
    one does, its link takes nothing else: no going back to the old way."""
    keys = _keys_for(message.get("id"))
    link = _current()
    if link and keys is link["keys"] and link.get("noise"):
        raise Refused("this link uses Noise")
    request = keys.open(wire.TO_PHONE, message)
    return keys.seal(wire.TO_DESKTOP, _answer(keys, request), answers=message["n"])


def _answer(keys: Keys, request: dict, by_noise: bool = False) -> dict:
    global _link, _pairing, _saved_contact
    link, pairing = _current(), _open_pairing()
    linked = bool(link) and keys is link["keys"]
    if request.get("op") == "unlink":
        if linked:
            unlink()
        else:
            _pairing = None
        return {}
    if linked:
        if by_noise and not link.get("noise"):
            link["noise"] = True  # from now on only Noise
            _save_link(link, _saved_contact)
        return _exchange(request)
    if not pairing or pairing.get("keys") is not keys:
        raise Refused("not linked")
    if not pairing["confirmed"]:
        return {"wait": True}
    # Saved before it is used: a link that can't be kept isn't one.
    new = {"keys": keys, "name": pairing["name"], "noise": by_noise}
    _save_link(new)
    _link, _pairing, _saved_contact = new, None, 0.0
    return _exchange(request)


def _exchange(request: dict) -> dict:
    global _last_contact, _active_until, _saved_contact
    _last_contact = time.time()
    _active_until = max(_active_until, _last_contact + STAY_SECONDS)
    if _link and _last_contact - _saved_contact > SAVE_CONTACT_EVERY:  # not on every exchange
        _save_link(_link, _last_contact)
        _saved_contact = _last_contact
    answers = request.get("answers")
    if _readers and isinstance(request.get("readers"), dict):
        _readers.take(request["readers"])
    if "words" in request:
        words.take(request["words"])
    answer = {"name": wire.clean_name(_name()), "items": queue.exchange(answers if isinstance(answers, dict) else {}),
              "words": words.held_hash()}
    if _readers:
        answer["readers"] = _readers.hash()
    answer["errors"] = errors.to_send()
    return answer


def answer_probe(data: bytes, port: int) -> Optional[bytes]:
    packet = wire.read_packet(data)
    if not packet:
        return None
    reply = {"app": wire.APP, "n": packet["n"], "port": port}
    with _lock:
        link = _current()
        if time.time() >= _active_until:
            return None
        if link:
            keys = link["keys"]
            if packet.get("id") != keys.id or not wire.same(packet.get("mac"), keys.mac("where", packet["n"])):
                return None
            reply["mac"] = keys.mac("here", f"{packet['n']}:{port}")
        elif "id" not in packet:
            reply["name"] = wire.clean_name(_name())
        else:
            return None
    return json.dumps(reply).encode()


def answer_probes(stopped: threading.Event, host: str, port: int) -> None:
    """Runs next to the web server, on the same port number. The socket only
    exists while switched on."""
    while not stopped.is_set():
        if not _switched_on.wait(1):
            continue
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.bind((host, port))
                s.settimeout(1)
                while not stopped.is_set() and time.time() < _active_until:
                    try:
                        data, sender = s.recvfrom(1024)
                        reply = answer_probe(data, port)
                        if reply:
                            s.sendto(reply, sender)
                    except (TimeoutError, ConnectionResetError):
                        pass
            with _lock:
                if time.time() >= _active_until:
                    _switched_on.clear()
        except Exception:
            logger.exception("Discovery stopped - trying again")
            stopped.wait(5)
