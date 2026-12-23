import json
import logging
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.pydantic_compat import model_to_dict
from app.core.db import get_session
from app.imports import memory
from app.imports.csv_parser import CsvParseError, ParseResult, parse_csv
from app.imports.pdf_parser import PdfParseError, parse_pdf, parse_txt
from app.imports.post_parser import PostParseError, parse_post_pdf
from app.llm.router import llm_router
from app.models import TransactionSource, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import ImportCommitIn, ImportCommitOut, ImportPreviewOut, ImportRowOut

router = APIRouter(prefix="/api/imports", tags=["imports"])
logger = logging.getLogger("budget_tracker.imports")

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB is generous for a personal bank-statement CSV

# How many low-confidence descriptions go into one LLM call - a personal
# bank statement's "regex couldn't place this" rows are usually a small
# minority, and keeping each call's prompt/output modest keeps a small
# quantized model reliable; import latency isn't a concern worth trading
# accuracy for here, so there's no cap on how many BATCHES a preview runs.
LLM_CATEGORIZE_BATCH_SIZE = 20


def _llm_categorize_batch(descriptions: list[str], categories: list[str]) -> Optional[list[Optional[str]]]:
    """Best-effort batched categorization for descriptions the regex rules in
    csv_parser.py couldn't confidently place (fell back to "Other") and that
    don't already match a prior transaction's category either. Returns None
    (caller keeps each row's existing "Other" guess) if the model is
    unavailable or the call fails outright - a missed AI guess during import
    is never worse than the harmless default it would have replaced, but a
    raised exception here must never break the whole import. A per-row None
    inside the returned list means that one row's guess didn't land (wrong
    length would be a whole-batch failure instead - see the length check)."""
    if not llm_router.available or not categories:
        return None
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


def _stream_preview(result: ParseResult, session: Session):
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
    #   2. The regex rules in csv_parser.py found a confident match (anything
    #      but the "Other" catch-all, which just means no rule fired).
    #   3. Neither - batched through the local LLM, since a wrong "Other"
    #      default is worth spending real time to improve during import.
    guesses: list[str] = []
    unresolved: list[int] = []
    income = CategoryRepository(session).income_category()
    income_name = income.name if income else ""
    # Last statement's rows, by their words: reference numbers change every time.
    remembered = memory.categories_by_words(session)
    for row in result.rows:
        exact = (tx_repo.category_for_description(row.description)
                 or remembered.get((row.transaction_type, memory.words(row.description))))
        if row.transaction_type == "Income":
            guesses.append(exact or income_name)
            continue
        guesses.append(exact or row.category_guess)
        if not exact and row.category_guess == "Other":
            unresolved.append(len(guesses) - 1)

    yield json.dumps({"type": "start", "total_rows": len(result.rows), "unresolved": len(unresolved)}) + "\n"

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
            batch_guesses = _llm_categorize_batch([result.rows[i].description for i in batch_indices], categories)
            if batch_guesses is not None:
                for idx, guess in zip(batch_indices, batch_guesses):
                    if guess:
                        guesses[idx] = guess
            processed += len(batch_indices)
            yield json.dumps({"type": "progress", "processed": processed, "total": len(unresolved)}) + "\n"

    out_rows = []
    for row, category_guess in zip(result.rows, guesses):
        dupes = tx_repo.find_duplicates(date=row.date, amount=row.amount, transaction_type=row.transaction_type)
        out_rows.append(ImportRowOut(
            row_key=row.row_key, date=row.date, description=row.description, amount=row.amount,
            transaction_type=row.transaction_type, category_guess=category_guess,
            is_duplicate=bool(dupes), duplicate_of=dupes[0].transaction_id if dupes else None,
        ))
    preview = ImportPreviewOut(rows=out_rows, skipped_rows=result.skipped_rows, detected_columns=result.detected_columns,
                               kind=result.kind, account=memory.account_for(session, result.kind))
    # default=str (not pydantic's mode="json", which v1 doesn't support)
    # handles the date fields inside `rows` under either pydantic version.
    yield json.dumps({"type": "done", **model_to_dict(preview)}, default=str) + "\n"


@router.post("/csv/preview")
def preview_csv(file: UploadFile = File(...), session: Session = Depends(get_session)):
    # Sync def, not async - FastAPI runs this in its threadpool instead of
    # the event loop (`file.file.read()` is UploadFile's underlying sync file
    # object; `await file.read()` isn't available outside an async def).
    content = file.file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File too large (max 5 MB)")

    try:
        result = parse_csv(content)
    except CsvParseError as exc:
        raise HTTPException(400, str(exc))

    return StreamingResponse(_stream_preview(result, session), media_type="application/x-ndjson")


@router.post("/pdf/preview")
def preview_pdf(file: UploadFile = File(...), session: Session = Depends(get_session)):
    content = file.file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File too large (max 5 MB)")

    # Each PDF parser is scoped to one bank's statement layout and raises
    # when it can't find any dated transaction rows in what it extracted -
    # tried in turn rather than sniffing the format up front, so adding a
    # third bank later is just one more except clause, not a new detector.
    try:
        result = parse_pdf(content)
    except PdfParseError:
        try:
            result = parse_post_pdf(content)
        except PostParseError as exc:
            raise HTTPException(400, str(exc))

    return StreamingResponse(_stream_preview(result, session), media_type="application/x-ndjson")


@router.post("/txt/preview")
def preview_txt(file: UploadFile = File(...), session: Session = Depends(get_session)):
    """Indian Bank's statement as a .txt download (see pdf_parser.parse_txt)."""
    content = file.file.read()
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(400, "File too large (max 5 MB)")
    try:
        result = parse_txt(content)
    except PdfParseError as exc:
        raise HTTPException(400, str(exc))
    return StreamingResponse(_stream_preview(result, session), media_type="application/x-ndjson")


@router.post("/csv/commit", response_model=ImportCommitOut)
def commit_csv(payload: ImportCommitIn, session: Session = Depends(get_session)):
    if not payload.rows:
        raise HTTPException(400, "No rows to import")

    cat_repo = CategoryRepository(session)
    acct_repo = AccountRepository(session)
    tx_repo = TransactionRepository(session)

    created_ids = []
    for row in payload.rows:
        category = cat_repo.add(row.category)
        account = acct_repo.resolve(row.account)
        txn = tx_repo.create(
            date=row.date, description=row.description, amount=row.amount,
            transaction_type=TransactionType(row.transaction_type), category=category, account=account,
            source=TransactionSource.legacy_import,
        )
        created_ids.append(txn.transaction_id)

    memory.remember_account(session, payload.kind, payload.rows[0].account)
    session.commit()
    return ImportCommitOut(created_count=len(created_ids), transaction_ids=created_ids)
