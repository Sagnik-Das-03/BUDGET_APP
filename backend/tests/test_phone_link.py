"""The phone's queue, end to end: the desktop's code in this process against
the phone's real server in another, over real sockets."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import pytest
from sqlalchemy import select

from app.core import db
from app.money import currency
from app.security import credentials_crypto, keys
from app.api import account_view
from app.llm.rules import key as rule_key
from app.models import AiRule, SyncStatus, Transaction, TransactionType
from app.phone_link import desktop, entry, host, queue, wire, words
from app.phone_link.store import JsonFile
from app.phone_link.wire import Refused
from app.repositories.accounts import AccountRepository
from app.repositories.app_settings import CREDENTIALS_PATH_KEY, SPREADSHEET_ID_KEY, AppSettingRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.sync import profiles, scheduler
from app.security.user_registry import UserRegistry
from tests.android_host import ROOT
from tests.fakes import FakeGoogleSheetsService
from tests.test_android_host import Browser

pytestmark = [pytest.mark.skipif(not (ROOT / "android").is_dir(), reason="no Android project in this checkout"),
              pytest.mark.xdist_group("phone")]  # one worker, one at a time: see pytest.ini

LOCAL = "127.0.0.1"


def coffee(**changes):
    return {"date": "2026-12-01", "description": "Coffee", "amount": 120.5, "transaction_type": "Expense",
            "category": "Food", "account": None, "notes": None, **changes}


class Phone:
    def __init__(self, home: Path):
        with socket.socket() as s:
            s.bind((LOCAL, 0))
            self.port = s.getsockname()[1]
        self.log = open(home / "server.log", "w")
        self.process = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("android_host.py")), str(self.port), str(home)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True)
        self.url = f"http://{LOCAL}:{self.port}"
        for _ in range(300):
            assert self.process.poll() is None, (home / "server.log").read_text()
            try:
                urllib.request.urlopen(self.url + "/health", timeout=1)
                break
            except OSError:
                time.sleep(0.1)

    def tap(self, button: str) -> dict:
        self.process.stdin.write(button + "\n")
        self.process.stdin.flush()
        while not (line := self.process.stdout.readline()).startswith("SCREEN "):
            assert line
        return json.loads(line[7:])

    def browser(self, account="Asha", password="asha-pw"):
        b = Browser(self.url)
        assert b.post("/api/account/login", {"username": account, "password": password})[0] == 200
        return b

    def close(self):
        self.process.kill()
        self.process.wait()
        self.log.close()


@pytest.fixture(scope="module")
def phone(tmp_path_factory):
    p = Phone(tmp_path_factory.mktemp("phone"))
    yield p
    p.close()


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    """A desktop with Asha's two profiles and Ravi's one, in a folder of its own."""
    reg = UserRegistry(tmp_path / "registry.yaml")
    for account in ("Asha", "Ravi"):
        reg.add_account(account, "pw")
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    # One was renamed on the desktop since the phone last read the list.
    for name, sheet, account in (("Asha-HDFC", "s1", "Asha"), ("Asha-SBI-new", "s2", "Asha"), ("Ravi", "s3", "Ravi")):
        db.create_empty_db(f"{name}.db")
        with db.session_for(f"{name}.db") as s:
            CategoryRepository(s).ensure_defaults()
            AccountRepository(s).ensure_default()
            s.commit()
        reg.add_user(name, f"{name}.db")
        reg.set_tenant_account(name, account)
        reg.set_spreadsheet_id(name, sheet)
    reg.set_active("Ravi")
    for module in (desktop, scheduler, account_view, profiles, keys):
        monkeypatch.setattr(module, "registry", reg)
    monkeypatch.setattr(credentials_crypto, "CREDENTIALS_DIR", tmp_path / "credentials")
    for name in ("_phone_readers", "_phone_has", "_phone_words"):
        monkeypatch.setattr(desktop, name, {})
    monkeypatch.setattr(words, "_file", JsonFile(tmp_path / "phone_words.json", {"profiles": {}}))
    monkeypatch.setattr(credentials_crypto, "_KEY_PATH", tmp_path / "key")
    monkeypatch.setattr(credentials_crypto, "_fernet", None)
    monkeypatch.setattr(desktop, "_LINK_PATH", tmp_path / "link")
    monkeypatch.setattr(desktop, "_inbox_file", JsonFile(tmp_path / "inbox.json", {"items": {}}))
    monkeypatch.setattr(desktop, "sync_soon", list)
    monkeypatch.setattr(profiles, "_file", JsonFile(tmp_path / "due.json", {"due": []}))
    monkeypatch.setattr(profiles, "_state", {})
    monkeypatch.setattr(desktop, "CALL_EVERY", 0.1)
    monkeypatch.setattr(desktop, "_own_addresses", lambda: [LOCAL])
    yield reg
    # Before the files below are the real ones again.
    desktop.stop_session()
    for thread in threading.enumerate():
        if thread.name in ("phone-session", "profile-sync"):
            thread.join(15)
            assert not thread.is_alive()
    for name, value in (("_pairing", None), ("_nearby", {})):
        monkeypatch.setattr(desktop, name, value)


def transactions(name: str) -> list[Transaction]:
    with db.session_for(f"{name}.db") as s:
        return list(s.scalars(select(Transaction).order_by(Transaction.id)))


def wait_until(check, seconds=8):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return
        time.sleep(0.05)
    raise AssertionError("never happened")


def link(phone, monkeypatch):
    monkeypatch.setattr(wire, "PORT", phone.port)
    phone.tap("unlink")
    phone.tap("on")
    # Looking again, as a person would: one look listens for 0.8 s, and the
    # phone may answer later than that while the tests run in parallel.
    wait_until(lambda: [p["address"] for p in desktop.look_for_new(LOCAL)] == [LOCAL])
    desktop.start_linking(LOCAL, "Asha")
    shown = phone.tap("status")
    assert shown["code"] == desktop.status()["linking"]["code"] and len(shown["code"]) == 6
    assert desktop.finish_linking() is False  # yes on the desktop alone isn't enough
    assert phone.tap("yes")["confirmed"]
    assert desktop.finish_linking() is True


def test_from_the_phone_to_two_profiles(phone, desk, monkeypatch):
    asha, ravi = phone.browser(), phone.browser("Ravi", "ravi-pw")
    for profile, t in (("Asha-HDFC", coffee()), ("Asha-SBI", coffee(description="Bonus", transaction_type="Income")),
                       ("Asha-SBI", coffee(description="Mistake"))):
        assert asha.post("/api/phone_queue", {"profile": profile, "transaction": t})[0] == 200
    assert ravi.post("/api/phone_queue", {"profile": "Ravi", "transaction": coffee(description="Ravi's")})[0] == 200
    # Nobody queues into someone else's profile, or without logging in.
    assert ravi.post("/api/phone_queue", {"profile": "Asha-HDFC", "transaction": coffee()})[0] == 404
    assert Browser(phone.url).post("/api/phone_queue", {"profile": "Ravi", "transaction": coffee()})[0] == 401
    assert [i["description"] for i in ravi.get("/api/phone_queue")[1]["items"]] == ["Ravi's"]

    link(phone, monkeypatch)
    wait_until(lambda: desktop.status()["nearby"])
    assert asha.get("/api/phone_queue")[1]["link"]["nearby"]
    assert desktop.waiting_for("Asha")["items"] == []  # nothing leaves before Send

    asha.post("/api/phone_queue/send")
    ravi.post("/api/phone_queue/send")
    wait_until(lambda: len(desktop.waiting_for("Asha")["items"]) == 3 and desktop.waiting_for("Ravi")["items"])
    inbox = desktop.waiting_for("Asha")["items"]
    assert {i["profile"] for i in inbox} == {"Asha-HDFC", "Asha-SBI-new"}
    assert not transactions("Asha-HDFC")  # and nothing is added before a yes
    item = asha.get("/api/phone_queue")[1]["items"][0]
    assert item["state"] == "delivered" and asha.post(f"/api/phone_queue/{item['id']}/remove")[0] == 409

    ids = {i["description"]: i["id"] for i in inbox}
    # Ravi can't answer for Asha.
    assert desktop.decide("Ravi", [(ids["Coffee"], True, None)])["added"] == 0
    result = desktop.decide("Asha", [(ids["Coffee"], True, "Travel"), (ids["Bonus"], True, None), (ids["Mistake"], False, None)])
    assert (result["added"], result["declined"], result["problems"]) == (2, 1, [])
    (bought,), (bonus,) = transactions("Asha-HDFC"), transactions("Asha-SBI-new")
    assert bought.amount == 120.5 and bought.sync_status == SyncStatus.pending and bought.phone_queue_id == ids["Coffee"]
    assert bonus.description == "Bonus" and bonus.transaction_type.value == "Income"
    assert not transactions("Ravi") and len(desktop.waiting_for("Ravi")["items"]) == 1

    wait_until(lambda: {i["state"] for i in asha.get("/api/phone_queue")[1]["items"]} == {"added", "declined"})
    wait_until(lambda: list(desktop._inbox_file.read()["items"]) == [desktop.waiting_for("Ravi")["items"][0]["id"]])
    assert desktop.decide("Asha", [(ids["Coffee"], True, None)])["added"] == 0
    assert len(transactions("Asha-HDFC")) == 1


def test_off_means_off(phone, desk, monkeypatch):
    link(phone, monkeypatch)
    wait_until(lambda: desktop.status()["nearby"])
    desktop.stop_session()
    sent = []
    monkeypatch.setattr(desktop, "_post", lambda *a: sent.append(a))
    monkeypatch.setattr(desktop, "_look", lambda *a, **k: sent.append(a) or {})
    time.sleep(0.5)
    sent.clear()  # a call that was already on its way
    time.sleep(0.5)
    assert not sent and not desktop.status()["looking"]


def test_a_switched_off_phone_is_silent(phone, desk, monkeypatch):
    link(phone, monkeypatch)
    desktop.stop_session()
    keys = desktop._read_link()["keys"]
    assert desktop._look(keys, LOCAL)
    phone.tap("off")
    time.sleep(1.2)
    assert not desktop._look(keys, LOCAL) and not desktop.look_for_new(LOCAL)
    with pytest.raises(Refused):
        desktop._say(desktop._read_link(), {"op": "exchange"})
    phone.tap("on")
    time.sleep(1.2)
    assert desktop._look(keys, LOCAL)
    assert not desktop.look_for_new(LOCAL)  # linked already: strangers still get nothing


def test_unlinking_on_the_desktop_unlinks_the_phone(phone, desk, monkeypatch):
    link(phone, monkeypatch)
    desktop.unlink()
    assert phone.tap("status")["desktop"] == "" and desktop.status()["phone"] == ""


# ---------- someone else on the Wi-Fi ----------

@pytest.fixture()
def pair(tmp_path, monkeypatch, desk):
    """Both sides in this process, so a test can sit between them."""
    saved = {}

    class Store:
        load = staticmethod(lambda: saved.get("x"))
        save = staticmethod(lambda text: saved.update(x=text))
        clear = staticmethod(saved.clear)

    # All of the phone's state, contact times too: what an earlier test in this
    # process left would change what this one sees (tests share processes).
    for name, value in (("_store", Store), ("_link", None), ("_loaded", False), ("_pairing", None), ("_active_until", 0.0),
                        ("_last_contact", 0.0), ("_saved_contact", 0.0), ("_handshakes", {})):
        monkeypatch.setattr(host, name, value)
    monkeypatch.setattr(queue, "_file", JsonFile(tmp_path / "queue.json", {"items": []}))
    wires: list = []

    def post(_host, _port, message):
        wires.append(message)
        return json.loads(json.dumps(host.handle(json.loads(json.dumps(message)))))

    monkeypatch.setattr(desktop, "_post", post)
    monkeypatch.setattr(desktop, "start_session", lambda: None)
    monkeypatch.setattr(desktop, "_nearby", {LOCAL: {"name": "Phone", "port": 1}})
    host.switch_on()
    return wires


def linked(pair):
    desktop.start_linking(LOCAL, "Asha")
    host.confirm(host.status()["code"])
    assert desktop.finish_linking()
    return desktop._read_link()


def exchange():
    """Twice: the first answer says what the phone takes."""
    for _ in range(2):
        desktop._call(desktop._read_link())


def test_nothing_readable_crosses_the_wifi(pair):
    to = linked(pair)
    queue.add("Asha", "Asha-HDFC", "s1", coffee(description="Secret gift"))
    queue.send("Asha")
    desktop._call(to)
    assert desktop.waiting_for("Asha")["items"]
    # Noise from the first message after hello and reveal: a handshake, then one message in it.
    assert all(set(m) in ({"step", "id", "m"}, {"step", "s", "c"}) for m in pair[2:])
    assert "Secret" not in json.dumps(pair) and to["keys"].root.hex() not in json.dumps(pair)
    assert b"root" not in desktop._LINK_PATH.read_bytes()


def _key(email: str) -> str:
    return json.dumps({"type": "service_account", "project_id": "p", "private_key": "made-up", "client_email": email})


class PhoneReaders:
    """The phone's side of the keys (viewers.Readers there), kept in memory."""

    def __init__(self):
        self.held, self.takes = {"registry": None, "profiles": {}}, []  # as viewers.py starts

    def take(self, readers):
        self.takes.append(readers)
        self.held.clear()
        self.held.update(readers)

    def hash(self):
        return wire.readers_hash(self.held)


