import contextvars
import json
import logging
import re
from datetime import date as date_type, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.money import currency
from app.dashboard import calculations as calc, insights
from app.core.db import get_session
from app.llm import ask as asking
from app.llm import quick_add as quick_add_rules
from app.llm import models_store, search
from app.llm.common import RANGE_LABELS, active_username, resolve_named_range
from app.llm.config import TASKS
from app.llm.router import llm_router
from app.llm.rules import Rules
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.chat import ChatRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import (
    AskIn, AskOut, AutocompleteIn, AutocompleteOut, CategorizeIn, CategorizeOut,
    ChatFeedbackIn, ChatMessageOut, ChatThreadOut, InsightOut,
    QuickAddIn, QuickAddOut, SearchParseIn, SearchParseOut,
)
from app.core.utils import normalize_description

router = APIRouter(prefix="/api/llm", tags=["llm"])
logger = logging.getLogger("budget_tracker.llm")


# Matches a trailing "(DD/MM/YY)"-style date this user's descriptions often
# embed, e.g. "Zomato (28/08/26)" - a past description is a great style
# template, but its own baked-in date is almost always stale for a NEW
# transaction being entered today (or on whatever date is currently picked).
_TRAILING_DATE = re.compile(r"\(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\)\s*$")


def _refresh_trailing_date(text: str, new_date: Optional[date_type]) -> str:
    if not new_date:
        return text
    return _TRAILING_DATE.sub(f"({new_date.day:02d}/{new_date.month:02d}/{new_date.strftime('%y')})", text)


@router.get("/status")
def llm_status():
    return {
        "available": llm_router.available,
        "reason": llm_router.reason(),
        # Only the tasks with a model set: a feature whose task is missing here is off.
        "models": {task: models_store.display_name(key) for task in TASKS if (key := llm_router.model_for(task))},
    }


# ---------- the model files and which does what (the Admin page) ----------

def _admin_here() -> None:
    """App-wide, like the backup: the admin profile, on the computer itself."""
    from app.security import one_login
    from app.security.auth import is_admin_profile_active
    if one_login.other_device():
        raise HTTPException(403, "AI models are set up on the computer itself.")
    if not is_admin_profile_active():
        raise HTTPException(403, "Only the admin profile manages AI models.")


def _models_out() -> dict:
    from app.llm.router import litert_lm
    return {"runtime": litert_lm is not None, "models": models_store.listing(), "tasks": models_store.tasks()}


@router.get("/models")
def list_models():
    _admin_here()
    return _models_out()


class DownloadIn(BaseModel):
    url: str  # a Hugging Face download link to a .litertlm file


@router.post("/models/download")
def download_model(payload: DownloadIn):
    _admin_here()
    try:
        models_store.download(payload.url)
    except models_store.ModelError as e:
        raise HTTPException(409, str(e)) from None
    return _models_out()


@router.post("/models/upload")
async def upload_model(name: str, request: Request):
    """The file itself is the body (no form), sent from the browser as it is
    read; `name` is its file name, which names the model."""
    _admin_here()
    size = int(request.headers.get("content-length") or 0)
    try:
        writer = await run_in_threadpool(models_store.begin_upload, name, size)
    except models_store.ModelError as e:
        raise HTTPException(409, str(e)) from None
    whole = False
    try:
        async for chunk in request.stream():
            await run_in_threadpool(writer.write, chunk)
        whole = True
    except models_store.ModelError as e:  # too big: say that, not "it stopped"
        try:
            await run_in_threadpool(models_store.end_upload, writer, False)
        except models_store.ModelError:
            pass
        raise HTTPException(400, str(e)) from None
    except Exception:  # quiet: the browser went away, and end_upload says so
        pass
    try:
        await run_in_threadpool(models_store.end_upload, writer, whole)
    except models_store.ModelError as e:
        raise HTTPException(400, str(e)) from None
    return _models_out()


