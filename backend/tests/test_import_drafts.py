"""An import is kept in the profile while it's reviewed: saved before the slow
AI part, added a page at a time, and never lost by leaving the page."""
import json

import pytest

from sqlalchemy import select

from app.api import imports as api
from app.imports import drafts
from app.imports.statements import phonepe
from app.models import Transaction

TEXT = "Date,Transaction Details,Type,Amount,UTR No\n" + "".join(
    f"{d:02d}/11/2026,Paid to Shop {d},DEBIT,{10 + d},{d}\n" for d in range(1, 8))


def _run(session, stream):
    return [json.loads(line) for line in stream]


def test_rows_are_saved_before_the_ai_and_filled_in_as_it_goes(session, monkeypatch):
    seen = []

    def ai(descriptions, categories):
        # While the AI works, the rows are already there to tick.
        seen.append(len(drafts.view(drafts.current(session))["rows"]))
        return ["Food"] * len(descriptions)
    monkeypatch.setattr(api, "_llm_categorize_batch", ai)
    monkeypatch.setattr(api, "LLM_CATEGORIZE_BATCH_SIZE", 3)
    events = _run(session, api._stream_preview(phonepe.read_csv(TEXT), session, "phonepe.csv"))
    assert events[0]["type"] == "start" and events[0]["draft"]
    assert seen and all(n == 7 for n in seen)
    draft = drafts.view(drafts.current(session))
    assert draft["file_name"] == "phonepe.csv" and draft["guessing"] == 0
    assert {r["category"] for r in draft["rows"]} == {"Food"}


def test_the_ai_never_overwrites_a_category_you_picked(session, monkeypatch):
    def ai(descriptions, categories):
        # The person picks one while the AI is busy with the batch.
        first = drafts.view(drafts.current(session))["rows"][0]["row"]["row_key"]
        drafts.edit(session, rows=[{"row_key": first, "category": "Travel", "selected": False}])
        return ["Food"] * len(descriptions)
    monkeypatch.setattr(api, "_llm_categorize_batch", ai)
    _run(session, api._stream_preview(phonepe.read_csv(TEXT), session))
    rows = drafts.view(drafts.current(session))["rows"]
    assert (rows[0]["category"], rows[0]["selected"]) == ("Travel", False)
    assert {r["category"] for r in rows[1:]} == {"Food"}


def test_stop_leaves_the_rows_with_what_they_have(session, monkeypatch):
    calls = []

    def ai(descriptions, categories):
        calls.append(1)
        drafts.stop(session)
        return ["Food"] * len(descriptions)
    monkeypatch.setattr(api, "_llm_categorize_batch", ai)
    monkeypatch.setattr(api, "LLM_CATEGORIZE_BATCH_SIZE", 3)
    events = _run(session, api._stream_preview(phonepe.read_csv(TEXT), session))
    assert len(calls) == 1 and any(e["type"] == "stopped" for e in events)
    draft = drafts.view(drafts.current(session))
    assert len(draft["rows"]) == 7 and draft["guessing"] == 0
    assert [r["category"] for r in draft["rows"]][:3] == ["Food"] * 3


def test_a_page_adds_the_ticked_drops_the_rest_and_keeps_the_others(session, monkeypatch):
    monkeypatch.setattr(api, "_llm_categorize_batch", lambda d, c: None)
    _run(session, api._stream_preview(phonepe.read_csv(TEXT), session))
    keys = [r["row"]["row_key"] for r in drafts.view(drafts.current(session))["rows"]]
    out = api.commit_draft(api.DraftCommit(add=[api.DraftAdd(row_key=keys[0], category="Food")], drop=[keys[1]]), session)
    assert out.created_count == 1
    assert [t.description for t in session.scalars(select(Transaction))] == ["Shop 1"]
    assert [r["row"]["row_key"] for r in drafts.view(drafts.current(session))["rows"]] == keys[2:]  # for later
    api.commit_draft(api.DraftCommit(add=[api.DraftAdd(row_key=k, category="Food") for k in keys[2:]]), session)
    assert drafts.view(drafts.current(session))["rows"] == []  # all done: kept until closed, for its undo
    assert session.scalar(select(Transaction).where(Transaction.description == "Shop 7")).category.name == "Food"