def _with_keys():
    """Asha-HDFC and Ravi each with a reader and a writer."""
    for name in ("Asha-HDFC", "Ravi"):
        with db.session_for(f"{name}.db") as s:
            settings = AppSettingRepository(s)
            settings.set(keys.READER_PATH_KEY, keys.save(f"{name}.reader", _key(f"{name.lower()}-reader@example.invalid")))
            settings.set(CREDENTIALS_PATH_KEY, keys.save(name, _key(f"{name.lower()}-writer@example.invalid")))
            s.commit()


def test_the_phone_gets_its_accounts_profiles_and_readers_only(pair, monkeypatch):
    """Linked by Asha: her profiles and reader keys reach the phone, inside the
    link's encryption, once; nothing of Ravi's, no writer key, and unlinking
    drops them."""
    phone = PhoneReaders()
    monkeypatch.setattr(host, "_readers", phone)
    _with_keys()

    linked(pair)
    exchange()
    assert phone.held["profiles"] == {"Asha-HDFC": _key("asha-hdfc-reader@example.invalid")}
    assert [p["username"] for p in phone.held["registry"]["profiles"]] == ["Asha-HDFC", "Asha-SBI-new"]
    assert [a["username"] for a in phone.held["registry"]["accounts"]] == ["Asha"]
    assert set(phone.held) == {"registry", "profiles"}
    assert "Ravi" not in json.dumps(phone.held) and "writer" not in json.dumps(phone.held)
    assert "reader@" not in json.dumps(pair) and "Asha-SBI-new" not in json.dumps(pair)  # sealed on the way
    exchange()
    assert len(phone.takes) == 1  # the phone holds them already
    assert {k: v for k, v in desktop.phone_view("Asha").items() if k != "phones"} == {"on_phone": True, "not_on_phone": []}
    assert {k: v for k, v in desktop.phone_view("Ravi").items() if k != "phones"} == {"on_phone": False, "not_on_phone": []}

    # A trashed account's profiles and password don't go to the phone.
    keys.registry.soft_delete_account("Asha")
    assert keys.for_phone(["Asha"]) == {"profiles": {}, "registry": {"accounts": [], "profiles": []}}
    keys.registry.restore_account("Asha")

    host.unlink()
    assert phone.held == {"registry": None, "profiles": {}}


def test_each_account_puts_itself_on_the_phone(pair, monkeypatch):
    phone = PhoneReaders()
    monkeypatch.setattr(host, "_readers", phone)
    _with_keys()
    linked(pair)
    exchange()

    desktop.add_account("Ravi")
    desktop._call(desktop._read_link())
    assert [a["username"] for a in phone.held["registry"]["accounts"]] == ["Asha", "Ravi"]
    assert set(phone.held["profiles"]) == {"Asha-HDFC", "Ravi"}

    # A new profile waits for the next exchange, and its account is told.
    new = "Ravi-SBI"
    db.create_empty_db(f"{new}.db")
    keys.registry.add_user(new, f"{new}.db")
    keys.registry.set_tenant_account(new, "Ravi")
    keys.registry.set_spreadsheet_id(new, "s4")
    assert desktop.phone_view("Ravi")["not_on_phone"] == [new]
    assert desktop.phone_view("Asha")["not_on_phone"] == []
    desktop._call(desktop._read_link())
    assert desktop.phone_view("Ravi")["not_on_phone"] == []

    desktop.remove_account("Ravi")
    desktop._call(desktop._read_link())
    assert "Ravi" not in json.dumps(phone.held)
    assert desktop.phone_view("Ravi")["on_phone"] is False


def test_a_link_from_before_accounts_sends_nothing_new(pair, monkeypatch):
    """A link made before it recorded its account: the phone keeps what it
    has until an account adds itself, rather than getting everyone's."""
    phone = PhoneReaders()
    monkeypatch.setattr(host, "_readers", phone)
    _with_keys()
    to = linked(pair)
    desktop._write_link({**to, "accounts": []})
    exchange()
    assert phone.takes == []
    assert desktop.phone_view("Asha")["on_phone"] is False
    desktop.add_account("Asha")
    desktop._call(desktop._read_link())
    assert set(phone.held["profiles"]) == {"Asha-HDFC"}


