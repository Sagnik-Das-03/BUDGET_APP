"""The phone's real server, over HTTP: nothing before a login, logins are per
browser, can't be forged, and nothing but a login gets past read-only."""
import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

import pytest

from app import main
from tests.android_host import ROOT

pytestmark = [pytest.mark.skipif(not (ROOT / "android").is_dir(), reason="no Android project in this checkout"),
              pytest.mark.xdist_group("phone")]  # one worker, one at a time: see pytest.ini


class Browser:
    def __init__(self, base: str):
        self.base = base
        self.jar = CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.headers = {"Content-Type": "application/json"}

    def call(self, method: str, path: str, body=None, cookie: str = ""):
        data = json.dumps(body).encode() if body is not None else None
        headers = {**self.headers, **({"Cookie": cookie} if cookie else {})}
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with self.opener.open(req, timeout=20) as res:
                raw, status = res.read(), res.status
        except urllib.error.HTTPError as e:
            raw, status = e.read(), e.code
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw.decode("utf-8", "ignore")

    def get(self, path, **kw):
        return self.call("GET", path, **kw)

    def post(self, path, body=None):
        return self.call("POST", path, body or {})

    def cookie(self, name):
        return next(c.value for c in self.jar if c.name == name)

    def log_in(self, account, password, profile):
        assert self.post("/api/account/login", {"username": account, "password": password})[0] == 200
        assert self.post(f"/api/users/{profile}/activate")[0] == 200


PHONE_HOME: list = []  # the simulated phone's folder, once started


@pytest.fixture(scope="module")
def base(tmp_path_factory):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    home = tmp_path_factory.mktemp("phone")
    PHONE_HOME.append(home)
    log = open(home / "server.log", "w")
    proc = subprocess.Popen([sys.executable, str(Path(__file__).with_name("android_host.py")), str(port), str(home)],
                            stdout=log, stderr=subprocess.STDOUT)
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(300):
            assert proc.poll() is None, (home / "server.log").read_text()
            try:
                urllib.request.urlopen(url + "/health", timeout=1)
                break
            except OSError:
                time.sleep(0.1)
        yield url
    finally:
        proc.kill()
        proc.wait()
        log.close()


def test_nothing_before_a_login(base):
    """No LAN password: the login is the only door, the phone's own app included."""
    stranger = Browser(base)
    for path in ("/api/users", "/api/transactions", "/api/dashboard/summary?range=all", "/api/sync/config",
                 "/api/phone_queue", "/openapi.json"):
        assert stranger.get(path)[0] == 401, path
    assert stranger.get("/api/capabilities")[1]["read_only"] is True
    assert stranger.post("/api/account/logout")[0] == 200
    assert stranger.post("/api/users/admin/activate", {"password": "wrong"})[0] == 404


def test_account_login_opens_its_own_profiles_only(base):
    b = Browser(base)
    assert b.get("/api/dashboard/summary?range=all")[0] == 401  # nobody by default
    assert [a["username"] for a in b.get("/api/account")[1]] == ["Asha", "Ravi"]
    assert b.post("/api/account/login", {"username": "Asha", "password": "nope"})[0] == 403
    assert b.post("/api/users/Asha-HDFC/activate")[0] == 403

    status, account = b.post("/api/account/login", {"username": "Asha", "password": "asha-pw"})
    assert status == 200
    assert [t["username"] for t in account["tenants"]] == ["Asha-HDFC", "Asha-SBI"]
    assert b.post("/api/users/Ravi/activate")[0] == 403
    assert b.post("/api/users/Asha-HDFC/activate")[0] == 200
    assert b.get("/api/transactions")[0] == 200
    assert b.get("/api/account/me")[1]["tenants"][0]["is_active"] is True


