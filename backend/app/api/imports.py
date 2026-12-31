import json
from collections import Counter
import logging
import re
from datetime import date as date_type
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.pydantic_compat import list_field, model_to_dict
from app.core.db import get_session
from app.core.descriptions import short as short_description
from app.imports import drafts, memory
from app.money import renames
from app.imports.statements import ParseResult, StatementError, read_statement
from app.llm.router import llm_router
from app.models import TransactionSource, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.dashboard.calculations import refund_categories
from app.schemas import ImportCommitIn, ImportCommitOut, ImportPreviewOut, ImportRowOut
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/imports", tags=["imports"])
logger = logging.getLogger("budget_tracker.imports")

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB is generous for a personal bank-statement CSV

# How many low-confidence descriptions go into one LLM call - a personal
# bank statement's "regex couldn't place this" rows are usually a small
# minority, and keeping each call's prompt/output modest keeps a small
# quantized model reliable; import latency isn't a concern worth trading
# accuracy for here, so there's no cap on how many BATCHES a preview runs.
LLM_CATEGORIZE_BATCH_SIZE = 20
LUMPED_MIN = 6  # different descriptions in a batch before _lumped judges it
LUMPED_SHARE = 0.7
# A bank books a payment a day or two after you typed it in; PhonePe and the
# bank can differ by a day too.
MATCH_DAYS = 3
# Moving money into UPI Lite (or back) is your own money: the payments made from it count.
UPI_LITE_RE = re.compile(r"\bupi\s*[-/]?\s*lite\b", re.IGNORECASE)
REFUND_RE = re.compile(r"\b(?:refund(?:ed)?|revers(?:al|ed)|returned|cash\s?back)\b", re.IGNORECASE)


def _refund_guess(tx_repo: TransactionRepository, description: str, refund_names: set[str]) -> Optional[str]:
    """Money back from a shop you spend at ("From Flipkart", "Zomato refund"):
    that shop's category, where it counts as a refund. From a person it stays
    income unless the words say refund: who paid you back can't be told."""
    merchant = re.sub(r"^(?:received\s+)?from\s+", "", REFUND_RE.sub("", description), flags=re.IGNORECASE).strip(" -:/")
    category = tx_repo.category_for_description(merchant) if merchant else None
    if category in refund_names and (category != "Other" or REFUND_RE.search(description)):
        return category
    return None


def _llm_categorize_batch(descriptions: list[str], categories: list[str]) -> Optional[list[Optional[str]]]:
    """Best-effort batched categorization for descriptions the regex rules in
    statements/common.py couldn't confidently place (fell back to "Other") and that
    don't already match a prior transaction's category either. Returns None
    (caller keeps each row's existing "Other" guess) if the model is
    unavailable or the call fails outright - a missed AI guess during import
    is never worse than the harmless default it would have replaced, but a
    raised exception here must never break the whole import. A per-row None
    inside the returned list means that one row's guess didn't land (wrong
    length would be a whole-batch failure instead - see the length check)."""
    if not llm_router.ready("categorize") or not categories:
        return None
    # Each description once: the same shop can't come back as two things.
    asked = list(dict.fromkeys(descriptions))
    guesses = _ask_categories(asked, categories)
    if guesses is None or _lumped(guesses):
        return None
    by_description = dict(zip(asked, guesses))
    return [by_description[d] for d in descriptions]


def _lumped(guesses: list[Optional[str]]) -> bool:
    """A small model sometimes answers one category for nearly a whole batch
    of different shops and people (a statement once came back as runs of
    "Travel" and "Recharges"). Such a batch is thrown out: its rows keep
    "Other" for the person to pick, which is better than a wrong guess that
    looks right."""
    named = [g for g in guesses if g]
    if len(named) < LUMPED_MIN:
        return False
    top, count = Counter(named).most_common(1)[0]
    if count / len(named) >= LUMPED_SHARE:
        logger.warning("Batch LLM categorization put %d of %d different descriptions in %r - discarding",
                       count, len(named), top)
        return True
    return False