def test_a_row_is_never_added_twice(session, monkeypatch):
    """The same page sent twice (a double click, a retry) adds nothing the second time."""
    monkeypatch.setattr(api, "_llm_categorize_batch", lambda d, c: None)
    _run(session, api._stream_preview(phonepe.read_csv(TEXT), session))
    key = drafts.view(drafts.current(session))["rows"][0]["row"]["row_key"]
    page = api.DraftCommit(add=[api.DraftAdd(row_key=key, category="Food")])
    assert api.commit_draft(page, session).created_count == 1
    assert api.commit_draft(page, session).created_count == 0
    assert drafts.view(drafts.current(session))["can_undo"] == 1  # the retry didn't lose the undo


def test_undo_takes_back_the_last_page_and_puts_its_rows_back_as_they_were(session, monkeypatch):
    monkeypatch.setattr(api, "_llm_categorize_batch", lambda d, c: None)
    _run(session, api._stream_preview(phonepe.read_csv(TEXT), session))
    before = drafts.view(drafts.current(session))["rows"]
    keys = [r["row"]["row_key"] for r in before]
    api.commit_draft(api.DraftCommit(add=[api.DraftAdd(row_key=keys[0], category="Food")]), session)
    # The next page: one added with a category, one dropped, the rest kept.
    api.commit_draft(api.DraftCommit(add=[api.DraftAdd(row_key=keys[2], category="Travel")], drop=[keys[4]]), session)
    assert drafts.view(drafts.current(session))["can_undo"] == 1
    assert api.undo_draft_page(session) == {"removed": 1, "restored": 2}
    live = session.scalars(select(Transaction).where(Transaction.deleted_at.is_(None))).all()
    assert [t.description for t in live] == ["Shop 1"]  # the page before stays
    trashed = session.scalar(select(Transaction).where(Transaction.description == "Shop 3"))
    assert trashed.deleted_at is not None  # in the Trash, and gone from the Sheet on the next sync
    assert drafts.view(drafts.current(session))["rows"] == before[1:]  # where they were, as they were
    assert drafts.view(drafts.current(session))["can_undo"] == 0  # one step only
    with pytest.raises(api.HTTPException):
        api.undo_draft_page(session)


def test_undo_after_the_last_page_brings_the_review_back(session, monkeypatch):
    monkeypatch.setattr(api, "_llm_categorize_batch", lambda d, c: None)
    _run(session, api._stream_preview(phonepe.read_csv(TEXT), session))
    keys = [r["row"]["row_key"] for r in drafts.view(drafts.current(session))["rows"]]
    api.commit_draft(api.DraftCommit(add=[api.DraftAdd(row_key=k, category="Food") for k in keys]), session)
    api.undo_draft_page(session)
    assert len(drafts.view(drafts.current(session))["rows"]) == 7
    assert session.scalars(select(Transaction).where(Transaction.deleted_at.is_(None))).all() == []


def test_a_new_file_replaces_the_draft_and_discard_empties_it(session, monkeypatch):
    monkeypatch.setattr(api, "_llm_categorize_batch", lambda d, c: None)
    _run(session, api._stream_preview(phonepe.read_csv(TEXT), session, "first.csv"))
    _run(session, api._stream_preview(phonepe.read_csv(TEXT), session, "second.csv"))
    assert drafts.current(session).file_name == "second.csv"
    drafts.discard(session)
    assert api.get_draft(session) is None


def test_an_ai_batch_lumping_different_shops_together_is_thrown_out(monkeypatch):
    """A small model once filed a whole statement as runs of "Travel" and "Recharges"."""
    shops = ["Zomato", "Jio", "Blinkit", "Steam", "Rapido", "Flipkart", "Irctc", "Spencers"]
    monkeypatch.setattr(type(api.llm_router), "ready", lambda self, task: True)
    answers = {"lumped": ["Travel"] * 7 + ["Food-Order"]}
    monkeypatch.setattr(api.llm_router, "complete_json", lambda *a, **k: {"categories": answers["lumped"]})
    assert api._llm_categorize_batch(shops, ["Travel", "Food-Order"]) is None  # they keep "Other"
    # Asked once per description, answered per row: the same shop can't come back as two things.
    asked = []
    def one_each(task, prompt, **k):
        asked.append(prompt)
        return {"categories": ["Food-Order", "Recharges"]}
    monkeypatch.setattr(api.llm_router, "complete_json", one_each)
    assert api._llm_categorize_batch(["Zomato", "Jio", "Zomato"], ["Food-Order", "Recharges"]) == \
        ["Food-Order", "Recharges", "Food-Order"]
    assert "Assign each of the 2 transactions" in asked[0]