def test_two_browsers_keep_their_own_profile(base):
    asha, ravi = Browser(base), Browser(base)
    asha.log_in("Asha", "asha-pw", "Asha-SBI")
    ravi.log_in("Ravi", "ravi-pw", "Ravi")

    def active(b):
        return [u["username"] for u in b.get("/api/users")[1] if u["is_active"]]
    assert active(asha) == ["Asha-SBI"]
    assert active(ravi) == ["Ravi"]
    assert asha.get("/api/transactions")[1][0]["description"].endswith(" 2")
    assert ravi.get("/api/transactions")[1][0]["description"].endswith(" 3")


@pytest.mark.parametrize("cookie", ["viewer=Ravi", "profile_session=Ravi", "profile_session=profile.Ravi:9999999999:00"])
def test_forged_cookies_open_nothing(base, cookie):
    assert Browser(base).get("/api/transactions", cookie=cookie)[0] == 401


def test_an_account_token_is_not_a_profile_token(base):
    b = Browser(base)
    b.post("/api/account/login", {"username": "Ravi", "password": "ravi-pw"})
    token = b.cookie("account_session")
    assert Browser(base).get("/api/transactions", cookie=f"profile_session={token}")[0] == 401


def test_logging_out_closes_the_profile(base):
    b = Browser(base)
    b.log_in("Ravi", "ravi-pw", "Ravi")
    assert b.post("/api/account/logout")[0] == 200
    assert b.get("/api/transactions")[0] == 401


def test_admin_and_docs_are_off_on_the_phone(base):
    """Switched off in features.yaml: not even the admin password opens them."""
    b = Browser(base)
    b.log_in("Asha", "asha-pw", "Asha-SBI")
    assert b.post("/api/users/admin/activate", {"password": "admin-pw"})[0] == 404
    assert b.get("/api/capabilities")[1]["features"]["admin"] is False
    for path in ("/docs/index.html", "/api/schema", "/api/docs/registry"):
        assert b.get(path)[0] == 404


def test_settings_picked_on_the_desktop_reach_the_phone(base):
    """The profile colour and tags (through the link), and, through the
    Sheets, the chart colours, balances, transfers and dismissed alerts (Config)."""
    asha = Browser(base)
    asha.log_in("Asha", "asha-pw", "Asha-HDFC")
    profiles = {p["name"]: p for p in asha.get("/api/account_view?range=all_time")[1]["profiles"]}
    assert (profiles["Asha-HDFC"]["color"], profiles["Asha-HDFC"]["tags"]) == ("#9B59B6", ["family", "salary"])
    assert (profiles["Asha-SBI"]["color"], profiles["Asha-SBI"]["tags"]) == (None, [])

    palette = asha.get("/api/appearance/palette")[1]
    assert palette["income"] == "#112233" and palette["expenses"] == "#F43F5E"
    balances = asha.get("/api/balances")[1]
    assert [(a["account"], a["checked"]["balance"]) for a in balances["accounts"]] == [("Primary", 12000)]
    flows = asha.get("/api/account_view?range=all_time")[1]["transfers"]
    assert [(f["from"], f["to"], f["count"]) for f in flows] == [("Asha-HDFC", "Asha-SBI", 1)]


def test_hashes_never_leave_the_phone(base):
    b = Browser(base)
    b.log_in("Asha", "asha-pw", "Asha-SBI")
    for path in ("/api/account", "/api/users", "/api/users/stats"):
        assert "password_hash" not in json.dumps(b.get(path)[1])


def test_writes_are_still_refused(base):
    b = Browser(base)
    b.log_in("Asha", "asha-pw", "Asha-SBI")
    for method, path in [("POST", "/api/transactions"), ("POST", "/api/account"), ("POST", "/api/sync/run"),
                         ("POST", "/api/users/Asha-SBI/set_password"), ("POST", "/api/account/Asha/set_password"),
                         ("DELETE", "/api/users/Ravi"), ("PUT", "/api/users/Ravi/activate"),
                         ("POST", "/api/users/Ravi/activate/x"), ("POST", "/api/users/a%2Fb/activate")]:
        status, body = b.call(method, path, {})
        assert status == 403 and "read-only" in body["detail"], (method, path, status, body)