def test_account_keys_reach_every_profile_of_that_account_at_once(desk, monkeypatch):
    """Set once for the account: each of its profiles uses it in place of its
    own, a replacement reaches all of them, a profile added later gets it,
    and nothing reaches another account."""
    from fastapi import HTTPException

    from app.api import sync as sync_api
    monkeypatch.setattr(sync_api, "registry", desk)

    def key(name, setting=CREDENTIALS_PATH_KEY):
        with db.session_for(f"{name}.db") as s:
            return keys.email(AppSettingRepository(s).get(setting))

    with db.session_for("Asha-HDFC.db") as s:  # its own key before
        AppSettingRepository(s).set(CREDENTIALS_PATH_KEY, keys.save("Asha-HDFC", _key("own@example.invalid")))
        s.commit()
    assert keys.set_account_key("Asha", "writer", _key("asha-writer@example.invalid")) == ["Asha-HDFC", "Asha-SBI-new"]
    assert key("Asha-HDFC") == key("Asha-SBI-new") == "asha-writer@example.invalid"  # the account's wins
    assert key("Ravi") is None
    assert keys.set_account_key("Asha", "writer", _key("new-writer@example.invalid")) == []  # same file...
    assert key("Asha-HDFC") == key("Asha-SBI-new") == "new-writer@example.invalid"  # ...so all of them at once

    keys.set_account_key("Asha", "reader", _key("asha-reader@example.invalid"))
    assert set(keys.for_phone(["Asha"])["profiles"]) == {"Asha-HDFC", "Asha-SBI-new"}

    # A profile added to the account later.
    db.create_empty_db("Asha-Card.db")
    desk.add_user("Asha-Card", "Asha-Card.db")
    desk.set_tenant_account("Asha-Card", "Asha")
    assert keys.apply_account_keys("Asha") == ["Asha-Card"]
    assert key("Asha-Card") == "new-writer@example.invalid" and key("Asha-Card", keys.READER_PATH_KEY) == "asha-reader@example.invalid"

    # Changed under Account keys only, not one profile at a time.
    with pytest.raises(HTTPException) as refused:
        sync_api._not_the_accounts("Asha-HDFC", "writer")
    assert refused.value.status_code == 409
    sync_api._not_the_accounts("Ravi", "writer")  # no account key: its own is fine

    # Renamed account: the keys follow.
    desk.rename_account("Asha", "Asha2")
    keys.rename_account_keys("Asha", "Asha2")
    assert keys.account_key("Asha", "writer") is None and key("Asha-HDFC") == "new-writer@example.invalid"
    assert keys.account_key("Asha2", "writer")

    # Taken away: its profiles have no writer, their old own key isn't brought back.
    assert sorted(keys.clear_account_key("Asha2", "writer")) == ["Asha-Card", "Asha-HDFC", "Asha-SBI-new"]
    assert key("Asha-HDFC") is None and keys.account_key("Asha2", "writer") is None
    assert key("Asha-HDFC", keys.READER_PATH_KEY) == "asha-reader@example.invalid"


def test_no_key_stands_in_for_another(desk, monkeypatch):
    """There is no default key: a profile without its own writer doesn't
    sync, whatever else is stored."""
    monkeypatch.setattr(scheduler, "GoogleSheetsService", lambda path: path)
    with db.session_for("Asha-HDFC.db") as s:
        AppSettingRepository(s).set(CREDENTIALS_PATH_KEY, keys.save("Asha-HDFC", _key("asha-writer@example.invalid")))
        s.commit()
    ravi = desk.get_user("Ravi")
    assert profiles.status([ravi])[0]["state"] == "not_configured"
    assert scheduler.sync_profile("Ravi") is None


def test_a_key_swapped_on_the_way_is_caught(pair, monkeypatch):
    honest = desktop._post
    private, public = wire.crypto.new_key()

    def in_between(h, p, message):
        if message.get("step") == "reveal":
            message = {**message, "public": wire.b64(public)}
        return honest(h, p, message)

    monkeypatch.setattr(desktop, "_post", in_between)
    with pytest.raises(Refused):
        desktop.start_linking(LOCAL, "Asha")
    assert host.status()["code"] == ""


def test_someone_in_between_shows_two_different_numbers(pair, monkeypatch):
    honest = desktop._post
    private, public = wire.crypto.new_key()
    nonce = b"x" * 16

    def in_between(h, p, message):
        if message.get("step") == "hello":
            honest(h, p, {"step": "hello", "commitment": wire.commitment(public, nonce)})
            return {"public": wire.b64(public), "nonce": wire.b64(nonce), "name": "Phone"}
        return honest(h, p, {"step": "reveal", "public": wire.b64(public), "nonce": wire.b64(nonce), "name": "Desktop"})

    monkeypatch.setattr(desktop, "_post", in_between)
    desktop.start_linking(LOCAL, "Asha")
    assert desktop.status()["linking"]["code"] != host.status()["code"]


def linked_the_old_way(pair, monkeypatch):
    """A phone app from before Noise: it refuses the handshake."""
    def old_app(message):
        raise Refused("unreadable")
    monkeypatch.setattr(host, "_noise_start", old_app)
    return linked(pair)


REAL_NOISE_START = host._noise_start


def test_altered_replayed_or_foreign_messages_are_refused(pair, monkeypatch):
    """The old way, for a phone app from before Noise."""
    to = linked_the_old_way(pair, monkeypatch)
    assert not to.get("noise")
    sealed = to["keys"].seal(wire.TO_PHONE, {"op": "exchange"})
    answer = host.handle(sealed)
    # An answer is only good for its own question, and not as a question.
    with pytest.raises(Refused):
        to["keys"].open(wire.TO_DESKTOP, answer, answers="another")
    with pytest.raises(Refused):
        host.handle(answer)
    for broken in ({**sealed, "c": sealed["c"][:-6] + "AAAAA="}, {**sealed, "n": wire.b64(b"0" * 12)}, {**sealed, "id": "0" * 16},
                   {"id": sealed["id"]}, {}, {**sealed, "c": 5}, wire.Keys(b"0" * 32).seal(wire.TO_PHONE, {"op": "unlink"})):
        with pytest.raises(Refused):
            host.handle(broken)
    assert host.status()["desktop"]


def test_a_new_link_speaks_noise_on_both_sides(pair):
    to = linked(pair)
    assert to["noise"] and host._current()["noise"]
    assert json.loads(host._store.load())["noise"]


def test_noise_messages_altered_replayed_or_foreign_are_refused(pair):
    keys = linked(pair)["keys"]
    handshake = desktop.noise.Initiator(keys.noise_psk, keys.noise_prologue)
    reply = host.handle({"step": "noise", "id": keys.id, "m": wire.b64(handshake.first())})
    _, session = handshake.second(wire.unb64(reply["m"]))
    sent = {"step": "noise data", "s": reply["s"], "c": wire.b64(session.send(b'{"op": "exchange"}'))}
    assert set(json.loads(session.receive(wire.unb64(host.handle(sent)["c"])))) >= {"name", "items"}
    with pytest.raises(Refused):
        host.handle(sent)  # the same again: that handshake is used up
    stranger = desktop.noise.Initiator(wire.Keys(b"0" * 32).noise_psk, keys.noise_prologue)
    for broken in ({"step": "noise", "id": keys.id, "m": wire.b64(stranger.first())},
                   {"step": "noise", "id": keys.id, "m": "AAAA"}, {"step": "noise", "id": keys.id},
                   {"step": "noise", "id": "0" * 16, "m": wire.b64(b"x" * 48)},
                   {"step": "noise data", "s": "nope", "c": "AAAA"}, {"step": "noise data", "s": 5}):
        with pytest.raises(Refused):
            host.handle(broken)
    handshake = desktop.noise.Initiator(keys.noise_psk, keys.noise_prologue)
    reply = host.handle({"step": "noise", "id": keys.id, "m": wire.b64(handshake.first())})
    _, session = handshake.second(wire.unb64(reply["m"]))
    good = wire.unb64(wire.b64(session.send(b'{"op": "unlink"}')))
    with pytest.raises(Refused):
        host.handle({"step": "noise data", "s": reply["s"], "c": wire.b64(good[:-1] + bytes([good[-1] ^ 1]))})
    # A link that speaks Noise takes nothing the old way, not even an unlink.
    with pytest.raises(Refused):
        host.handle(keys.seal(wire.TO_PHONE, {"op": "unlink"}))
    assert host.status()["desktop"]