@router.delete("/models/{key}")
def remove_model(key: str):
    _admin_here()
    try:
        models_store.remove(key, llm_router.unload)
    except models_store.ModelError as e:
        raise HTTPException(409, str(e)) from None
    return _models_out()


class RunsOnIn(BaseModel):
    where: str  # cpu or gpu


@router.put("/models/{key}/runs_on")
def model_runs_on(key: str, payload: RunsOnIn):
    """Processor or graphics chip, for one model: it starts there first, and
    if it can't, the choice goes back and the words say why."""
    _admin_here()
    try:
        before = models_store.runs_on(key)
        models_store.set_runs_on(key, payload.where)
    except models_store.ModelError as e:
        raise HTTPException(400, str(e)) from None
    llm_router.unload(key)
    problem = llm_router.check_loads(key)
    if problem:
        models_store.set_runs_on(key, before)
        llm_router.unload(key)
        raise HTTPException(400, problem)
    return _models_out()


class TaskModelIn(BaseModel):
    model: Optional[str] = None  # None: the usual one


@router.put("/tasks/{task}")
def choose_task_model(task: str, payload: TaskModelIn):
    _admin_here()
    # A file this computer can't start is refused here, not found out later
    # in the middle of training or an answer.
    if payload.model and payload.model in models_store.added_keys():
        problem = llm_router.check_loads(payload.model)
        if problem:
            raise HTTPException(400, problem)
    try:
        models_store.choose(task, payload.model)
    except models_store.ModelError as e:
        raise HTTPException(400, str(e)) from None
    return _models_out()


@router.post("/autocomplete", response_model=AutocompleteOut)
def autocomplete(payload: AutocompleteIn, session: Session = Depends(get_session)):
    text = payload.text.strip()
    if not text:
        return AutocompleteOut(suggestion="")

    seen: list[str] = []
    for desc in TransactionRepository(session).recent_descriptions(limit=300):
        if desc not in seen:
            seen.append(desc)
        if len(seen) >= 200:
            break

    # A past description sharing this prefix is a better bet than any LLM guess.
    prefix_matches = [d for d in seen if d.lower() != text.lower() and d.lower().startswith(text.lower())]
    if prefix_matches:
        return AutocompleteOut(suggestion=_refresh_trailing_date(prefix_matches[0], payload.date))

    if not llm_router.ready("autocomplete") or len(text) < 2:
        return AutocompleteOut(suggestion="")

    examples = "\n".join(f"- {d}" for d in seen[:20])
    prompt = (
        f"Past transaction descriptions from this user (most recent first):\n{examples}\n\n"
        f'Complete this partial transaction description in the same style: "{text}"\n'
        "Reply with ONLY the completed description, nothing else."
    )
    try:
        suggestion = llm_router.complete(
            "autocomplete", prompt,
            system_message="You autocomplete short transaction descriptions for a personal budget tracker app. Be concise.",
            max_output_tokens=40,
        )
    except Exception:
        logger.warning("Autocomplete failed", exc_info=True)
        return AutocompleteOut(suggestion="")

    suggestion = suggestion.strip().strip('"')
    if not suggestion or suggestion.lower() == text.lower() or not suggestion.lower().startswith(text.lower()):
        return AutocompleteOut(suggestion="")
    return AutocompleteOut(suggestion=_refresh_trailing_date(suggestion, payload.date))