def test_every_page_request_works_on_the_phone(base):
    """Its libraries are older than the desktop's, so what works there can fail here."""
    asha, ravi = Browser(base), Browser(base)
    asha.log_in("Asha", "asha-pw", "Asha-HDFC")
    ravi.log_in("Ravi", "ravi-pw", "Ravi")
    needs = {"/api/transactions/days": "?year=2026", "/api/kpis/preview": "?formula=income",
             "/api/phone_queue/category": "?profile=Asha-HDFC&description=Coffee"}
    paths = [p for p, methods in main.app.openapi()["paths"].items() if "get" in methods and p.startswith("/api/") and "{" not in p]
    assert len(paths) > 40
    answers = {p: [b.get(p + needs.get(p, ""))[0] for b in (asha, ravi)] for p in paths}
    assert not {p: a for p, a in answers.items() if max(a) >= 500 or 422 in a}
    assert answers["/api/category_groups"][0] == answers["/api/categories"][0] == 200


def test_features_file_reaches_the_phone(base):
    b = Browser(base)
    features = b.get("/api/capabilities")[1]["features"]
    assert features["recurring"] is True and features["ai"] is False
    b.log_in("Ravi", "ravi-pw", "Ravi")  # a stranger only hears "log in first"
    status, body = b.get("/api/llm/status")
    assert status == 404 and "features.yaml" in body["detail"]


def test_currency_comes_from_the_sheet(base):
    asha, ravi = Browser(base), Browser(base)
    asha.log_in("Asha", "asha-pw", "Asha-HDFC")
    ravi.log_in("Ravi", "ravi-pw", "Ravi")
    assert asha.get("/api/appearance/currency")[1]["code"] == "USD"
    assert asha.get("/api/savings_goal")[1]["goal_amount"] == 1500
    assert ravi.get("/api/appearance/currency")[1]["code"] == "INR"
    assert {p["currency"]["code"] for p in asha.get("/api/account_view?range=all_time")[1]["profiles"]} == {"INR", "USD"}
    assert asha.call("PUT", "/api/appearance/currency", {"code": "EUR"})[0] == 403


def test_browsers_ask_again_for_files_that_keep_their_name(base):
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        pytest.skip("needs the built website (npm run build); GitHub's backend job doesn't build it")
    for path in ("/", "/favicon.svg"):
        with urllib.request.urlopen(base + path, timeout=10) as res:
            assert res.headers["Cache-Control"] == "no-cache"


def test_a_refresh_writes_the_bills_due_for_the_morning_reminder(base):
    """BillReminder.kt reads this file itself, at 9 in the morning."""
    found = json.loads((PHONE_HOME[0] / "data" / "state" / "bills_due.json").read_text(encoding="utf-8"))
    assert found["written"] and isinstance(found["items"], list)


def test_trash_comes_from_the_sheet(base):
    b = Browser(base)
    b.log_in("Asha", "asha-pw", "Asha-SBI")
    assert len(b.get("/api/transactions/trash")[1]) == 1


