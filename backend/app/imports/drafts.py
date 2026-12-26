"""The import being reviewed, kept in the profile's database (ImportDraft):
saved as soon as the file is read, so leaving the page, a reload or a closed
browser loses nothing, and it can be added a page at a time.

The preview stream fills in the AI's categories batch by batch while the
person may already be ticking rows and picking categories, from another
request: every change re-reads the draft under one lock, and the AI never
overwrites a category the person chose ("guessing" is cleared by either)."""
import json
import threading
from typing import Iterable, Optional

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models.imports import ImportDraft

_lock = threading.Lock()
_stopping: set[int] = set()  # drafts whose categorizing was asked to stop


def current(session: Session) -> Optional[ImportDraft]:
    return session.scalar(select(ImportDraft).order_by(ImportDraft.id.desc()))


def start(session: Session, *, file_name: str, kind: str, account: Optional[str], skipped_rows: int,
          rows: list[dict]) -> int:
    """Replaces the profile's draft with this file's rows; its id."""
    with _lock:
        session.execute(delete(ImportDraft))
        draft = ImportDraft(file_name=file_name[:255], kind=kind[:64], account=account, remembered=account,
                            skipped_rows=skipped_rows, total_rows=len(rows), rows=json.dumps(rows, default=str))
        session.add(draft)
        session.commit()
        return draft.id


def _edit(session: Session, draft_id: Optional[int], change) -> Optional[ImportDraft]:
    """Re-reads the draft, lets `change(draft, rows)` edit its rows, saves them."""
    with _lock:
        session.expire_all()
        draft = session.get(ImportDraft, draft_id) if draft_id is not None else current(session)
        if draft is None:
            return None
        rows = json.loads(draft.rows)
        change(draft, rows)
        draft.rows = json.dumps(rows, default=str)
        session.commit()
        return draft


def guessed(session: Session, draft_id: int, categories: dict[str, str], done: bool = False) -> None:
    """The AI's categories for rows still waiting for one; `done`: no more are coming."""
    def change(_, rows):
        for r in rows:
            if r["guessing"]:
                key = r["row"]["row_key"]
                if key in categories:
                    r["category"] = categories[key]
                if done:
                    r["guessing"] = False
    _edit(session, draft_id, change)


def edit(session: Session, *, account: Optional[str] = None, rows: Iterable[dict] = ()) -> Optional[ImportDraft]:
    """The person's ticks, categories and account."""
    wanted = {r["row_key"]: r for r in rows}

    def change(draft, all_rows):
        if account is not None:
            draft.account = account
        for r in all_rows:
            mine = wanted.get(r["row"]["row_key"])
            if mine is None:
                continue
            if mine.get("selected") is not None:
                r["selected"] = bool(mine["selected"])
            if mine.get("category"):
                r["category"], r["guessing"] = mine["category"], False
    return _edit(session, None, change)


def take(session: Session, keys: set[str]) -> list[dict]:
    """Takes these rows out (added or dropped) and keeps them as the page to
    undo; then the caller adds what it adds, calls added() and commits. An
    emptied draft stays until it's closed, so its last page can be undone."""
    with _lock:
        draft = current(session)
        if draft is None:
            return []
        rows = json.loads(draft.rows)
        taken = [(i, r) for i, r in enumerate(rows) if r["row"]["row_key"] in keys]
        if not taken:  # a page sent again: the page before stays the one to undo
            return []
        draft.rows = json.dumps([r for r in rows if r["row"]["row_key"] not in keys], default=str)
        draft.undo = json.dumps({"ids": [], "rows": taken}, default=str)
        return [r for _, r in taken]


def added(session: Session, ids: list[str]) -> None:
    """The transactions the page just taken made: undo() deletes them."""
    draft = current(session)
    if draft is not None and draft.undo:
        draft.undo = json.dumps({**json.loads(draft.undo), "ids": ids})


def undo(session: Session, delete_transaction) -> Optional[dict]:
    """Takes back the last page: its transactions go to the Trash and its rows
    return where they were, ticks and categories as they were. One step only."""
    with _lock:
        session.expire_all()
        draft = current(session)
        if draft is None or not draft.undo:
            return None
        last = json.loads(draft.undo)
        removed = sum(1 for tid in last["ids"] if delete_transaction(tid))
        rows = json.loads(draft.rows)
        for i, r in last["rows"]:  # ascending, so each lands where it was
            rows.insert(i, r)
        draft.rows, draft.undo = json.dumps(rows, default=str), None
        session.commit()
        return {"removed": removed, "restored": len(last["rows"])}


def discard(session: Session) -> None:
    with _lock:
        draft = current(session)
        if draft is not None:
            _stopping.add(draft.id)  # a stream still categorizing it stops too
            session.delete(draft)
            session.commit()


def stop(session: Session) -> None:
    """The AI's categorizing stops after the batch it's on; the rows stay."""
    draft = current(session)
    if draft is not None:
        _stopping.add(draft.id)


def stopping(draft_id: int) -> bool:
    return draft_id in _stopping


def view(draft: Optional[ImportDraft]) -> Optional[dict]:
    if draft is None:
        return None
    rows = json.loads(draft.rows)
    return {"id": draft.id, "file_name": draft.file_name, "kind": draft.kind, "account": draft.account,
            "remembered": draft.remembered, "skipped_rows": draft.skipped_rows, "total_rows": draft.total_rows,
            "created_at": draft.created_at, "guessing": sum(1 for r in rows if r["guessing"]), "rows": rows,
            "can_undo": len(json.loads(draft.undo)["ids"]) if draft.undo else 0}