def test_a_handshake_waits_only_a_few_seconds(pair, monkeypatch):
    keys = linked(pair)["keys"]
    handshake = desktop.noise.Initiator(keys.noise_psk, keys.noise_prologue)
    reply = host.handle({"step": "noise", "id": keys.id, "m": wire.b64(handshake.first())})
    _, session = handshake.second(wire.unb64(reply["m"]))
    later = time.time() + host.HANDSHAKE_SECONDS + 1
    monkeypatch.setattr(host.time, "time", lambda: later)
    host._active_until = later + 60
    with pytest.raises(Refused):
        host.handle({"step": "noise data", "s": reply["s"], "c": wire.b64(session.send(b'{"op": "exchange"}'))})
    for _ in range(host.MAX_HANDSHAKES + 3):
        host.handle({"step": "noise", "id": keys.id,
                     "m": wire.b64(desktop.noise.Initiator(keys.noise_psk, keys.noise_prologue).first())})
    assert len(host._handshakes) == host.MAX_HANDSHAKES


def test_an_old_phone_app_moves_to_noise_by_itself(pair, monkeypatch):
    """Linked before Noise: the old way until the phone's app speaks Noise,
    then only Noise, on both sides."""
    to = linked_the_old_way(pair, monkeypatch)
    assert not desktop._read_link()["noise"] and not host._current()["noise"]
    exchange()
    assert not desktop._read_link()["noise"]
    monkeypatch.setattr(host, "_noise_start", REAL_NOISE_START)  # the phone's app is updated
    desktop._call(desktop._read_link())
    assert desktop._read_link()["noise"] and host._current()["noise"]
    assert json.loads(host._store.load())["noise"]
    with pytest.raises(Refused):
        host.handle(to["keys"].seal(wire.TO_PHONE, {"op": "exchange"}))


def test_no_going_back_to_the_old_way(pair, monkeypatch):
    """Someone on the Wi-Fi blocking the handshake gets no old-way message."""
    linked(pair)
    def blocked(message):
        raise Refused("unreadable")
    monkeypatch.setattr(host, "_noise_start", blocked)
    before = len(pair)
    with pytest.raises(Refused):
        desktop._say(desktop._read_link(), {"op": "exchange"})
    assert [m.get("step") for m in pair[before:]] == ["noise"]


def test_a_linked_phone_links_nobody_else(pair):
    linked(pair)
    with pytest.raises(Refused):
        desktop.start_linking(LOCAL, "Asha")


def test_probes_from_strangers(pair):
    _, stranger = wire.probe()
    assert b"name" in host.answer_probe(stranger, 1)  # linking: be found
    to = linked(pair)
    _, known = wire.probe(to["keys"])
    _, guess = wire.probe(wire.Keys(b"0" * 32))
    assert host.answer_probe(known, 1) and not host.answer_probe(stranger, 1) and not host.answer_probe(guess, 1)
    for junk in (b"", b"[]", b"\xff", b'{"app": "x"}', json.dumps({"app": wire.APP}).encode()):
        assert host.answer_probe(junk, 1) is None
    host.switch_off()
    assert host.answer_probe(known, 1) is None


@pytest.mark.parametrize("address", ["8.8.8.8", "example.com", "192.168.0.1/x", "0.0.0.0", "::1"])
def test_only_home_addresses(address):
    with pytest.raises(ValueError):
        desktop.look_for_new(address)


def test_what_the_phone_sends_is_checked_again(pair):
    rows = [{"id": f"{n:032d}", "account": "Asha", "profile": "Asha-HDFC", "spreadsheet_id": "s1", "transaction": t}
            for n, t in enumerate([coffee(amount=-5), coffee(amount=float("inf")), coffee(category=" "), coffee(date="x"), None, coffee()])]
    desktop._collect({"items": rows + [{"id": "../../x"}]})
    assert [i["id"] for i in desktop.waiting_for("Asha")["items"]] == [f"{5:032d}"]
    assert len(desktop._unsent_answers("any phone")) == 5


def test_a_probable_duplicate_is_pointed_out(pair):
    def there(day, **changes):
        fields = coffee(**changes)
        with db.session_for("Asha-HDFC.db") as s:
            TransactionRepository(s).create(
                date=date(2026, 12, day), description=fields["description"], amount=fields["amount"],
                transaction_type=TransactionType(fields["transaction_type"]),
                category=CategoryRepository(s).add("Food"), account=AccountRepository(s).resolve(None), notes=None)
            s.commit()

    there(3, description="UPI CAFE")  # the bank booked it two days later
    there(4, amount=50)  # three days
    there(1, amount=60, transaction_type="Income")
    for n, (profile, sheet, t) in enumerate([
        ("Asha-HDFC", "s1", coffee()), ("Asha-HDFC", "s1", coffee(amount=50)), ("Asha-HDFC", "s1", coffee(amount=60)),
        ("Asha-SBI-new", "s2", coffee()), ("Gone", "", coffee()),
    ]):
        desktop._collect({"items": [{"id": f"{n:032d}", "account": "Asha", "profile": profile, "spreadsheet_id": sheet, "transaction": t}]})
    items = desktop.waiting_for("Asha")["items"]
    assert [i["duplicate"] for i in items] == [{"date": "2026-12-03", "description": "UPI CAFE"}, None, None, None, None]
    assert desktop.decide("Asha", [(items[0]["id"], True, None)])["added"] == 1  # a warning, not a refusal


def test_the_phone_remembers_categories(phone):
    asha = phone.browser()

    def category(description, **changes):
        query = urlencode({"profile": "Asha-HDFC", "description": description, **changes})
        return asha.get(f"/api/phone_queue/category?{query}")

    assert category("metro card 1 (06/10/26)") == (200, {"category": "Travel"})
    assert category("Mutual fund") == (200, {"category": "SIP"})  # known as "Mutual fund 1"
    assert category("Metro card 1", transaction_type="Income") == (200, {"category": ""})
    assert category("Metr") == category("%%%") == (200, {"category": ""})
    assert category("Metro card", profile="Ravi")[0] == 404
    assert Browser(phone.url).get("/api/phone_queue/category?profile=Ravi&description=Metro")[0] == 401


def test_quick_add_lands_in_the_same_queue(phone):
    def quick(profile="Asha-SBI", **changes):
        return phone.tap("quick " + json.dumps({"account": "Asha", "profile": profile, "transaction": coffee(**changes)}))

    done = quick(description="Quick tea")
    assert done["error"] == "" and [p["name"] for p in done["profiles"]] == ["Asha-HDFC", "Asha-SBI"]
    assert [p["currency"]["symbol"] for p in done["profiles"]] == ["$", "₹"]
    first = phone.browser().get("/api/phone_queue")[1]["items"][0]
    assert (first["description"], first["profile"], first["state"]) == ("Quick tea", "Asha-SBI", "waiting")
    assert quick("Ravi")["error"] == "That isn't one of your profiles."
    assert quick(category=" ")["error"] == "Choose a category."
    assert quick(amount=0)["error"] == quick(description="")["error"] == "Enter an amount and a description."


def test_quick_add_queues_a_transfer(phone):
    def quick(to, profile="Asha-SBI", **changes):
        form = {"account": "Asha", "profile": profile, "to": to, "transaction": coffee(description="To savings", **changes)}
        return phone.tap("quick " + json.dumps(form))

    assert quick("Asha-HDFC", category="", transaction_type="Income")["error"] == ""
    first = phone.browser().get("/api/phone_queue")[1]["items"][0]
    assert (first["description"], first["category"], first["transaction_type"]) == ("To savings", "Transfer", "Expense")
    assert quick("Asha-SBI")["error"] == "Choose another profile to move it to."
    assert quick("Ravi")["error"] == "That isn't one of your profiles."


def test_an_accepted_transfer_makes_both_sides(desk, monkeypatch):
    from app.money import transfers
    from app.models import TransferLink
    monkeypatch.setattr(transfers, "registry", desk)
    move = coffee(description="To savings", category="Transfer", to_profile="Asha-SBI-new")
    for n, (t, profile) in enumerate([(move, "Asha-HDFC"), ({**move, "to_profile": "Ravi"}, "Asha-HDFC"),
                                      ({**move, "transaction_type": "Income"}, "Asha-HDFC")]):
        desktop._collect({"items": [{"id": f"{n:032d}", "account": "Asha", "profile": profile, "spreadsheet_id": "s1", "transaction": t}]})
    items = desktop.waiting_for("Asha")["items"]
    assert [i["to_profile"] for i in items] == ["Asha-SBI-new", "Ravi"]  # money in can't be a transfer out: refused
    done = desktop.decide("Asha", [(i["id"], True, "Food") for i in items])
    assert done["added"] == 1 and done["problems"] == ["To savings: Ravi isn't another profile of your account."]
    (out,), (side,) = transactions("Asha-HDFC"), transactions("Asha-SBI-new")
    assert (out.description, out.amount, out.transaction_type.value) == ("To savings", 120.5, "Expense")
    assert (side.description, side.amount, side.transaction_type.value) == ("Transfer from Asha-HDFC", 120.5, "Income")
    assert transactions("Ravi") == []
    with db.session_for("Asha-HDFC.db") as s:
        link = s.scalar(select(TransferLink))
        assert (link.other_profile, link.other_transaction_id) == ("Asha-SBI-new", side.transaction_id)
        assert s.get(Transaction, out.id).category.is_transfer