_LINK_LIST_CHECK = """
import os, sys
sys.path[:0] = [r"{root}/backend", r"{root}/android/app/src/main/python"]
os.environ.update(BUDGET_TRACKER_HOME=r"{home}", READ_ONLY_MODE="true")
import viewers
build = viewers._registry_from_link
def users(listed): return {{u["username"]: u for u in build(listed)["users"]}}
acct = [{{"username": "Sam", "password_hash": "h"}}]

# Only profiles of an account that came with the list: nothing else gets a login.
u = users({{"accounts": acct, "profiles": [{{"username": "Sam-SBI", "spreadsheet_id": "s", "account": "Sam"}},
                                         {{"username": "Other", "spreadsheet_id": "s", "account": "Ravi"}}]}})
assert list(u) == ["admin", "Sam-SBI"] and u["Sam-SBI"]["account"] == "Sam"
assert build({{"accounts": acct, "profiles": []}})["accounts"] == acct

# Names become file names, and "admin" is never a sent profile, nor has a password here.
assert list(users({{"accounts": acct, "profiles": [{{"username": n, "spreadsheet_id": "s", "account": "Sam"}} for n in ("../evil", "admin")]}})) == ["admin"]
assert "password_hash" not in users({{}})["admin"]

# A colour must be a colour and tags a list of text.
u = users({{"accounts": acct, "profiles": [{{"username": "Sam-SBI", "spreadsheet_id": "s", "account": "Sam",
                                           "color": "red;", "tags": "x"}}]}})
assert "color" not in u["Sam-SBI"] and "tags" not in u["Sam-SBI"]

# A transfer comes with what it counted as before, so Savings stays savings on
# the phone; an older desktop's tab has no such column.
from app.core.db import create_empty_db, session_for
from app.models import TransferLink
create_empty_db("links.db")
with session_for("links.db") as s:
    viewers._apply_config(s, [["Transfer Links"], ["Transaction ID", "Other Profile", "Other Transaction ID", "Previous Category"],
                              ["T1", "B", "T2", "Savings"], ["T3", "B", "T4"], []])
    s.commit()
    assert {{l.transaction_id: l.previous_category for l in s.query(TransferLink)}} == {{"T1": "Savings", "T3": ""}}
"""


