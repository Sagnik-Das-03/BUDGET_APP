"""The phone routes as the pages call them: what each one answers when the
work behind it can't be done. The work itself (linking, sending, deciding)
is tested in test_phone_link.py and test_phone_edits.py against a simulated
phone; here each failure is raised on purpose, to check it reaches the page
as the right status and a message a person can act on, never a 500."""
import pytest

from app.api import phone_inbox, phone_queue
from app.api.account_view import logged_in_account
from app.phone_link import desktop, entry, host, inbox_sheet, queue
from app.phone_link.wire import Refused
from app.security import one_login
from tests.test_api_wiring import call

ASHA = {logged_in_account: lambda: "Asha"}


@pytest.fixture(autouse=True)
def _no_real_link(monkeypatch):
    """Each route's view of the phones, without any phone linked."""
    monkeypatch.setattr(phone_inbox, "_view", lambda account: {"view_of": account})
    monkeypatch.setattr(phone_queue, "_view", lambda account: {"view_of": account})


def raises(error):
    def fail(*_a, **_k):
        raise error
    return fail


def inbox(method, path, body=None):
    return call(phone_inbox.router, method, f"/api/phone_inbox{path}", body, ASHA)


def phone(method, path, body=None):
    return call(phone_queue.router, method, f"/api/phone_queue{path}", body, ASHA)


# ---------- the desktop's side: /api/phone_inbox ----------

@pytest.mark.parametrize("path,action", [
    ("/search", "start_session"), ("/link/confirm", "finish_linking"), ("/link/qr", "start_qr"),
])
def test_a_phone_that_does_not_answer_is_a_502_that_says_what_to_check(monkeypatch, path, action):
    for error in (OSError("timed out"), Refused("bad key")):
        monkeypatch.setattr(desktop, action, raises(error))
        status, body = inbox("POST", path, {})
        assert status == 502
        assert "phone didn't answer" in body["detail"]


@pytest.mark.parametrize("path,action,body", [
    ("/link/start", "start_linking", {"address": "192.168.0.9"}),
    ("/link/look", "look_for_new", {"address": "192.168.0.9"}),
    ("/link/qr/confirm", "finish_qr", {"code": "123456"}),
    ("/link/account", "add_account", {}),
])
def test_a_refused_step_is_a_409_with_its_reason(monkeypatch, path, action, body):
    monkeypatch.setattr(desktop, action, raises(ValueError("Ten phones are linked already.")))
    assert inbox("POST", path, body) == (409, {"detail": "Ten phones are linked already."})


def test_linking_a_phone_needs_the_two_step_code_when_it_is_on(monkeypatch):
    started = []
    monkeypatch.setattr(desktop, "start_linking", lambda address, account: started.append((address, account)))
    monkeypatch.setattr("app.security.two_step.is_on", lambda who: who == "account:Asha")
    assert inbox("POST", "/link/start", {"address": "192.168.0.9"})[0] == 401
    assert inbox("POST", "/link/qr", {})[0] == 401
    assert started == []
    monkeypatch.setattr("app.security.two_step.is_on", lambda who: False)
    assert inbox("POST", "/link/start", {"address": "192.168.0.9"}) == (200, {"view_of": "Asha"})
    assert started == [("192.168.0.9", "Asha")]


@pytest.mark.parametrize("why,message", [
    ("from another phone", "from another phone, or from before the phone was linked again"),
    ("bad seal", "isn't a queue file from your linked phone"),
])
def test_a_queue_file_that_is_not_ours_says_which_kind(monkeypatch, why, message):
    monkeypatch.setattr(desktop, "import_file", raises(Refused(why)))
    status, body = _upload(b"not a queue")
    assert status == 422 and message in body["detail"]


def test_a_queue_file_too_big_or_broken_is_a_409(monkeypatch):
    monkeypatch.setattr(desktop, "import_file", raises(ValueError("The file is too big.")))
    assert _upload(b"x") == (409, {"detail": "The file is too big."})


def test_a_good_queue_file_says_what_came_and_shows_the_inbox(monkeypatch):
    monkeypatch.setattr(desktop, "import_file", lambda data: {"new": 2, "read": len(data)})
    assert _upload(b"sealed") == (200, {"new": 2, "read": 6, "inbox": {"view_of": "Asha"}})


def _upload(data: bytes):
    """POST /file with `data` as the uploaded file."""
    import asyncio
    import json

    from fastapi import FastAPI
    app = FastAPI()
    app.include_router(phone_inbox.router)
    app.dependency_overrides.update(ASHA)
    boundary = "b0undary"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"q.btq\"\r\n"
            f"Content-Type: application/octet-stream\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    sent = []
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
             "path": "/api/phone_inbox/file", "raw_path": b"/api/phone_inbox/file", "query_string": b"", "root_path": "",
             "client": ("127.0.0.1", 5000), "server": ("test", 80),
             "headers": [(b"content-type", f"multipart/form-data; boundary={boundary}".encode()),
                         (b"content-length", str(len(body)).encode())]}

    async def receive():
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        sent.append(message)
    asyncio.run(app(scope, receive, send))
    return sent[0]["status"], json.loads(b"".join(m.get("body", b"") for m in sent[1:]))


def test_decisions_go_through_as_id_yes_and_category(monkeypatch):
    got = []
    monkeypatch.setattr(desktop, "decide", lambda account, d: got.append((account, d)) or {"added": 1, "declined": 1})
    status, body = inbox("POST", "/decide", {"decisions": [{"id": "a", "add": True, "category": "Food"}, {"id": "b", "add": False}]})
    assert status == 200 and body["added"] == 1
    assert got == [("Asha", [("a", True, "Food"), ("b", False, None)])]