def _learned(profile: str, text: str, category: str, right: int = 5, wrong: int = 0) -> None:
    with db.session_for(f"{profile}.db") as s:
        s.add(AiRule(phrase=rule_key(text), text=text, category_id=CategoryRepository(s).get_by_name(category).id,
                     model_right=right, model_wrong=wrong, data_right=0, data_wrong=0, uses=0))
        s.commit()


def test_learned_words_reach_the_phone_for_quick_add(pair, monkeypatch):
    """What Asha's profiles learned goes to the phone once, inside the link,
    and quick add uses it where no past transaction says; nothing of Ravi's,
    no rule too weak to use, and unlinking drops them."""
    _learned("Asha-HDFC", "petrol pump", "Transport")
    _learned("Asha-HDFC", "pump", "Utilities")
    _learned("Asha-HDFC", "salary credit", "Income")
    _learned("Asha-HDFC", "maybe", "Gift", right=0, wrong=5)
    _learned("Ravi", "petrol pump", "Gift")
    takes = []
    monkeypatch.setattr(words, "take", lambda sent, take=words.take: (takes.append(sent), take(sent)))

    linked(pair)
    exchange()
    assert words.held() == {"Asha-HDFC": [["salary credit", "Income"], ["petrol pump", "Transport"], ["pump", "Utilities"]],
                            "Asha-SBI-new": []}
    assert "petrol" not in json.dumps(pair)  # sealed on the way
    exchange()
    assert len(takes) == 1  # the phone holds them already

    monkeypatch.setattr(entry, "registry", desktop.registry)
    usual = lambda text, kind="Expense": entry.usual_category("Asha", "Asha-HDFC", text, kind)  # noqa: E731
    assert usual("HP Petrol Pump 12/03") == "Transport"  # the longest phrase wins
    assert usual("Water pump") == "Utilities"
    assert usual("Salary credit") == ""  # an income category, not for an expense
    assert usual("Salary credit", "Income") == "Income"
    assert usual("maybe later") == entry.usual_category("Asha", "Asha-SBI-new", "petrol pump", "Expense") == ""

    host.unlink()
    assert words.held() == {}


def test_a_phone_app_without_learned_words_isnt_sent_them_again(pair, monkeypatch):
    _learned("Asha-HDFC", "petrol pump", "Transport")
    sent = []
    exchange_before = host._exchange

    def old_app(request):
        sent.append("words" in request)
        answer = exchange_before({k: v for k, v in request.items() if k != "words"})
        answer.pop("words")
        return answer

    monkeypatch.setattr(host, "_exchange", old_app)
    linked(pair)
    exchange()
    exchange()
    assert sent.count(True) == 1 and words.held() == {}  # the first call, from linking, has no accounts yet


def test_what_the_phone_takes_is_checked(pair):
    words.take({"A": [["tea", "Food"], ["x" * 99, "Food"], [1, "Food"], ["a", "b", "c"]], 5: [], "B": "no"})
    assert words.held() == {"A": [["tea", "Food"], ["x" * 80, "Food"]]}
    words.take("nonsense")
    assert words.held() == {}


def test_the_latest_choice_is_remembered_and_a_mixed_one_is_not_guessed(desk):
    with db.session_for("Asha-HDFC.db") as s:
        for day, description, category in ((1, "Swiggy", "Quick"), (2, "Swiggy", "Food"), (3, "Uber home", "Travel"), (4, "Uber eats", "Food")):
            TransactionRepository(s).create(
                date=date(2026, 12, day), description=description, amount=1, transaction_type=TransactionType.expense,
                category=CategoryRepository(s).add(category), account=AccountRepository(s).resolve(None), notes=None)
        s.flush()
        remembered = TransactionRepository(s).remembered_category
        assert (remembered("swiggy", "Expense"), remembered("Uber", "Expense")) == ("Food", None)


# ---------- nothing twice, nothing lost ----------

def test_a_crash_after_saving_adds_nothing_twice(pair):
    queue.add("Asha", "Asha-HDFC", "s1", coffee())
    queue.send("Asha")
    to = linked(pair)
    desktop._call(to)
    before = desktop._inbox_file.read()
    (item,) = desktop.waiting_for("Asha")["items"]
    assert desktop.decide("Asha", [(item["id"], True, None)])["added"] == 1
    desktop._inbox_file.write(before)  # as if it stopped before noting it down
    assert desktop.decide("Asha", [(item["id"], True, None)])["added"] == 1
    assert len(transactions("Asha-HDFC")) == 1


def test_a_lost_reply_is_asked_for_again(pair, monkeypatch):
    queue.add("Asha", "Asha-HDFC", "s1", coffee())
    queue.send("Asha")
    to, honest = linked(pair), desktop._post
    desktop._call(to)
    (item,) = desktop.waiting_for("Asha")["items"]
    desktop.decide("Asha", [(item["id"], False, None)])

    def lost(*a):
        honest(*a)
        raise OSError

    monkeypatch.setattr(desktop, "_look", lambda *a: {})
    monkeypatch.setattr(desktop, "_post", lost)
    with pytest.raises(OSError):
        desktop._call(to)
    assert desktop._unsent_answers(to["keys"].id)
    monkeypatch.setattr(desktop, "_post", honest)
    desktop._call(to)
    assert not desktop._inbox_file.read()["items"] and queue.items_for("Asha")[0]["state"] == "declined"


def test_a_queued_one_can_be_taken_back(pair):
    queue.add("Asha", "Asha-HDFC", "s1", coffee())
    (item,) = queue.items_for("Asha")
    assert not queue.remove("Ravi", item["id"]) and queue.remove("Asha", item["id"]) and not queue.items_for("Asha")


# ---------- a profile that isn't open gets to its Sheet ----------

def test_another_profile_is_synced_with_its_own_sheet(desk, monkeypatch, tmp_path):
    (tmp_path / "own.json").write_text("{}")
    with db.session_for("Asha-HDFC.db") as s:
        settings = AppSettingRepository(s)
        settings.set(SPREADSHEET_ID_KEY, "s1")
        settings.set(CREDENTIALS_PATH_KEY, str(tmp_path / "own.json"))
        s.commit()
    desktop._add({"id": "a" * 32, "transaction": coffee()}, desk.get_user("Asha-HDFC"), None)
    sheet, keys = FakeGoogleSheetsService(), []
    monkeypatch.setattr(scheduler, "GoogleSheetsService", lambda path: keys.append(path) or sheet)
    (before,) = profiles.status([desk.get_user("Asha-HDFC")])
    assert (before["waiting"], before["spreadsheet_id"]) == (1, "s1")
    assert scheduler.sync_profile("Asha-HDFC") is None
    assert keys == [str(tmp_path / "own.json")]
    assert any("Coffee" in row for row in sheet.values["Transactions"])
    assert transactions("Asha-HDFC")[0].sync_status == SyncStatus.synced
    assert scheduler.sync_profile("Gone") is None


def test_a_profile_that_does_not_sync_has_no_sheet_to_open(desk, monkeypatch):
    monkeypatch.setattr(scheduler, "usable_key", lambda own: None)
    with db.session_for("Asha-HDFC.db") as s:
        AppSettingRepository(s).set(SPREADSHEET_ID_KEY, "s1")
        s.commit()
    (row,) = profiles.status([desk.get_user("Asha-HDFC")])
    assert (row["state"], row["spreadsheet_id"]) == ("not_configured", None)


def test_a_failed_sync_stays_due(desk, monkeypatch):
    tries = []
    monkeypatch.setattr(scheduler, "sync_profile", lambda name: tries.append(name) or ("no network" if len(tries) == 1 else None))
    monkeypatch.setattr(profiles, "RETRY_SECONDS", 0.5)
    profiles.sync_soon(["Asha-HDFC"])
    user = desk.get_user("Asha-HDFC")
    with db.session_for("Asha-HDFC.db") as s:
        AppSettingRepository(s).set(SPREADSHEET_ID_KEY, "s1")
        s.commit()
    monkeypatch.setattr(scheduler, "usable_key", lambda own: "key")
    wait_until(lambda: profiles.status([user])[0]["error"] == "no network")
    assert profiles._file.read()["due"] == ["Asha-HDFC"]
    wait_until(lambda: profiles.status([user])[0]["synced_at"])
    assert tries == ["Asha-HDFC"] * 2 and profiles._file.read()["due"] == []