_REBUILD_CHECK = """
import json, os, sys, threading, time, urllib.request
sys.path[:0] = [r"{root}/backend", r"{root}/android/app/src/main/python"]
os.environ.update(BUDGET_TRACKER_HOME=r"{home}", READ_ONLY_MODE="true")
sys.dont_write_bytecode = True
import server, viewers
from tests.android_host import FakeSheets, readers, tabs
def status(): return json.loads(viewers.status_json())

viewers.refresh_all()
assert "link this phone" in status()["error"] and not status()["has_key"]
fake = FakeSheets(tabs())
viewers.GoogleSheetsService = lambda key_text: fake
# A wrong key is left out; a profile without its own reader isn't read.
viewers.Readers.take({{**readers("Asha-HDFC", "Asha-SBI"), "profiles": {{**readers("Asha-HDFC", "Asha-SBI")["profiles"], "Ravi": "not a key"}}}})
viewers.refresh_all()
assert [p["transactions"] for p in status()["profiles"]] == [59, 59, 0]
assert "No reader key for Ravi" in status()["error"]
held = viewers.Readers.hash()
viewers.Readers.take(readers())
assert viewers.Readers.hash() != held
viewers.refresh_all()
counts = [p["transactions"] for p in status()["profiles"]]
assert counts == [59, 59, 59] and not status()["error"]

# Offline: says so and keeps what it has.
def down(*a): raise OSError("offline")
fake.get_rows, real = down, fake.get_rows
try: viewers.rebuild_all()
except RuntimeError as e: assert "Nothing was deleted" in str(e)
else: raise AssertionError("rebuilt while offline")
assert [p["transactions"] for p in status()["profiles"]] == counts
fake.get_rows = real

# Keys saved by the version before (no list in them): no profiles at all,
# and no copies left, until the desktop sends the list.
viewers.load_readers(json.dumps({{"list": None, "profiles": readers()["profiles"]}}))
viewers.refresh_all()
assert status()["profiles"] == [] and "link this phone" in status()["error"]
assert not list(viewers.paths.PROFILES.glob("viewer_*.db"))
viewers.Readers.take(readers())
viewers.refresh_all()
assert [p["transactions"] for p in status()["profiles"]] == counts

# Taking an account off the phone takes its profiles and their copies off at once.
viewers.Readers.take(readers("Asha-HDFC", "Asha-SBI", accounts=("Asha",)))
assert [p["name"] for p in status()["profiles"]] == ["Asha-HDFC", "Asha-SBI"]
assert not (viewers.paths.PROFILES / "viewer_Ravi.db").exists()
viewers.Readers.take(readers())
viewers.refresh_all()
assert [p["transactions"] for p in status()["profiles"]] == counts

# Between links, each profile's own Config tab brings a rename, a colour and
# a new password; it never adds a profile or moves one to another account.
from app.security.user_registry import _hash_password, registry
config = fake.data[("s1", "Config")]
def profile_row(**row): config.insert(4, ["Profile", json.dumps(row)])
profile_row(name="Asha-Main", account="Asha", color="#00AA11", tags=["home"], password_hash=_hash_password("new-pw"))
fake.data[("s3", "Config")] = [["App Configuration"], ["Profile", json.dumps({{"name": "Ravi", "account": "Asha", "password_hash": _hash_password("x")}})], []]
fake.data[("s2", "Config")] = [["App Configuration"], ["Profile", json.dumps({{"name": "Ravi", "account": "Asha"}})], []]
viewers.refresh_all()
mine = {{u["username"]: u for u in registry.list_users()}}
assert [p["name"] for p in status()["profiles"]] == ["Asha-Main", "Asha-SBI", "Ravi"]
assert [p["transactions"] for p in status()["profiles"]] == counts  # the copy moved with the name
assert (mine["Asha-Main"]["color"], mine["Asha-Main"]["tags"]) == ("#00AA11", ["home"])
assert registry.verify_account_password("Asha", "new-pw") and registry.verify_account_password("Ravi", "ravi-pw")
assert mine["Ravi"]["account"] == "Ravi" and mine["Asha-SBI"]["account"] == "Asha"  # a name already taken stays
del config[4]
profile_row(name="Asha-HDFC", account="Asha", color="", tags=["family", "salary"], password_hash=_hash_password("asha-pw"))
viewers.refresh_all()
assert [p["name"] for p in status()["profiles"]] == ["Asha-HDFC", "Asha-SBI", "Ravi"]
del config[4]; del fake.data[("s3", "Config")]; del fake.data[("s2", "Config")]

# Online: local leftovers go, the Sheet's rows come back.
stray = viewers.paths.PROFILES / "viewer_Gone.db"; stray.write_bytes(b"x")
fake.data[("s3", "Transactions")] = fake.data[("s3", "Transactions")][:4]
viewers.rebuild_all()
assert not stray.exists() and [p["transactions"] for p in status()["profiles"]] == [59, 59, 3]

# "Share on Wi-Fi" decides who can connect at all.
real_start, listened = server.start_server, []
server.start_server = lambda host, port: listened.append(host)
server.serve(True); server.serve(False)
server.start_server = real_start
assert listened == ["0.0.0.0", "127.0.0.1"]

# Stop really stops, and Start works again after it.
for _ in range(2):
    t = threading.Thread(target=server.serve, args=(False, {port})); t.start()
    for _ in range(200):
        try: urllib.request.urlopen("http://127.0.0.1:{port}/health", timeout=1); break
        except OSError: time.sleep(0.05)
    else: raise AssertionError("never came up")
    server.stop_server(); t.join(15)
    assert not t.is_alive()
    try: urllib.request.urlopen("http://127.0.0.1:{port}/health", timeout=1)
    except OSError: pass
    else: raise AssertionError("still serving after stop")
"""