@router.post("/categorize", response_model=CategorizeOut)
def categorize(payload: CategorizeIn, session: Session = Depends(get_session)):
    description = payload.description.strip()
    if not description:
        return CategorizeOut(category="")

    tx_repo = TransactionRepository(session)

    # A prior transaction with this exact description already tells us the
    # right category - more reliable than any model guess, and free.
    existing = tx_repo.category_for_description(description)
    if existing:
        return CategorizeOut(category=existing)

    # Same idea but for a RECURRING transaction re-entered with a fresh date
    # each time ("Zomato (06/10/26)" vs "Zomato (07/11/26)") - the exact
    # match above never fires for these since the strings differ, even
    # though the pattern is obvious from history. Still free, still beats a
    # model guess - tried before the LLM fallback below.
    rule = tx_repo.suggest_from_rules(description)
    if rule:
        return CategorizeOut(category=rule["category"], amount=rule["amount"])

    learned = next(iter(Rules(session).mentioned(description).values()), None)
    if learned:
        return CategorizeOut(category=learned)

    categories = [c.name for c in CategoryRepository(session).choosable()]
    if not llm_router.ready("categorize") or not categories:
        return CategorizeOut(category="")

    schema = {
        "type": "object",
        "properties": {"category": {"type": "string", "enum": categories}},
        "required": ["category"],
        "additionalProperties": False,
    }
    try:
        result = llm_router.complete_json(
            "categorize",
            f'Transaction description: "{description}"\nPick the single best matching category for it.',
            system_message="You categorize personal-finance transactions into one of a fixed set of categories.",
            schema=schema,
            max_output_tokens=64,  # room for a long name written over lines; it stops at the end of the JSON
        )
        category = result.get("category", "")
    except Exception:
        logger.warning("Categorizing failed", exc_info=True)
        category = ""
    # The enum constraint should guarantee this, but never trust it blindly.
    return CategorizeOut(category=category if category in categories else "")


@router.post("/quick_add", response_model=QuickAddOut)
def quick_add(payload: QuickAddIn, session: Session = Depends(get_session)):
    """Parses a one-line description like 'Zomato 250 today' into a draft for
    the user to review - never creates anything itself, and never waits for
    the model. See app/llm/quick_add.py. An empty category means nothing here
    knows the words: the page then asks /quick_add/category."""
    text = payload.text.strip()
    if not text:
        raise HTTPException(400, "Empty input")
    draft = quick_add_rules.read(session, text, date_type.today())
    if draft.amount is None:
        raise HTTPException(422, "Couldn't figure out an amount from that - try including a number")
    return QuickAddOut(
        date=draft.date, description=draft.description, amount=draft.amount, transaction_type=draft.transaction_type,
        category=draft.category or "", account=AccountRepository(session).default().name,
    )


@router.post("/quick_add/category", response_model=CategorizeOut)
def quick_add_category(payload: CategorizeIn, session: Session = Depends(get_session)):
    """The model's category for words quick add doesn't know. Remembered, so
    the next time is instant."""
    words = normalize_description(payload.description)
    return CategorizeOut(category=(words and _ask_and_remember(session, words)) or "")


def _ask_and_remember(session: Session, words: str) -> Optional[str]:
    name = category_for(session, words)
    if name:
        Rules(session).learn(words, CategoryRepository(session).get_by_name(name), right=1)
        session.commit()
    return name


@router.post("/search_parse", response_model=SearchParseOut)
def search_parse(payload: SearchParseIn, session: Session = Depends(get_session)):
    """Turns a search like "zomato last month" or "food over 500 since june"
    into the Transactions page's filters. See app/llm/search.py."""
    text = payload.text.strip()
    if not text:
        raise HTTPException(400, "Empty input")
    rules = Rules(session)

    found = search.parse(session, text, date_type.today(), lambda words: _ask_and_remember(session, words))
    rules.count_use(found.used_rules)
    session.commit()
    return SearchParseOut(**{k: v for k, v in vars(found).items() if k != "used_rules"})


def category_for(session: Session, words: str) -> Optional[str]:
    """Which category the model would look in for words that no transaction
    has. None searches for the words themselves."""
    if not llm_router.ready("query_parse"):
        return None
    examples: dict[str, list[str]] = {}
    for t in TransactionRepository(session).filter(date_from=date_type.today() - timedelta(days=180)):
        of = examples.setdefault(t.category.name, [])
        if len(of) < 4 and t.description not in of:
            of.append(t.description[:40])
    names = [c.name for c in CategoryRepository(session).choosable()]
    listed = "\n".join(f"- {n}" + (f" (has: {', '.join(examples[n])})" if n in examples else "") for n in names)
    try:
        parsed = llm_router.complete_json(
            "query_parse", f'Words: "{words}"',
            system_message=(
                f"Someone searches their own transactions. Their categories:\n{listed}\n"
                "Say which one category the words are another name for or belong to. Answer none if no category "
                "clearly fits, or if the words are the name of a shop, a person or a place."
            ),
            schema={"type": "object", "properties": {"category": {"type": "string", "enum": [*names, "none"]}},
                    "required": ["category"], "additionalProperties": False},
            max_output_tokens=64,  # room for a long name written over lines; it stops at the end of the JSON
        )
    except Exception:
        logger.exception("The model couldn't place a search's words")
        return None
    return parsed["category"] if parsed.get("category") in names else None