def _ask_categories(descriptions: list[str], categories: list[str]) -> Optional[list[Optional[str]]]:
    schema = {
        "type": "object",
        "properties": {
            "categories": {
                "type": "array",
                "items": {"type": "string", "enum": categories},
                "minItems": len(descriptions),
                "maxItems": len(descriptions),
            },
        },
        "required": ["categories"],
        "additionalProperties": False,
    }
    numbered = "\n".join(f"{i + 1}. {d}" for i, d in enumerate(descriptions))
    prompt = (
        f"Transactions:\n{numbered}\n\n"
        f"Assign each of the {len(descriptions)} transactions above, in the same order, "
        "its single best-matching category."
    )
    try:
        result = llm_router.complete_json(
            "categorize", prompt,
            system_message="You categorize personal-finance transactions into one of a fixed set of categories.",
            schema=schema,
            max_output_tokens=20 * len(descriptions) + 20,
        )
        guesses = result.get("categories")
        if not isinstance(guesses, list) or len(guesses) != len(descriptions):
            logger.warning("Batch LLM categorization returned %d guesses for %d rows - discarding",
                            len(guesses) if isinstance(guesses, list) else 0, len(descriptions))
            return None
        return [g if g in categories else None for g in guesses]
    except Exception:
        logger.exception("Batch LLM categorization failed for %d rows - keeping regex guesses", len(descriptions))
        return None


def _stream_preview(result: ParseResult, session: Session, file_name: str = ""):
    """NDJSON event generator: one JSON object per line, so the frontend can
    show a real, live progress bar for the slow part (batched LLM calls)
    instead of a blind wait - a personal bank statement's regex/exact-match
    tiers below are effectively instant, but however many rows are left over
    for the LLM can take a real, visible while (see LLM_CATEGORIZE_BATCH_SIZE).
    A plain sync generator, not async - Starlette's StreamingResponse runs it
    via iterate_in_threadpool, so the blocking LLM calls inside don't stall
    the event loop for other requests meanwhile."""
    tx_repo = TransactionRepository(session)

    # Three tiers, cheapest/most-confident first:
    #   1. A prior transaction with this exact description already tells us
    #      its real category - more reliable than any guess, and free.
    #   2. The regex rules in statements/common.py found a confident match (anything
    #      but the "Other" catch-all, which just means no rule fired).
    #   3. Neither - batched through the local LLM, since a wrong "Other"
    #      default is worth spending real time to improve during import.
    # Names given by bulk rename first: what the rows are filed under follows from them.
    known = renames.rules(session)
    for row in result.rows:
        row.description = renames.apply(session, row.description, known)
    guesses: list[str] = []
    unresolved: list[int] = []
    income = CategoryRepository(session).income_category()
    income_name = income.name if income else ""
    # Last statement's rows, by their words: reference numbers change every time.
    remembered = memory.categories_by_words(session)
    all_categories = {c.id: c for c in CategoryRepository(session).list(include_inactive=True)}
    refund_names = {all_categories[i].name for i in refund_categories(session, all_categories)}
    for row in result.rows:
        exact = (tx_repo.category_for_description(row.description)
                 or remembered.get((row.transaction_type, memory.words(row.description))))
        if row.transaction_type == "Income":
            chosen = exact if exact and exact != income_name else None  # what you filed it under before wins
            guesses.append(chosen or _refund_guess(tx_repo, row.description, refund_names) or exact or income_name)
            continue
        guesses.append(exact or row.category_guess)
        if not exact and row.category_guess == "Other":
            unresolved.append(len(guesses) - 1)

    # Saved before the slow part: the rows show (and can be ticked) at once,
    # and nothing is lost if the page is left. The AI fills in the rest.
    matched = _match_existing(tx_repo, result.rows)
    remembered_account = memory.account_for(session, result.kind)
    waiting = {result.rows[i].row_key for i in unresolved}
    out_rows = [_out_row(row, guess, matched) for row, guess in zip(result.rows, guesses)]
    draft_id = drafts.start(
        session, file_name=file_name, kind=result.kind, account=remembered_account, skipped_rows=result.skipped_rows,
        rows=[{"row": model_to_dict(r), "selected": not r.is_duplicate and not r.leave_out, "category": r.category_guess,
               "guessing": r.row_key in waiting} for r in out_rows])

    yield json.dumps({"type": "start", "total_rows": len(result.rows), "unresolved": len(unresolved),
                      "draft": draft_id}) + "\n"

    if unresolved:
        # The income category is excluded here: these rows are already known
        # Expense-type (income rows go to the income category up front and
        # never reach this tier), so
        # offering it as a pickable category just invites the model to
        # mislabel an expense as income. Mirrors the regex rules' own
        # Income/Expense split, which never lets a pattern match into Income.
        categories = [c.name for c in CategoryRepository(session).choosable() if not c.is_income]
        processed = 0
        for start in range(0, len(unresolved), LLM_CATEGORIZE_BATCH_SIZE):
            batch_indices = unresolved[start:start + LLM_CATEGORIZE_BATCH_SIZE]
            if drafts.stopping(draft_id):
                yield json.dumps({"type": "stopped", "processed": processed, "total": len(unresolved)}) + "\n"
                break
            batch_guesses = _llm_categorize_batch([result.rows[i].description for i in batch_indices], categories)
            if batch_guesses is not None:
                for idx, guess in zip(batch_indices, batch_guesses):
                    if guess:
                        guesses[idx] = guess
                drafts.guessed(session, draft_id, {result.rows[i].row_key: g
                                                   for i, g in zip(batch_indices, batch_guesses) if g})
            processed += len(batch_indices)
            yield json.dumps({"type": "progress", "processed": processed, "total": len(unresolved)}) + "\n"
    drafts.guessed(session, draft_id, {}, done=True)

    out_rows = [_out_row(row, guess, matched) for row, guess in zip(result.rows, guesses)]
    preview = ImportPreviewOut(rows=out_rows, skipped_rows=result.skipped_rows, detected_columns=result.detected_columns,
                               kind=result.kind, account=remembered_account)
    # default=str (not pydantic's mode="json", which v1 doesn't support)
    # handles the date fields inside `rows` under either pydantic version.
    yield json.dumps({"type": "done", **model_to_dict(preview)}, default=str) + "\n"