def test_rebuild_and_stop(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    code = _REBUILD_CHECK.format(root=ROOT.as_posix(), home=tmp_path.as_posix(), port=port)
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr


def test_the_list_from_the_link_to_registry(tmp_path):
    subprocess.run([sys.executable, "-c", _LINK_LIST_CHECK.format(root=ROOT.as_posix(), home=tmp_path.as_posix())],
                   check=True, capture_output=True, text=True)


_PHONE_SIGNIN_CHECK = """
import json, os, sys
sys.path[:0] = [r"{root}/backend", r"{root}/android/app/src/main/python"]
os.environ.update(BUDGET_TRACKER_HOME=r"{home}", READ_ONLY_MODE="true")
sys.dont_write_bytecode = True
import viewers
from app.sheets import adapter
from tests.android_host import FakeSheets, readers, tabs
def status(): return json.loads(viewers.status_json())

fake, built = FakeSheets(tabs()), []
def service(key_text): built.append(json.loads(key_text)); return fake
viewers.GoogleSheetsService = service
# Ravi signs in with Google on the desktop: no reader key came for it, and the
# desktop said whose sign-in made its Sheet.
sent = readers("Asha-HDFC", "Asha-SBI")
next(p for p in sent["registry"]["profiles"] if p["username"] == "Ravi")["google"] = "ravi@example.invalid"
viewers.Readers.take(sent)

# Not signed in on the phone: Ravi isn't read, and the phone says how to fix it.
viewers._google_token = lambda: None
viewers.refresh_all()
assert [p["transactions"] for p in status()["profiles"]] == [59, 59, 0]
assert "sign in with Google here" in status()["error"] and "ravi@example.invalid" in status()["error"]

# Signed in: read with a fresh token, the reader keys still used for the others.
viewers._google_token = lambda: "token-1"
built.clear()
viewers.refresh_all()
assert [p["transactions"] for p in status()["profiles"]] == [59, 59, 59] and not status()["error"]
# The two reader keys, then the sign-in for Ravi (and for the look for its inbox Sheet by name).
assert [b["type"] for b in built][:3] == ["service_account", "service_account", "access_token"]
assert set(b["type"] for b in built[2:]) == set(["access_token"]) and built[2]["token"] == "token-1"
creds = adapter.credentials_from(built[2])
assert creds.token == "token-1" and not creds.refresh_token  # nothing to keep: a new token each refresh
"""


def test_the_phone_reads_with_its_own_google_sign_in(tmp_path):
    done = subprocess.run([sys.executable, "-c", _PHONE_SIGNIN_CHECK.format(root=ROOT.as_posix(), home=tmp_path.as_posix())],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr


_PHONE_INBOX_CHECK = """
import json, os, sys
sys.path[:0] = [r"{root}/backend", r"{root}/android/app/src/main/python"]
os.environ.update(BUDGET_TRACKER_HOME=r"{home}", READ_ONLY_MODE="true")
sys.dont_write_bytecode = True
import viewers
from app.phone_link import inbox_sheet, queue
from tests.android_host import FakeSheets, readers, tabs

class Sheets(FakeSheets):
    def append_rows(self, sheet, tab, rows):
        self.data.setdefault((sheet, tab), []).extend(rows)

fake, built = Sheets(tabs()), []
fake.data[("inbox-1", inbox_sheet.TAB)] = [inbox_sheet.HEADER]
def service(key_text): built.append(json.loads(key_text)); return fake
viewers.GoogleSheetsService = service
sent = readers("Asha-HDFC", "Asha-SBI")
sent["registry"]["accounts"][0]["inbox"] = "inbox-1"  # Asha's desktop set one up; Ravi's didn't
viewers.Readers.take(sent)
assert viewers.has_inbox("Asha") and not viewers.has_inbox("Ravi")

coffee = dict(date="2026-12-01", description="Coffee", amount=120.5, transaction_type="Expense", category="Food")
mine = queue.add("Asha", "Asha-HDFC", "s1", coffee)
queue.add("Ravi", "Ravi", "s3", coffee)
queue.send("Asha"); queue.send("Ravi")
assert viewers.post_inbox() == 1  # Asha's only, with Asha's reader key
assert built[-1]["type"] == "service_account"
rows = fake.data[("inbox-1", inbox_sheet.TAB)]
assert [r[:4] for r in rows[1:]] == [[mine["id"], "Asha", "Asha-HDFC", "s1"]]
assert json.loads(rows[1][4])["description"] == "Coffee"
assert viewers.post_inbox() == 0 and len(rows) == 2  # posted once

rows[1][inbox_sheet.ANSWER_COLUMN] = "added"  # the desktop answered
viewers.post_inbox()
assert [i["state"] for i in queue.items_for("Asha")] == ["added"]
assert [i["state"] for i in queue.items_for("Ravi")] == ["sent"]  # still for the Wi-Fi
"""


def test_the_phone_sends_through_the_inbox_sheet_without_wifi(tmp_path):
    done = subprocess.run([sys.executable, "-c", _PHONE_INBOX_CHECK.format(root=ROOT.as_posix(), home=tmp_path.as_posix())],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr


_PHONE_FINDS_INBOX_CHECK = """
import json, os, sys
sys.path[:0] = [r"{root}/backend", r"{root}/android/app/src/main/python"]
os.environ.update(BUDGET_TRACKER_HOME=r"{home}", READ_ONLY_MODE="true")
sys.dont_write_bytecode = True
import viewers
from app.phone_link import inbox_sheet, queue
from tests.android_host import FakeSheets, readers, tabs

class Sheets(FakeSheets):
    names = dict()
    def find_spreadsheets(self, title):
        return [sid for sid, name in self.names.items() if name == title]
    def append_rows(self, sheet, tab, rows):
        self.data.setdefault((sheet, tab), []).extend(rows)

fake = Sheets(tabs())
viewers.GoogleSheetsService = lambda key_text: fake
# Ravi signs in with Google; the desktop made its inbox after the last Wi-Fi contact, so sent no id.
sent = readers("Asha-HDFC", "Asha-SBI")
next(p for p in sent["registry"]["profiles"] if p["username"] == "Ravi")["google"] = "ravi@example.invalid"
viewers.Readers.take(sent)
viewers._google_token = lambda: "token-1"
coffee = dict(date="2026-12-01", description="Coffee", amount=120.5, transaction_type="Expense", category="Food")
queue.add("Ravi", "Ravi", "s3", coffee); queue.send("Ravi")
queue.add("Asha", "Asha-HDFC", "s1", coffee); queue.send("Asha")

# Two with the name, only one with the inbox tab: that one. Asha (a key account) is never looked up.
fake.names.update({{"look-alike": inbox_sheet.title("Ravi"), "inbox-r": inbox_sheet.title("Ravi"), "inbox-a": inbox_sheet.title("Asha")}})
fake.data[("inbox-r", inbox_sheet.TAB)] = [inbox_sheet.HEADER]
fake.data[("inbox-a", inbox_sheet.TAB)] = [inbox_sheet.HEADER]
assert not viewers.has_inbox("Ravi")
assert viewers.post_inbox() == 1 and viewers.has_inbox("Ravi") and not viewers.has_inbox("Asha")
assert len(fake.data[("inbox-r", inbox_sheet.TAB)]) == 2 and len(fake.data[("inbox-a", inbox_sheet.TAB)]) == 1

# Two real inboxes with the name: the phone doesn't guess.
viewers._found_inbox.clear()
fake.data[("look-alike", inbox_sheet.TAB)] = [inbox_sheet.HEADER]
queue.add("Ravi", "Ravi", "s3", coffee); queue.send("Ravi")
assert viewers.post_inbox() == 0 and not viewers.has_inbox("Ravi")

# Not signed in on the phone: no search at all.
viewers._google_token = lambda: None
assert viewers.post_inbox() == 0
"""


def test_a_signed_in_phone_finds_its_inbox_sheet_by_name(tmp_path):
    done = subprocess.run([sys.executable, "-c", _PHONE_FINDS_INBOX_CHECK.format(root=ROOT.as_posix(), home=tmp_path.as_posix())],
                          capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