def test_sync_all_leaves_out_profiles_without_a_sheet(desk, monkeypatch):
    asked, open_one = [], []
    monkeypatch.setattr(profiles, "sync_soon", lambda names: asked.extend(names))
    monkeypatch.setattr(scheduler, "run_soon", lambda: open_one.append(1))
    monkeypatch.setattr(scheduler, "usable_key", lambda own: "key")
    for user in desk.list_users():
        if user["username"] == "Asha-SBI-new":
            user = {**user, "spreadsheet_id": ""}
        profiles.sync_all([user])
    assert asked == ["Asha-HDFC"] and open_one == [1]


def test_every_hour_the_profiles_that_are_not_open_sync_too(desk, monkeypatch):
    """Only the open profile synced on a schedule: one nobody opened never
    pulled what changed in its Sheet."""
    asked = []
    monkeypatch.setattr(profiles, "sync_soon", lambda names: asked.extend(names))
    monkeypatch.setattr(scheduler, "usable_key", lambda own: "key")
    desk.set_spreadsheet_id("Asha-SBI-new", "")  # no Sheet: nothing to sync
    profiles.sync_others()
    assert asked == ["Asha-HDFC"]  # Ravi is open: its own job does it

    jobs = {}

    class Scheduler:
        def __init__(self, **kw): pass
        def add_job(self, fn, trigger=None, **kw): jobs[kw["id"]] = (fn, kw.get("seconds"))
        def start(self): pass
    monkeypatch.setattr(scheduler, "BackgroundScheduler", Scheduler)
    monkeypatch.setattr(scheduler, "_load_settings_for_active_user", lambda: None)
    monkeypatch.setattr(scheduler, "_scheduler", None)
    scheduler.start(others=profiles.sync_others)
    assert jobs["sync_others"] == (profiles.sync_others, 3600)



def test_admin_never_syncs_even_with_a_profiles_sheet(desk, monkeypatch):
    """admin's database kept Asha's Sheet from the first setup: each hour it
    wrote its own near-empty settings over her Config tab."""
    db.create_empty_db("admin.db")
    with db.session_for("admin.db") as s:
        AppSettingRepository(s).set(SPREADSHEET_ID_KEY, "s1")
        s.commit()
    if not desk.get_user("admin"):
        desk.add_user("admin", "admin.db")
    admin = desk.get_user("admin")
    monkeypatch.setattr(scheduler, "usable_key", lambda own: "key")
    opened = []
    monkeypatch.setattr(scheduler, "GoogleSheetsService", lambda path: opened.append(path))
    asked = []
    monkeypatch.setattr(profiles, "sync_soon", lambda names: asked.extend(names))

    profiles.sync_others()
    profiles.sync_all([admin])
    assert "admin" not in asked
    assert profiles.status([admin])[0]["state"] == "not_configured"
    assert scheduler.sync_profile("admin") is None and opened == []

    desk.set_active("admin")  # nor as the open profile
    monkeypatch.setattr(scheduler, "_current_spreadsheet_id", "s1")
    monkeypatch.setattr(scheduler, "is_credentials_configured", lambda: True)
    assert "Asha-HDFC" in scheduler.run_once()["error"] and opened == []


def test_a_profile_cannot_take_another_profiles_sheet(desk):
    """Two profiles naming one Sheet would stop both from syncing."""
    db.create_empty_db("ravi.db")
    if not desk.get_user("ravi"):
        desk.add_user("ravi", "ravi.db")
    desk.set_active("ravi")
    with pytest.raises(scheduler.SheetTaken, match="Asha-HDFC"):
        scheduler.set_spreadsheet_id(" s1 ")
    assert not desk.get_user("ravi").get("spreadsheet_id")
    assert scheduler.syncs("Asha-HDFC", "s1")
    scheduler.set_spreadsheet_id("s-ravi")  # a Sheet of its own is fine
    assert desk.get_user("ravi")["spreadsheet_id"] == "s-ravi"


def test_a_sheet_in_env_is_nobodys(monkeypatch):
    """There is no default Sheet: one in .env was copied into admin, which
    then synced with a profile's Sheet."""
    from app.core.config import Settings
    monkeypatch.setenv("GOOGLE_SPREADSHEET_ID", "from-env")
    assert "from-env" not in Settings().model_dump().values()

# ---------- the account's profiles side by side ----------

def add_dated(reg, *entries):
    for n, (name, day, fields) in enumerate(entries):
        desktop._add({"id": f"{n:032d}", "transaction": coffee(date=day, **fields)}, reg.get_user(name), None)


def on(monkeypatch, year, month, day):
    class Day(date):
        @classmethod
        def today(cls):
            return cls(year, month, day)
    for module in (account_view, account_view.calc, account_view.ranges):
        monkeypatch.setattr(module, "date_type", Day)


def salary(amount):
    return {"category": "Salary", "transaction_type": "Income", "amount": amount}


def test_account_view_keeps_its_own_profiles_apart(desk, monkeypatch):
    on(monkeypatch, 2026, 12, 18)
    with db.session_for("Asha-SBI-new.db") as s:
        currency.set_in(s, "USD")
        s.commit()
    add_dated(desk, ("Asha-HDFC", "2026-12-02", salary(1000)), ("Asha-HDFC", "2026-12-03", {"amount": 250}),
              ("Asha-HDFC", "2026-11-18", salary(800)), ("Asha-HDFC", "2026-11-19", {"amount": 70}),  # a day too late
              ("Asha-HDFC", "2026-09-05", {"amount": 10}), ("Asha-SBI-new", "2026-12-04", {"amount": 79.5}),
              ("Ravi", "2026-12-04", {"amount": 5000}))
    view = account_view.account_view(range="this_month", account="Asha")
    hdfc, sbi = view["profiles"]
    assert (hdfc["name"], hdfc["income"], hdfc["expenses"], hdfc["net"], hdfc["savings_rate"]) == ("Asha-HDFC", 1000, 250, 750, 0.75)
    assert (sbi["currency"]["code"], sbi["expenses"], sbi["savings_rate"]) == ("USD", 79.5, None)
    assert hdfc["currency"]["code"] == "INR" and hdfc["top_category"]["total"] == 250
    assert (hdfc["before"]["income"], hdfc["before"]["expenses"]) == (800, 0)
    assert view["trend"]["months"] == ["2026-09", "2026-10", "2026-11", "2026-12"]
    one, two = view["trend"]["series"]
    assert one["savings_rate"] == [None, None, 0.9125, 0.75] and one["expenses"] == [10, 0, 70, 250]
    assert two["expenses"] == [None, None, None, 79.5]
    assert "Ravi" not in json.dumps(view)


def test_an_investment_is_not_what_most_was_spent_on(desk, monkeypatch):
    on(monkeypatch, 2026, 12, 18)
    add_dated(desk, ("Asha-HDFC", "2026-12-02", {"category": "SIP", "amount": 900}), ("Asha-HDFC", "2026-12-03", {"amount": 50}))
    profile = account_view.account_view(range="this_month", account="Asha")["profiles"][0]
    assert profile["top_category"]["total"] == profile["expenses"] == 50
    assert {g["name"]: g["total"] for g in profile["groups"]}["Investments"] == 900


@pytest.mark.parametrize("range_, today, expected", [
    ("this_week", (2026, 12, 16), ("2026-12-07", "2026-12-09")),
    ("this_month", (2026, 3, 30), ("2026-02-01", "2026-02-28")),
    ("this_month", (2026, 2, 28), ("2026-01-01", "2026-01-31")),  # a complete month with a complete one
    ("this_month", (2026, 1, 5), ("2025-12-01", "2025-12-05")),
    ("this_year", (2028, 2, 29), ("2027-01-01", "2027-02-28")),
])
def test_what_a_period_is_compared_with(range_, today, expected):
    today = date(*today)
    start = getattr(account_view.ranges, f"range_{range_}")(today)[0]
    assert tuple(map(str, account_view.ranges.same_days_before(range_, start, today))) == expected


def test_how_far_back_the_trend_goes():
    old = {"p": {"2024-05": account_view._counted({"income": 1, "expenses": 0, "moved_in": 0, "moved_out": 0})}}
    months = {r: account_view._trend(old, r, date(2026, 3, 10))["months"] for r in ("this_week", "this_month", "this_year", "all_time")}
    assert (months["this_month"][0], len(months["this_month"])) == ("2025-04", 12) and months["this_week"] == months["this_month"]
    assert months["this_year"] == ["2026-01", "2026-02", "2026-03"]
    assert (months["all_time"][0], len(months["all_time"])) == ("2024-05", 23)
    assert account_view._trend({"new": {}}, "all_time", date(2026, 3, 10))["series"][0]["income"] == [None]


def test_account_view_needs_the_account_login(desk):
    for cookie in (None, "Asha", "Asha:9999999999:00"):
        with pytest.raises(Exception) as refused:
            account_view.logged_in_account(cookie)
        assert refused.value.status_code == 403