@router.get("/insight", response_model=InsightOut)
def insight(range: str = "this_month", date_from: Optional[date_type] = None, date_to: Optional[date_type] = None,
            label: Optional[str] = None, session: Session = Depends(get_session)):
    """A single detailed narrative for whichever range/period the caller is
    currently looking at, replacing what used to be two separate features (a
    short recap + a one-line anomaly summary) with one longer explanation
    that covers both: the overall income/spending/savings picture AND a
    call-out of anything unusual detected in the period (see
    insights.detect_anomalies), including a guess at whether an unusual
    transaction is a real spending spike or just a miscategorized one-off.
    range is one of RANGE_LABELS' keys, or "custom" with date_from/date_to
    (e.g. a drilled-into month on the Dashboard). `label` is an optional
    human-readable description of a custom range for the prompt (falls back
    to the raw dates)."""
    if not llm_router.ready("summarize"):
        raise HTTPException(503, llm_router.reason("summarize"))

    d_from, d_to = resolve_named_range(range, date_from, date_to)
    cur = currency.get(session).in_text
    totals = calc.totals(session, d_from, d_to)
    top_categories = calc.by_category(session, d_from, d_to, transaction_type="Expense")[:8]
    anomalies = insights.detect_anomalies(session, d_from, d_to)

    if not top_categories and not totals["income"]:
        return InsightOut(insight="Not enough data yet to generate an explanation for this period.", range=range)

    period_desc = label or RANGE_LABELS.get(range) or (f"{d_from} to {d_to}" if d_from and d_to else "all time")
    category_lines = "\n".join(f"- {c['category']}: {cur}{c['total']:,.0f}" for c in top_categories) or "- (none)"
    anomaly_lines = "\n".join(
        f"- {a['description']}: {cur}{a['amount']:,.0f} ({a['multiple']:.1f}x the usual {cur}{a['category_avg']:,.0f} for {a['category']})"
        for a in anomalies
    ) or "- (nothing unusual flagged)"
    prompt = (
        f"Period: {period_desc}\n"
        f"Income: {cur}{totals['income']:,.0f}\n"
        f"Expenses: {cur}{totals['expenses']:,.0f}\n"
        f"Net savings: {cur}{totals['net']:,.0f}\n"
        f"Savings rate: {totals['savings_rate'] * 100:.1f}%\n"
        f"Top expense categories:\n{category_lines}\n\n"
        f"Unusual transactions flagged this period:\n{anomaly_lines}\n\n"
        "Write a longer, detailed explanation (7-10 sentences, flowing prose - not a bulleted list) of "
        "this period's finances for the user. Cover the overall income/spending/savings picture, which "
        "categories dominated and why that might be, and the savings rate. Then address the unusual "
        "transactions listed above one by one if there are any - for each, say whether it looks like a "
        "real spending spike or just a miscategorized one-off (e.g. \"Table and Chair Bought\" filed "
        "under Utilities is furniture, not a utility bill), or whether an extreme multiple (over 20x) "
        "just means that category's history is too thin to be a fair baseline. If nothing unusual was "
        "flagged, say so briefly instead of inventing something. Be specific with the numbers given "
        "above - do not invent new ones."
    )
    try:
        insight_text = llm_router.complete(
            "summarize", prompt,
            system_message=(
                f"The user's name is {active_username()}. You are a friendly personal-finance assistant "
                "writing a detailed, narrative explanation of a spending period - thorough rather than terse."
            ),
            max_output_tokens=450,
        )
    except Exception as e:
        raise HTTPException(503, f"Failed to generate explanation: {e}") from e

    return InsightOut(
        insight=insight_text or "Not enough data yet to generate an explanation for this period.", range=range,
    )