def _out_row(row, category_guess: str, matched: dict[str, str]) -> ImportRowOut:
    twin = matched.get(row.row_key)
    return ImportRowOut(
        row_key=row.row_key, date=row.date, description=row.description, amount=row.amount,
        short_description=short_description(row.description, row.transaction_type),
        transaction_type=row.transaction_type, category_guess=category_guess,
        is_duplicate=twin is not None, duplicate_of=twin,
        leave_out=row.leave_out or ("UPI Lite top-up" if UPI_LITE_RE.search(row.description) else ""),
    )


def _match_existing(tx_repo: TransactionRepository, rows) -> dict[str, str]:
    """row_key -> the transaction it's already in the app as. Each one counts
    for one row only: two ₹20 payments on a day with one typed in leave the
    other to add. Same day first, then up to MATCH_DAYS apart, closest first,
    so a nearby row can't take the one that was booked on its day."""
    matched: dict[str, str] = {}
    taken: set[str] = set()
    for days in (0, MATCH_DAYS):
        for row in rows:
            if row.row_key in matched:
                continue
            found = [t for t in tx_repo.find_duplicates(date=row.date, amount=row.amount,
                                                       transaction_type=row.transaction_type, days=days)
                     if t.transaction_id not in taken]
            if found:
                twin = min(found, key=lambda t: (abs((t.date - row.date).days), t.transaction_id))
                matched[row.row_key] = twin.transaction_id
                taken.add(twin.transaction_id)
    return matched


@router.post("/preview")
def preview(file: UploadFile = File(...), session: Session = Depends(get_session)):
    # Sync def, not async - FastAPI runs this in its threadpool instead of
    # the event loop (`file.file.read()` is UploadFile's underlying sync file
    # object; `await file.read()` isn't available outside an async def).
    # Read one byte past the limit, never the whole upload, so a huge file
    # can't fill the memory before it is refused.
    content = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File too large (max 5 MB)")
    try:
        result = read_statement(file.filename or "", content)
    except StatementError as exc:
        raise HTTPException(400, str(exc))
    return StreamingResponse(_stream_preview(result, session, file.filename or ""), media_type="application/x-ndjson")