def test_a_phone_not_shared_on_wifi_does_not_look_for_a_desktop(pair, monkeypatch):
    monkeypatch.setattr(host, "_on_wifi", True)
    assert host.status()["seconds_left"] > 0
    host.set_on_wifi(False)
    assert host.status()["seconds_left"] == 0
    with pytest.raises(ValueError, match="Share on Wi-Fi"):
        host.switch_on()
    host.set_on_wifi(True)
    host.switch_on()
    assert host.status()["seconds_left"] > 0


# ---------- the queue as a file, for a Wi-Fi that keeps devices apart ----------

def test_the_queue_travels_as_a_sealed_file(pair):
    to = linked(pair)
    queue.add("Asha", "Asha-HDFC", "s1", coffee(description="Secret gift"))
    queue.add("Asha", "Asha-SBI", "s2", coffee(description="Bonus", transaction_type="Income"))
    queue.add("Ravi", "Ravi", "s3", coffee(description="Ravi's"))
    data = host.queue_file("Asha")
    assert b"Secret" not in data and b"Asha" not in data and b"120.5" not in data
    assert {i["state"] for i in queue.items_for("Asha")} == {"filed"} and queue.items_for("Ravi")[0]["state"] == "waiting"

    assert desktop.import_file(data) == {"new": 2, "already": 0}
    assert desktop.import_file(data) == {"new": 0, "already": 2}  # opened twice: nothing twice
    items = {i["description"]: i for i in desktop.waiting_for("Asha")["items"]}
    assert set(items) == {"Secret gift", "Bonus"} and items["Bonus"]["profile"] == "Asha-SBI-new"
    assert not desktop.waiting_for("Ravi")["items"]
    desktop.decide("Asha", [(items["Secret gift"]["id"], True, None), (items["Bonus"]["id"], False, None)])
    assert [t.description for t in transactions("Asha-HDFC")] == ["Secret gift"]

    # Sent again, perhaps because the first never arrived: what was answered stays answered.
    assert desktop.import_file(host.queue_file("Asha")) == {"new": 0, "already": 2}
    # Once they meet on a Wi-Fi after all, the phone hears the answers, and the desktop forgets them...
    desktop._call(to)
    desktop._call(to)
    assert {i["transaction"]["description"]: i["state"] for i in queue.items_for("Asha")} == {"Secret gift": "added", "Bonus": "declined"}
    assert not desktop._inbox_file.read()["items"]
    # ...but still won't take them from an old file again.
    assert desktop.import_file(data) == {"new": 0, "already": 2} and not desktop.waiting_for("Asha")["items"]
    assert len(transactions("Asha-HDFC")) == 1
    with pytest.raises(ValueError):
        host.queue_file("Asha")  # nothing left to send


def test_a_queue_file_is_opened_only_by_its_own_desktop(pair):
    queue.add("Asha", "Asha-HDFC", "s1", coffee())
    with pytest.raises(LookupError):
        host.queue_file("Asha")  # no desktop linked: nobody could open it
    linked(pair)
    data = host.queue_file("Asha")
    sealed = json.loads(data)
    altered = dict(sealed, c=wire.b64(bytes([wire.unb64(sealed["c"])[0] ^ 1]) + wire.unb64(sealed["c"])[1:]))
    for bad in (json.dumps(altered).encode(), b"not a file", json.dumps({**sealed, "app": "x"}).encode(),
                b"x" * (wire.FILE_LIMIT + 1)):
        with pytest.raises(Refused):
            desktop.import_file(bad)
    assert not desktop._inbox_file.read()["items"]
    # Linked again: a file sealed with the old link is from someone else now.
    desktop.unlink()
    host.switch_on()
    linked(pair)
    with pytest.raises(Refused, match="isn't linked"):
        desktop.import_file(data)
    desktop.unlink()
    with pytest.raises(ValueError):
        desktop.import_file(data)


def test_a_filed_one_closes_when_it_arrives_in_its_profile(pair, desk, monkeypatch):
    monkeypatch.setattr(entry, "registry", desk)
    linked(pair)
    with db.session_for("Asha-HDFC.db") as s:  # the same lunch, entered before
        TransactionRepository(s).create(date=date(2026, 12, 1), description="Coffee", amount=120.5,
                                         transaction_type=TransactionType.expense, category=CategoryRepository(s).add("Food"),
                                         account=AccountRepository(s).resolve(None))
        s.commit()
    queue.add("Asha", "Asha-HDFC", "s1", coffee())
    host.queue_file("Asha")
    queue.settle_filed("Asha", entry.already_there)
    assert queue.items_for("Asha")[0]["state"] == "filed"
    desktop.import_file(host.queue_file("Asha"))
    (item,) = desktop.waiting_for("Asha")["items"]
    desktop.decide("Asha", [(item["id"], True, None)])  # the phone sees it on its next read of the Sheet
    queue.settle_filed("Asha", entry.already_there)
    assert queue.items_for("Asha")[0]["state"] == "added"


# ---------- linking by QR code ----------

def qr_linked(pair, monkeypatch):
    """The desktop shows a code, the phone scans it: nothing crosses the Wi-Fi."""
    monkeypatch.setattr(desktop, "_post", lambda *a: pytest.fail("used the Wi-Fi"))
    host.switch_off()
    shown = desktop.start_qr("Asha")
    seen = host.link_from_qr(shown["text"])
    assert seen["code"] == shown["code"] and seen["desktop"] == wire.clean_name(socket.gethostname())
    assert desktop.status()["phone"] == "" and desktop.status()["linking"] is None  # not before the person says so
    desktop.finish_qr(shown["code"])
    return desktop._read_link()


def test_linking_by_qr_code_needs_no_wifi(pair, monkeypatch):
    link = qr_linked(pair, monkeypatch)
    assert (link["name"], link["host"]) == ("Phone", "")
    assert host.status()["desktop"] and link["keys"].id == host._current()["keys"].id
    # The queue as a file works straight away, and tells the desktop the phone's name.
    monkeypatch.setattr(host, "_name", lambda: "Pixel 9")
    queue.add("Asha", "Asha-HDFC", "s1", coffee())
    assert desktop.import_file(host.queue_file("Asha"))["new"] == 1
    assert desktop._read_link()["name"] == "Pixel 9" and desktop.status()["phone"] == "Pixel 9"
    assert pair == []


def test_a_qr_linked_phone_is_found_on_the_wifi_later(pair, monkeypatch):
    link = qr_linked(pair, monkeypatch)
    monkeypatch.setattr(desktop, "_post", lambda _h, _p, m: json.loads(json.dumps(host.handle(json.loads(json.dumps(m))))))
    monkeypatch.setattr(desktop, "_look", lambda keys=None, address="": {LOCAL: {"name": "", "port": 1}} if keys else {})
    host.switch_on()
    queue.add("Asha", "Asha-HDFC", "s1", coffee())
    queue.send("Asha")
    desktop._call(link)
    assert desktop.waiting_for("Asha")["items"] and desktop._read_link()["host"] == LOCAL


def test_qr_code_rules(pair, monkeypatch):
    for bad in ("", "hello", "BTLINK1:short:x", "BTLINK1:" + "A" * 400, None):
        with pytest.raises(ValueError):
            host.link_from_qr_json(bad)
    first = desktop.start_qr("Asha")
    second = desktop.start_qr("Asha")  # a new code: the first one no longer links
    host.link_from_qr(first["text"])
    assert host.status()["desktop"]
    with pytest.raises(ValueError):
        host.link_from_qr(second["text"])  # the phone is linked already
    with pytest.raises(ValueError):
        desktop.finish_qr(first["code"])  # the numbers differ, so the person wouldn't say yes
    desktop._pairing["until"] = 0
    with pytest.raises(ValueError):
        desktop.finish_qr(second["code"])  # too late
    with pytest.raises(ValueError):
        desktop.finish_linking()  # nor does it count as a Wi-Fi link
    third = desktop.start_qr("Asha")
    desktop.finish_qr(third["code"])
    desktop.start_qr("Asha")  # linked: another phone can still be linked
    desktop.cancel_linking()
    # Unlinking a phone the desktop never saw on the Wi-Fi doesn't try to call it.
    monkeypatch.setattr(desktop, "_post", lambda *a: pytest.fail("called nobody"))
    desktop.unlink()
    assert desktop.status()["phone"] == ""


