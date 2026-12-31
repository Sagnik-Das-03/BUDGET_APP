"""The phone inbox Sheet (app/phone_link/inbox_sheet.py): the phone's entries
over the internet, on fake Sheets."""
import json

import pytest

from app.phone_link import desktop, inbox, inbox_sheet, queue
from app.phone_link.store import JsonFile
from app.security import keys
from tests.fakes import FakeGoogleSheetsService
from tests.test_phone_link import coffee, desk  # noqa: F401 - the desk fixture

SHEET = "inbox-sheet-id-0123456789abcdef"


@pytest.fixture()
def phone_sheet(tmp_path, monkeypatch, desk):  # noqa: F811
    """Asha's inbox Sheet, read with a fake writer; the reader is the phone's key."""
    fakes = {"writer": FakeGoogleSheetsService(), "reader": FakeGoogleSheetsService()}
    fakes["reader"].values = fakes["writer"].values  # one Sheet, two keys
    monkeypatch.setattr(inbox_sheet, "registry", desk)
    monkeypatch.setattr(inbox_sheet, "_file", JsonFile(tmp_path / "inbox_sheets.json", {"accounts": {}}))
    monkeypatch.setattr(inbox_sheet, "_client", lambda account, role: fakes.get(role))
    inbox_sheet._update("Asha", sheet=SHEET)
    return fakes


def row(item_id, profile="Asha-HDFC", sheet="s1", account="Asha", **changes):
    return [item_id, account, profile, sheet, json.dumps(coffee(**changes)), "2026-12-01T10:00:00", "", ""]


def put(fakes, *rows):
    fakes["writer"].values[inbox_sheet.TAB] = [inbox_sheet.HEADER, *rows]


def answers(fakes):
    return {r[0]: (r + [""] * 8)[inbox_sheet.ANSWER_COLUMN] for r in fakes["writer"].values[inbox_sheet.TAB][1:]}


def test_new_rows_wait_in_the_phone_queue_and_the_answer_goes_back(phone_sheet):
    put(phone_sheet, row("a" * 32))
    assert inbox_sheet.poll("Asha") == {"new": 1, "added": 0}
    assert [i["id"] for i in inbox.waiting_for("Asha")["items"]] == ["a" * 32]
    assert answers(phone_sheet) == {"a" * 32: ""}  # not answered yet

    desktop.decide("Asha", [("a" * 32, True, None)])
    inbox_sheet.poll("Asha")
    assert answers(phone_sheet) == {"a" * 32: "added"}
    assert inbox.answers_for({"a" * 32}) == {}  # done here once the Sheet has the answer
    assert inbox_sheet.poll("Asha") == {"new": 0, "added": 0}  # and never comes back


def test_a_row_for_another_accounts_profile_is_declined(phone_sheet):
    # The phone's key can write anything into the Sheet; Ravi's profile isn't Asha's, whatever the row says.
    put(phone_sheet, row("b" * 32, profile="Ravi", sheet="s3"), row("c" * 32, profile="Nobody", sheet="zz"), ["junk"])
    assert inbox_sheet.poll("Asha")["new"] == 0
    assert inbox.waiting_for("Asha")["items"] == [] and inbox.waiting_for("Ravi")["items"] == []
    assert answers(phone_sheet) == {"b" * 32: "declined", "c" * 32: "declined", "junk": ""}


def test_accepting_automatically_leaves_a_likely_duplicate_waiting(phone_sheet):
    inbox_sheet.set_auto("Asha", True)
    put(phone_sheet, row("d" * 32))
    assert inbox_sheet.poll("Asha")["added"] == 1
    put(phone_sheet, *phone_sheet["writer"].values[inbox_sheet.TAB][1:], row("e" * 32))  # the same coffee again
    assert inbox_sheet.poll("Asha") == {"new": 1, "added": 0}
    assert answers(phone_sheet) == {"d" * 32: "added", "e" * 32: ""}
    assert [i["id"] for i in inbox.waiting_for("Asha")["items"]] == ["e" * 32]


def test_linking_a_sheet_checks_both_keys_can_write(phone_sheet, monkeypatch):
    def refuses(*_args):
        raise PermissionError("not shared")

    monkeypatch.setattr(phone_sheet["reader"], "update_rows", refuses)
    with pytest.raises(ValueError, match="reader key can't edit"):
        inbox_sheet.link_sheet("Ravi", f"https://docs.google.com/spreadsheets/d/{SHEET}/edit")
    assert inbox_sheet.sheet_id("Ravi") is None
    with pytest.raises(ValueError, match="isn't a Google Sheets link"):
        inbox_sheet.link_sheet("Ravi", "https://example.com")
    assert inbox_sheet._id_in(f"  {SHEET}\n") == SHEET  # the bare id, pasted with spaces

    monkeypatch.setattr(phone_sheet["reader"], "update_rows", phone_sheet["writer"].update_rows)
    inbox_sheet.link_sheet("Ravi", f"https://docs.google.com/spreadsheets/d/{SHEET}/edit")
    assert inbox_sheet.sheet_id("Ravi") == SHEET
    assert phone_sheet["writer"].values[inbox_sheet.TAB][0] == inbox_sheet.HEADER


def test_a_signed_in_account_gets_one_made_and_shared_with_the_phones_key(phone_sheet, desk, monkeypatch):  # noqa: F811
    monkeypatch.setattr(desk, "google_way", lambda account: "signin")
    monkeypatch.setattr(keys, "email", lambda path: "reader@example.iam.gserviceaccount.com" if path else None)
    monkeypatch.setattr(keys, "account_key", lambda account, role: "reader.json")
    made = inbox_sheet.make_sheet("Ravi")
    assert made["sheet"] == "fake-spreadsheet-1"
    assert phone_sheet["writer"].shares == [("fake-spreadsheet-1", "reader@example.iam.gserviceaccount.com", "writer")]
    inbox_sheet.share_with_reader("Ravi")
    assert len(phone_sheet["writer"].shares) == 1  # once
    assert phone_sheet["writer"].find_spreadsheets("Budget Tracker - Ravi inbox") == ["fake-spreadsheet-1"]  # the phone's search
    inbox_sheet.unlink("Ravi")  # renamed, so a phone looking by name can't pick an inbox nobody reads
    assert phone_sheet["writer"].find_spreadsheets("Budget Tracker - Ravi inbox") == []
    with pytest.raises(ValueError, match="makes its inbox Sheet"):
        inbox_sheet.link_sheet("Ravi", SHEET)


def test_the_phone_is_told_which_sheet_to_add_to(phone_sheet):
    sent = keys.for_phone(["Asha", "Ravi"])["registry"]["accounts"]
    assert {a["username"]: a.get("inbox") for a in sent} == {"Asha": SHEET, "Ravi": None}


def test_the_phone_queue_posts_once_and_closes_on_the_answer(tmp_path, monkeypatch):
    monkeypatch.setattr(queue, "_file", JsonFile(tmp_path / "queue.json", {"items": []}))
    item = queue.add("Asha", "Asha-HDFC", "s1", coffee())
    assert queue.to_post("Asha") == []  # not sent yet
    queue.send("Asha")
    assert [i["id"] for i in queue.to_post("Asha")] == [item["id"]] and queue.to_post("Ravi") == []
    queue.mark_posted({item["id"]})
    assert queue.to_post("Asha") == []
    assert queue.answer({item["id"]: "nonsense"}) == 0
    assert queue.answer({item["id"]: "added"}) == 1
    assert [i["state"] for i in queue.items_for("Asha")] == ["added"]