@router.post("/commit", response_model=ImportCommitOut)
def commit_rows(payload: ImportCommitIn, session: Session = Depends(get_session)):
    if not payload.rows:
        raise HTTPException(400, "No rows to import")

    cat_repo = CategoryRepository(session)
    acct_repo = AccountRepository(session)
    tx_repo = TransactionRepository(session)

    created_ids, known = [], renames.rules(session)
    for row in payload.rows:
        category = cat_repo.add(row.category)
        account = acct_repo.resolve(row.account)
        txn = tx_repo.create(
            date=row.date, description=renames.apply(session, row.description, known), amount=row.amount,
            transaction_type=TransactionType(row.transaction_type), category=category, account=account,
            source=TransactionSource.legacy_import,
        )
        created_ids.append(txn.transaction_id)

    memory.remember_account(session, payload.kind, payload.rows[0].account)
    session.commit()
    return ImportCommitOut(created_count=len(created_ids), transaction_ids=created_ids)


# ---------- the import being reviewed (app/imports/drafts.py) ----------

@router.get("/draft")
def get_draft(session: Session = Depends(get_session)):
    """The profile's import being reviewed, or null."""
    return drafts.view(drafts.current(session))


class DraftRowChange(BaseModel):
    row_key: str = Field(max_length=64)
    selected: Optional[bool] = None
    category: Optional[str] = Field(default=None, max_length=64)


class DraftChange(BaseModel):
    account: Optional[str] = Field(default=None, max_length=120)
    rows: list[DraftRowChange] = list_field(default_factory=list, max_len=5000)


@router.patch("/draft")
def change_draft(payload: DraftChange, session: Session = Depends(get_session)):
    """Ticks, categories and the account, saved as they're changed."""
    draft = drafts.edit(session, account=payload.account, rows=[model_to_dict(r) for r in payload.rows])
    if draft is None:
        raise HTTPException(404, "There's no import being reviewed.")
    return {"ok": True}


@router.delete("/draft")
def discard_draft(session: Session = Depends(get_session)):
    drafts.discard(session)
    return {"ok": True}


@router.post("/draft/stop")
def stop_draft(session: Session = Depends(get_session)):
    """Stops the AI's categorizing after the batch it's on; the rows keep the categories they have."""
    drafts.stop(session)
    return {"ok": True}


class DraftAdd(BaseModel):
    row_key: str = Field(max_length=64)
    category: str = Field(min_length=1, max_length=64)


class DraftCommit(BaseModel):
    add: list[DraftAdd] = list_field(default_factory=list, max_len=5000)
    drop: list[str] = list_field(default_factory=list, max_len=5000)


@router.post("/draft/commit", response_model=ImportCommitOut)
def commit_draft(payload: DraftCommit, session: Session = Depends(get_session)):
    """One page: adds the rows in `add` with the category shown, takes them and
    those in `drop` out of the draft, in one transaction."""
    draft = drafts.current(session)
    if draft is None:
        raise HTTPException(404, "There's no import being reviewed.")
    account_name, kind = draft.account, draft.kind
    chosen = {a.row_key: a.category for a in payload.add}
    taken = drafts.take(session, set(chosen) | set(payload.drop))
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    account = acct_repo.resolve(account_name)
    created_ids = []
    for r in taken:
        key = r["row"]["row_key"]
        if key not in chosen:
            continue
        row = r["row"]
        txn = tx_repo.create(
            date=date_type.fromisoformat(str(row["date"])), description=row["description"], amount=row["amount"],
            transaction_type=TransactionType(row["transaction_type"]), category=cat_repo.add(chosen[key]),
            account=account, source=TransactionSource.legacy_import,
        )
        created_ids.append(txn.transaction_id)
    if taken:
        drafts.added(session, created_ids)
    if created_ids:
        memory.remember_account(session, kind, account_name)
    session.commit()
    return ImportCommitOut(created_count=len(created_ids), transaction_ids=created_ids)


@router.post("/draft/undo")
def undo_draft_page(session: Session = Depends(get_session)):
    """Takes back the last page added: drafts.undo."""
    tx_repo = TransactionRepository(session)

    def delete(transaction_id: str) -> bool:
        txn = tx_repo.get_by_transaction_id(transaction_id)
        return bool(txn and txn.deleted_at is None and tx_repo.soft_delete(transaction_id))
    out = drafts.undo(session, delete)
    if out is None:
        raise HTTPException(404, "There's nothing to undo.")
    return out