def test_the_config_tab_carries_the_profile_for_the_phone(desk, monkeypatch):
    """Name, account, colour, tags and the account's password, from the entry
    the profile's database keeps: what the phone needs between links."""
    from app.security import registry_copy
    from app.sync import reports
    monkeypatch.setattr(registry_copy, "_written", {})
    desk.after_save = lambda data: registry_copy.write(data, db._db_path_for)

    def profile_row():
        with db.session_for("Asha-HDFC.db") as s:
            grid = reports._config_grid(s)[0]
        return json.loads(next(r[1] for r in grid if r and r[0] == "Profile"))

    desk.set_color("Asha-HDFC", "#12ab9f")
    row = profile_row()
    assert (row["name"], row["account"], row["color"]) == ("Asha-HDFC", "Asha", "#12AB9F")
    assert row["password_hash"] == desk.get_account("Asha")["password_hash"]
    desk.set_account_password("Asha", "new-pw")
    assert profile_row()["password_hash"] == desk.get_account("Asha")["password_hash"]
    assert "Ravi" not in json.dumps(profile_row())


def test_a_phone_that_missed_the_unlink_says_so_and_drops_what_it_held(pair, monkeypatch):
    """The desktop unlinks while the phone is out of reach: the desktop says the
    phone didn't hear; the phone keeps its link (and says when it last heard
    from the desktop) until it's unlinked there; a phone with no link holds no
    profiles or keys from the last one."""
    phone = PhoneReaders()
    monkeypatch.setattr(host, "_readers", phone)
    _with_keys()
    linked(pair)
    exchange()
    assert phone.held["registry"]["profiles"]
    heard = host.status()["last_contact"]
    # Within seconds: the session thread may exchange again meanwhile.
    assert heard > 0 and abs(json.loads(host._store.load())["last_contact"] - heard) <= 5  # kept with the link

    # After a restart the phone still knows when it last heard.
    for name, value in (("_link", None), ("_loaded", False), ("_last_contact", 0.0), ("_saved_contact", 0.0)):
        monkeypatch.setattr(host, name, value)
    assert abs(host.status()["last_contact"] - heard) <= 5

    def unreachable(*_):
        raise OSError("not on this Wi-Fi")
    monkeypatch.setattr(desktop, "_post", unreachable)
    assert desktop.unlink() is False  # the desktop says the phone didn't hear
    assert host.status()["desktop"] and phone.held["registry"]  # the phone still shows them

    # A link that went without the phone hearing (gone from its store): what it held goes too.
    host._store.clear()
    monkeypatch.setattr(host, "_link", None)
    assert host.status()["desktop"] == "" and host.status()["last_contact"] == 0
    assert phone.held == {"registry": None, "profiles": {}}


def test_an_unlink_the_phone_hears_says_so(pair):
    linked(pair)
    assert desktop.unlink() is True and host.status()["desktop"] == ""


def _fake_phone(name, accounts, host_=""):
    from app.phone_link.wire import Keys
    link = {"keys": Keys(os.urandom(32)), "name": name, "host": host_, "port": wire.PORT, "accounts": accounts}
    desktop._write_link(link)
    return link["keys"].id


def test_several_phones_link_side_by_side(desk):
    """A new link replaced the one there, cutting off another account's phone."""
    one = _fake_phone("Pixel", ["Asha"])
    two = _fake_phone("Galaxy", ["Ravi"])
    assert [l["name"] for l in desktop._read_links()] == ["Pixel", "Galaxy"]
    assert [p["name"] for p in desktop.status()["phones"]] == ["Pixel", "Galaxy"]
    view = desktop.phone_view("Ravi")
    assert view["on_phone"] and [p["on_phone"] for p in view["phones"]] == [False, True]
    desktop.start_qr("Asha")  # room for more: nothing is replaced
    desktop.cancel_linking()
    assert desktop._read_link(one)["accounts"] == ["Asha"] and desktop._read_link(two)

    for n in range(desktop.MAX_PHONES - 2):
        _fake_phone(f"Phone {n}", [])
    with pytest.raises(ValueError, match="Unlink one first"):
        desktop.start_qr("Asha")


def test_an_account_unlinks_only_itself_from_a_shared_phone(desk):
    """Any account's Unlink cut the phone off for every account on it."""
    shared = _fake_phone("Pixel", ["Asha", "Ravi"])
    assert desktop.unlink("Ravi", shared) is True
    assert desktop._read_link(shared)["accounts"] == ["Asha"]  # Asha's phone keeps working
    desktop.unlink("Asha", shared)  # the last one on it: the phone goes
    assert desktop._read_links() == [] and not desktop._LINK_PATH.exists()


def test_answers_go_back_to_the_phone_they_came_from(desk):
    one, two = _fake_phone("Pixel", ["Asha"]), _fake_phone("Galaxy", ["Asha"])
    row = lambda n: {"id": f"{n:032d}", "account": "Asha", "profile": "Asha-HDFC", "spreadsheet_id": "", "transaction": coffee()}
    desktop._collect({"items": [row(1)]}, phone=one)
    desktop._collect({"items": [row(2)]}, phone=two)
    desktop.decide("Asha", [(f"{1:032d}", False, None), (f"{2:032d}", False, None)])
    assert list(desktop._unsent_answers(one)) == [f"{1:032d}"] and list(desktop._unsent_answers(two)) == [f"{2:032d}"]


def test_a_link_saved_before_several_phones_still_reads(desk):
    from app.security.credentials_crypto import encrypt_text
    root = os.urandom(32)
    desktop._LINK_PATH.write_bytes(encrypt_text(json.dumps(
        {"root": root.hex(), "name": "Pixel", "host": "", "port": wire.PORT, "accounts": ["Asha"]})))
    (link,) = desktop._read_links()
    assert link["name"] == "Pixel" and link["keys"].root == root and link["accounts"] == ["Asha"]


def test_phones_are_called_side_by_side(desk, monkeypatch):
    """Called in turn, two phones away (seconds of timeouts each) made the
    one that was there miss NEARBY_SECONDS and show as not connected."""
    links = [desktop._read_link(_fake_phone(name, ["Asha"])) for name in ("Pixel", "Galaxy", "Nokia")]

    def slow(link):
        time.sleep(0.6)
        if link["name"] != "Pixel":
            raise OSError("away")
    monkeypatch.setattr(desktop, "_call", slow)
    session = {"seen": {}, "errors": {}}
    start = time.monotonic()
    desktop._round(session, links)
    assert time.monotonic() - start < 1.5
    assert list(session["seen"]) == [links[0]["keys"].id]
    assert [session["errors"][l["keys"].id] for l in links] == ["", "not found", "not found"]


def test_the_phone_page_gets_each_phones_news_and_place(desk):
    """status() and phone_view() both give `phones`; the page needs them joined."""
    from app.api import phone_inbox
    one, two = _fake_phone("Pixel", ["Asha"]), _fake_phone("Galaxy", [])
    phones = phone_inbox._view("Asha")["phones"]
    assert [(p["id"], p["name"], p["on_phone"], p["nearby"], p["error"]) for p in phones] == \
        [(one, "Pixel", True, False, ""), (two, "Galaxy", False, False, "")]


def test_the_link_is_kept_in_a_home_that_has_no_keys_folder_yet(tmp_path, monkeypatch):
    from app.phone_link import host
    monkeypatch.setattr(host, "_PLAIN", tmp_path / "data" / "keys" / ".phone_link_host")
    host.PlainStore.save('{"root": "ab"}')
    assert host.PlainStore.load() == '{"root": "ab"}'


def test_an_old_copy_of_the_link_keeps_noise(pair):
    to = linked(pair)
    desktop._keep({**to, "noise": False, "name": "Renamed"})
    assert desktop._read_link()["noise"] and desktop._read_link()["name"] == "Renamed"


def test_what_failed_on_the_phone_shows_on_the_desktop(pair):
    """The phone's failures come with each exchange, inside the link, under
    the phone's name; checked on arrival; written only when they change; and
    gone when the phone is unlinked. (Both sides share one timings here.)"""
    from app.core import timings
    from app.phone_link import errors
    linked(pair)
    timings.record("sync", "Asha-HDFC", 120, error="SheetsError: Secret quota reached")
    timings.record("request", "GET /api/dashboard", 30)  # not a failure: not sent
    exchange()
    today = errors.shown(1)
    assert [r["key"] for r in today] == [f"{desktop._read_link()['name']} · sync · Asha-HDFC"]
    assert today[0]["errors"] == 1 and "quota" in today[0]["last_error"]["what"]
    assert errors.shown(timings.DAYS) == today
    assert "Secret quota" not in json.dumps(pair)  # sealed on the way

    written = errors._file.path.stat().st_mtime_ns
    exchange()
    assert errors._file.path.stat().st_mtime_ns == written  # nothing new, nothing written

    errors.take(desktop._read_link()["keys"].id, "Phone", {"1": [{"key": "x", "count": "lots"}, "junk"], "7": "junk"})
    assert errors.shown(1) == errors.shown(7) == []  # what doesn't look like a row is dropped
    desktop.unlink()
    assert errors._file.read() == {"phones": {}}