def test_unlinking_says_whether_the_phone_was_told(monkeypatch):
    monkeypatch.setattr(desktop, "unlink", lambda account, phone: False)
    assert inbox("POST", "/unlink", {"phone": "p1"}) == (200, {"view_of": "Asha", "phone_told": False})


def test_the_inbox_sheet_is_set_up_on_the_computer_only(monkeypatch):
    monkeypatch.setattr(one_login, "other_device", lambda: True)
    for method, path, body in (("POST", "/sheet", {"link": ""}), ("DELETE", "/sheet", None), ("POST", "/sheet/auto", {"on": True})):
        assert inbox(method, path, body)[0] == 403


def test_a_bad_inbox_sheet_link_is_a_400_and_a_failed_read_a_502(monkeypatch):
    monkeypatch.setattr(one_login, "other_device", lambda: False)
    monkeypatch.setattr(inbox_sheet, "link_sheet", raises(ValueError("That isn't a Google Sheets link.")))
    assert inbox("POST", "/sheet", {"link": "https://example.com"}) == (400, {"detail": "That isn't a Google Sheets link."})
    monkeypatch.setattr(inbox_sheet, "poll", raises(RuntimeError("HTTP 503 from Google")))
    status, body = inbox("POST", "/sheet/check")
    assert status == 502 and "Couldn't read the inbox Sheet" in body["detail"]
    assert "503" not in body["detail"]  # Google's own error stays out of the page


def test_without_a_link_the_inbox_sheet_is_made(monkeypatch):
    monkeypatch.setattr(one_login, "other_device", lambda: False)
    made = []
    monkeypatch.setattr(inbox_sheet, "make_sheet", made.append)
    monkeypatch.setattr(inbox_sheet, "settings_for", lambda account: {"sheet": "made"})
    assert inbox("POST", "/sheet", {"link": "  "}) == (200, {"sheet": "made"})
    assert made == ["Asha"]


# ---------- the phone's side: /api/phone_queue ----------

TXN = {"date": "2026-12-30", "description": "Chai", "amount": 20, "transaction_type": "Expense", "category": "Food"}


@pytest.mark.parametrize("error,status", [
    (LookupError("No profile Work here."), 404), (OverflowError("The queue is full: send it first."), 409),
    (ValueError("Pick a category of that profile."), 422),
])
def test_adding_to_the_queue_says_why_it_could_not(monkeypatch, error, status):
    monkeypatch.setattr(entry, "add", raises(error))
    assert phone("POST", "", {"profile": "Home", "transaction": TXN}) == (status, {"detail": str(error)})
    monkeypatch.setattr(entry, "change", raises(error))
    assert phone("POST", "/change", {"profile": "Home", "transaction_id": "TXN-1"}) == (status, {"detail": str(error)})


def test_an_edit_goes_with_its_date_as_text(monkeypatch):
    got = []
    monkeypatch.setattr(entry, "change", lambda account, profile, tid, after: got.append((profile, tid, after)))
    after = {"date": "2026-12-02", "description": "Chai", "amount": 25, "category": "Food"}
    assert phone("POST", "/change", {"profile": "Home", "transaction_id": "TXN-1", "after": after})[0] == 200
    assert got == [("Home", "TXN-1", after)]


def test_a_due_payment_already_answered_is_a_409(monkeypatch):
    monkeypatch.setattr(entry, "answer_due", raises(LookupError("Already in this month.")))
    assert phone("POST", "/due", {"profile": "Home", "key": "rent", "add": True}) == (409, {"detail": "Already in this month."})


def test_looking_for_the_desktop_needs_one_linked_first(monkeypatch):
    monkeypatch.setattr(host, "status", lambda: {"desktop": ""})
    assert phone("POST", "/search", {"on": True}) == (409, {"detail": "Link a desktop in the phone app first."})
    monkeypatch.setattr(host, "status", lambda: {"desktop": "Desk"})
    monkeypatch.setattr(host, "switch_on", raises(ValueError("Wi-Fi is off.")))
    assert phone("POST", "/search", {"on": True}) == (409, {"detail": "Wi-Fi is off."})


def test_the_queue_file_is_made_then_handed_over(monkeypatch, tmp_path):
    monkeypatch.setattr("app.core.paths.QUEUE_FILES", tmp_path / "queue-files")
    assert phone("GET", "/file") == (404, {"detail": "Make the file first."})
    monkeypatch.setattr(host, "queue_file", raises(LookupError("Nothing to send.")))
    assert phone("POST", "/file") == (409, {"detail": "Nothing to send."})
    monkeypatch.setattr(host, "queue_file", lambda account: b"sealed-bytes")
    status, body = phone("POST", "/file")
    assert status == 200 and body["name"].startswith("budget-queue-") and body["name"].endswith(".btq")


def test_what_the_desktop_has_can_only_be_declined_there(monkeypatch):
    monkeypatch.setattr(queue, "remove", lambda account, item_id: False)
    assert phone("POST", "/q1/remove") == (409, {"detail": "The desktop already has that one. Decline it there."})


def test_an_unknown_profile_has_no_usual_category(monkeypatch):
    monkeypatch.setattr(entry, "usual_category", raises(LookupError("No profile Work here.")))
    assert phone("GET", "/category?profile=Work&description=Chai") == (404, {"detail": "No profile Work here."})