@router.get("/model_status/{task}")
def model_status(task: str):
    if task not in TASKS:
        raise HTTPException(404, f"Unknown task: {task}")
    return {"task": task, "available": llm_router.ready(task), "loaded": llm_router.is_loaded(task)}


@router.post("/warmup/{task}")
def warmup(task: str):
    if task not in TASKS:
        raise HTTPException(404, f"Unknown task: {task}")
    if not llm_router.ready(task):
        raise HTTPException(503, llm_router.reason(task))
    try:
        llm_router.warm_up_task(task)
    except Exception as e:
        raise HTTPException(503, f"Failed to load model: {e}") from e
    return {"task": task, "loaded": True}


@router.get("/chat/threads", response_model=list[ChatThreadOut])
def list_chat_threads(session: Session = Depends(get_session)):
    return ChatRepository(session).list_threads()


@router.post("/chat/threads", response_model=ChatThreadOut)
def create_chat_thread(session: Session = Depends(get_session)):
    thread = ChatRepository(session).create_thread()
    session.commit()
    return thread


@router.get("/chat/threads/{thread_id}/messages", response_model=list[ChatMessageOut])
def list_chat_messages(thread_id: int, session: Session = Depends(get_session)):
    return ChatRepository(session).list_messages(thread_id)


@router.delete("/chat/threads/{thread_id}")
def delete_chat_thread(thread_id: int, session: Session = Depends(get_session)):
    deleted = ChatRepository(session).delete_thread(thread_id)
    session.commit()
    if not deleted:
        raise HTTPException(404, "Thread not found")
    return {"deleted": True}


@router.post("/chat/messages/{message_id}/feedback")
def chat_feedback(message_id: int, payload: ChatFeedbackIn, session: Session = Depends(get_session)):
    chat = ChatRepository(session)
    message = chat.set_feedback(message_id, payload.helpful, payload.note)
    if not message:
        raise HTTPException(404, "Message not found")
    # A thumbs-down becomes a standing correction the NEXT extraction call
    # sees (see the "Known past mistakes" block in app/llm/ask.py) - the realistic
    # substitute for fine-tuning a small local model on feedback.
    if not payload.helpful:
        chat.add_correction(message.question, message.query_json, payload.note)
    session.commit()
    return {"recorded": True}


@router.post("/ask", response_model=AskOut)
def ask(payload: AskIn, session: Session = Depends(get_session)):
    """See app/llm/ask.py."""
    return asking.answer(session, payload.question.strip(), payload.thread_id)


@router.post("/ask/stream")
def ask_stream(payload: AskIn, session: Session = Depends(get_session)):
    """Ask as it goes, one JSON object a line (app/llm/ask.py steps): the
    figures show as soon as they're found and the words as they're written,
    instead of nothing until the end. A plain generator, so Starlette runs it
    in its threadpool; each step in this request's context (its profile)."""
    steps = asking.steps(session, payload.question.strip(), payload.thread_id, stream=True)
    return StreamingResponse(ndjson(steps, contextvars.copy_context()), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store"})


def ndjson(steps, context: contextvars.Context):
    """Each step as a line of JSON, run in the request's context; a failure
    ends it with a done line saying so, not a cut-off answer."""
    try:
        while True:
            try:
                event = context.run(next, steps)
            except StopIteration:
                return
            yield json.dumps(jsonable_encoder(event)) + "\n"
    except Exception as e:
        logger.exception("Ask stopped")
        yield json.dumps({"step": "done", "answer": f"Something went wrong: {e}", "range": "this_month"}) + "\n"
    finally:
        context.run(steps.close)
