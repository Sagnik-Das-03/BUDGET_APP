"""Ask: a question about the user's money, answered from their transactions.

    understand   the model turns the question into a Query (names and choices
                 only, never dates or sums)
    compute      Python finds the matching transactions and does the arithmetic
    phrase       the model words the answer; it is used only if the computed
                 figure is in it, unchanged
    judge        how sure to be, from plain facts about the steps above

answer() runs them in this order and saves the exchange in the chat."""
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Iterator, Optional

from sqlalchemy.orm import Session

from app.money import currency
from app.dashboard import calculations as calc
from app.llm.common import RANGE_LABELS, active_username, resolve_named_range
from app.llm.router import llm_router
from app.llm.rules import Rules
from app.models import AskCorrection, ChatMessage, Transaction
from app.repositories.categories import CategoryRepository
from app.repositories.chat import ChatRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import AskOut, AskRowOut

logger = logging.getLogger(__name__)

RANGE_TYPES = ["this_week", "this_month", "last_month", "last_n_days", "last_n_months", "this_year", "all_time"]
AGGREGATIONS = ["sum", "count", "avg", "breakdown"]


@dataclass
class Query:
    """What the model understood, checked: only real categories and choices."""
    categories: list[str]
    exclude_categories: list[str]
    transaction_type: Optional[str]
    range_type: str
    range_n: int
    aggregation: str
    keyword: str
    # Falling back to "this month" or "sum" is a sign the question wasn't
    # understood, not a neutral choice. See judge().
    range_defaulted: bool
    aggregation_defaulted: bool

    def as_json(self) -> str:
        """Kept with the answer, so a thumbs-down has something to correct."""
        return json.dumps({
            "categories": self.categories, "exclude_categories": self.exclude_categories, "transaction_type": self.transaction_type,
            "range_type": self.range_type, "range_n": self.range_n, "aggregation": self.aggregation, "keyword": self.keyword,
        })

    @property
    def scope(self) -> str:
        parts = []
        if self.categories:
            parts.append(f"on {', '.join(self.categories)}")
        elif self.exclude_categories:
            parts.append(f"outside {', '.join(self.exclude_categories)}")
        if self.keyword:
            parts.append(f'matching "{self.keyword}"')
        return " ".join(parts) or "overall"

    @property
    def type_label(self) -> str:
        return f" ({self.transaction_type.lower()})" if self.transaction_type else ""


@dataclass
class Result:
    """The exact figures, before anyone words them."""
    date_from: Optional[date]
    date_to: Optional[date]
    period: str
    rows: list[Transaction]
    value: float
    breakdown: list[dict] = field(default_factory=list)


def answer(session: Session, question: str, thread_id: Optional[int]) -> AskOut:
    """The whole answer at once (the last of steps())."""
    *_, done = steps(session, question, thread_id, stream=False)
    return AskOut(**{k: v for k, v in done.items() if k not in ("step", "plain")})


def steps(session: Session, question: str, thread_id: Optional[int], *, stream: bool) -> Iterator[dict[str, Any]]:
    """An answer as it comes, so the wait shows progress (Ask's drawer):
    understanding -> found (the figure, the rows and a plain sentence, before
    any wording) -> writing -> text pieces as the model writes them (stream) ->
    done, with the answer kept: the model's wording only if it kept the figure."""
    started_at = time.monotonic()
    chat = ChatRepository(session)
    # Nothing is written until the answer is ready: a write here would hold the
    # database for every other writer (Sheets sync, deleting a chat) while the
    # model takes its seconds, and for good if the answer is left unfinished.
    thread = chat.get_thread(thread_id) if thread_id else None

    def done(text: str, query_json: Optional[str] = None, **found) -> dict[str, Any]:
        duration_sec = time.monotonic() - started_at
        chat_thread = thread or chat.create_thread()
        kept = {k: v for k, v in found.items() if k != "rows"}  # the card, when the chat is opened again
        message = chat.add_message(chat_thread.id, question, text, duration_sec, query_json,
                                   json.dumps(kept, default=str) if kept else None)
        session.commit()
        return {"range": "this_month", **found, "step": "done", "answer": text, "thread_id": chat_thread.id,
                "duration_sec": duration_sec, "message_id": message.id}

    yield {"step": "understanding"}
    if not llm_router.ready("query_parse"):
        yield done(llm_router.reason("query_parse") or "")
        return
    corrections = chat.recent_corrections(limit=5)
    step_started = time.monotonic()
    try:
        query = understand(session, question, chat.list_messages(thread.id)[-5:] if thread else [], corrections)
    except Exception as e:  # quiet: the answer says what went wrong
        yield done(f"Couldn't understand that question ({e}).")
        return
    # What it will look for, before looking: a wrong reading shows at once.
    yield {"step": "understood", "chips": _chips(query), "seconds": round(time.monotonic() - step_started, 1)}

    step_started = time.monotonic()
    result = compute(session, query)
    confidence, confidence_reasons = judge(question, query, result, corrections)
    by_category = query.aggregation == "breakdown"
    counting = query.aggregation == "count"
    if by_category:
        amount = round(result.value, 2) if result.breakdown else None
        count = len(result.breakdown)
        category = result.breakdown[0]["category"] if result.breakdown else None
    else:
        amount = None if counting else round(result.value, 2)
        count = len(result.rows)
        category = query.categories[0] if len(query.categories) == 1 else None
    plain = _plain_sentence(query, result, currency.get(session).in_text)
    found = dict(
        amount=amount, count=count, category=category, transaction_type=query.transaction_type, range=query.range_type,
        confidence=confidence, confidence_reasons=confidence_reasons,
        # Every matching transaction, never cut short: this is the evidence.
        rows=[AskRowOut(date=r.date, description=r.description, amount=r.amount,
                        transaction_type=r.transaction_type.value, category=r.category.name) for r in result.rows],
        plain=plain, aggregation=query.aggregation, chips=_chips(query), chart=_chart(query, result),
        search=_search(query, result),
    )
    yield {"step": "found", **found, "seconds": round(time.monotonic() - step_started, 1)}

    yield {"step": "writing"}
    if stream:
        prompt, system_message = _phrase_prompt(session, question, query, result)
        written = ""
        try:
            for piece in llm_router.complete_stream("summarize", prompt, system_message=system_message, max_output_tokens=130):
                written += piece
                yield {"step": "text", "text": piece}
        except Exception:
            logger.warning("Phrasing the answer failed: a plain sentence instead", exc_info=True)
            written = ""
        written = written.strip()
        text = written if written and _keeps_the_figure(written, query, result) else plain
    else:
        text = phrase(session, question, query, result)
    yield done(text, query.as_json(), **found)


# ---------- understand ----------

def understand(session: Session, question: str, earlier: list[ChatMessage], corrections: list[AskCorrection]) -> Query:
    """earlier: the last few exchanges, so "what about last month?" makes
    sense. corrections: past mistakes the user pointed out."""
    all_categories = CategoryRepository(session).list()
    names = [c.name for c in all_categories]
    parsed = llm_router.complete_json(
        "query_parse", _question_prompt(session, question, earlier, corrections),
        system_message=_question_system_message(
            names, [c.name for c in all_categories if c.is_essential], [c.name for c in all_categories if not c.is_essential]),
        # Room for the whole reply: written over lines, with every other category
        # listed to leave out, it passes 120 tokens for someone with many
        # categories. It stops at the end of the JSON: the room costs nothing unused.
        schema=_question_schema(names), max_output_tokens=600,
    )

    # The schema guarantees valid values, but never trust it blindly.
    ttype, range_type, range_n, aggregation = (parsed.get(k) for k in ("transaction_type", "range_type", "range_n", "aggregation"))
    return Query(
        categories=[c for c in (parsed.get("categories") or []) if c in names],
        exclude_categories=[c for c in (parsed.get("exclude_categories") or []) if c in names],
        transaction_type=ttype if ttype in ("Income", "Expense") else None,
        range_type=range_type if range_type in RANGE_TYPES else "this_month",
        range_n=range_n if isinstance(range_n, int) and 1 <= range_n <= 365 else 1,
        aggregation=aggregation if aggregation in AGGREGATIONS else "sum",
        keyword=(parsed.get("keyword") or "").strip()[:80],
        range_defaulted=range_type not in RANGE_TYPES,
        aggregation_defaulted=aggregation not in AGGREGATIONS,
    )


def _question_schema(categories: list[str]) -> dict:
    properties = {
        "categories": {"type": "array", "items": {"type": "string", "enum": categories}},
        "exclude_categories": {"type": "array", "items": {"type": "string", "enum": categories}},
        "transaction_type": {"type": "string", "enum": ["Income", "Expense", "ANY"]},
        "range_type": {"type": "string", "enum": RANGE_TYPES},
        "range_n": {"type": "integer", "minimum": 1, "maximum": 365},
        "aggregation": {"type": "string", "enum": AGGREGATIONS},
        "keyword": {"type": "string"},
    }
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def _question_prompt(session: Session, question: str, earlier: list[ChatMessage], corrections: list[AskCorrection]) -> str:
    history = "\n".join(f'Q: "{m.question}"\nA: "{m.answer}"' for m in earlier)
    mistakes = "\n".join(f'- "{c.question}" - {c.note}' for c in corrections if c.note)
    meanings = Rules(session).mentioned(question)
    return (
        (f"Conversation so far in this chat:\n{history}\n\n" if history else "")
        + (f"Known past mistakes on similar questions - do not repeat these:\n{mistakes}\n\n" if mistakes else "")
        + (f"In this profile: {'; '.join(f'{w} means {c}' for w, c in meanings.items())}.\n" if meanings else "")
        + f"Today's date: {date.today().isoformat()}\n"
        + f'New user question: "{question}"\n'
        + "Extract this new question as a structured query, resolving it against the conversation above if it "
        "references something earlier (e.g. a follow-up like \"what about last month?\" or \"and just food?\")."
    )


def _question_system_message(categories: list[str], essential: list[str], discretionary: list[str]) -> str:
    """The names are spelled out because the schema only says which are valid,
    not that "food" is Food-Order. Dates are worked out in compute(): a small
    model gets date arithmetic wrong."""
    return (
        f"The user's name is {active_username()}.\n"
        "You convert a personal-finance question into a structured query, using the conversation history (if "
        "given) to resolve follow-up questions that don't repeat context on their own - e.g. if the previous "
        "question was about \"Food-Order last month\" and the new one is just \"what about this month?\", carry "
        "the category over and only change what the new question actually changed.\n"
        f"Available categories: {', '.join(categories)}.\n"
        f"Essential (fixed obligation) categories: {', '.join(essential) or '(none)'}.\n"
        f"Discretionary (flexible spending) categories: {', '.join(discretionary) or '(none)'}.\n"
        "categories: specific categories the question is about - leave empty for all categories. If the "
        'question asks about "essential"/"fixed" or "discretionary"/"flexible" spending, put ALL of the '
        "matching list above into categories.\n"
        'exclude_categories: categories to leave out, e.g. "...aside from rent" -> exclude_categories=["Rent"]. '
        "Only set one of categories/exclude_categories, never both.\n"
        "keyword: a specific merchant, item, or note mentioned in the question that ISN'T one of the categories "
        'above - e.g. "Zomato", "Uber", "electricity bill" - searched directly against the actual transaction '
        'descriptions instead of guessing a category for it. Leave as "" when the question is about a whole '
        "category or is general, not one specific thing.\n"
        'transaction_type: "Income", "Expense", or "ANY" if unspecified.\n'
        'range_type: "this_week", "this_month", "last_month" (the previous calendar month), "last_n_days" or '
        '"last_n_months" (for "last/past N days|weeks|months" phrasing - use range_n for the number, and use '
        'months for a "weeks" phrasing too), "this_year", or "all_time" (no time limit; use this if no time '
        "period is mentioned).\n"
        "range_n: the N for last_n_days/last_n_months (ignored otherwise - just set it to 1).\n"
        'aggregation: "count" for how-many questions, "avg" for average, "breakdown" when the question asks '
        'WHICH category or categories rather than for one total, otherwise "sum".'
    )


# ---------- compute ----------

def compute(session: Session, query: Query) -> Result:
    """Every kind of answer comes from the same matching transactions."""
    date_from, date_to, period = _period(query)
    ids = {c.name: c.id for c in CategoryRepository(session).list()}
    rows = TransactionRepository(session).filter(
        category_ids=[ids[n] for n in query.categories or query.exclude_categories] or None,
        category_exclude=bool(query.exclude_categories and not query.categories),
        transaction_type=query.transaction_type, date_from=date_from, date_to=date_to, search=query.keyword or None,
    )

    breakdown: list[dict] = []
    if query.aggregation == "breakdown":
        totals: dict[str, float] = {}
        for r in rows:
            totals[r.category.name] = totals.get(r.category.name, 0.0) + r.amount
        breakdown = sorted(({"category": name, "total": round(total, 2)} for name, total in totals.items()), key=lambda b: -b["total"])[:8]
        value = breakdown[0]["total"] if breakdown else 0.0
    elif query.aggregation == "count":
        value = float(len(rows))
    else:
        value = sum(r.amount for r in rows)
        if query.aggregation == "avg":
            value = value / len(rows) if rows else 0.0
    return Result(date_from, date_to, period, rows, value, breakdown)


def _period(query: Query) -> tuple[Optional[date], Optional[date], str]:
    today, n = date.today(), query.range_n
    if query.range_type in ("last_n_days", "last_n_months"):
        unit, days = ("day", 1) if query.range_type == "last_n_days" else ("month", 30)
        return today - timedelta(days=days * n), today, f"the last {n} {unit}{_s(n)}"
    return *resolve_named_range(query.range_type), RANGE_LABELS[query.range_type]


def _chips(query: Query) -> list[str]:
    """What the question was read as, in a few words: shown before the answer."""
    chips = [{"Income": "Income", "Expense": "Spending"}.get(query.transaction_type or "", "Income and spending")]
    chips += query.categories or [f"not {c}" for c in query.exclude_categories] or ["All categories"]
    if query.keyword:
        chips.append(f'"{query.keyword}"')
    chips.append(f"the last {query.range_n} {'day' if query.range_type == 'last_n_days' else 'month'}{_s(query.range_n)}"
                 if query.range_type in ("last_n_days", "last_n_months") else RANGE_LABELS[query.range_type])
    chips.append({"sum": "total", "count": "how many", "avg": "average", "breakdown": "by category"}[query.aggregation])
    return chips


def _chart(query: Query, result: Result) -> Optional[dict]:
    """The found figure spread out: by category for a breakdown, else by day
    (a month or less) or by month, every day or month in the range up to
    today, empty ones too. None when there'd be one bar or none."""
    if query.aggregation == "breakdown":
        points = [{"key": b["category"], "value": b["total"]} for b in result.breakdown]
        return {"by": "category", "points": points} if len(points) > 1 else None
    if not result.rows:
        return None
    dates = [r.date for r in result.rows]
    start, end = result.date_from or min(dates), result.date_to or max(dates)
    end = max(min(end, date.today()), max(dates))  # "this year" ends in December: no bars for months to come
    by_day = (end - start).days <= 31
    keys: list[str] = []
    if by_day:
        keys = [(start + timedelta(days=i)).isoformat() for i in range((end - start).days + 1)]
    else:
        y, m = start.year, start.month
        while (y, m) <= (end.year, end.month):
            keys.append(f"{y:04d}-{m:02d}")
            y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    amounts: dict[str, list[float]] = {k: [] for k in keys}
    for r in result.rows:
        k = r.date.isoformat() if by_day else f"{r.date.year:04d}-{r.date.month:02d}"
        if k in amounts:
            amounts[k].append(r.amount)
    if len(keys) < 2:
        return None

    def value(got: list[float]) -> float:
        if query.aggregation == "count":
            return float(len(got))
        if query.aggregation == "avg":
            return round(sum(got) / len(got), 2) if got else 0.0
        return round(sum(got), 2)
    return {"by": "day" if by_day else "month", "points": [{"key": k, "value": value(v)} for k, v in amounts.items()]}


def _search(query: Query, result: Result) -> dict:
    """The exact search, with real dates: opens the same rows on the Transactions page later."""
    return {"from": result.date_from.isoformat() if result.date_from else None,
            "to": result.date_to.isoformat() if result.date_to else None,
            "categories": query.categories, "exclude_categories": query.exclude_categories,
            "transaction_type": query.transaction_type, "keyword": query.keyword}


def _s(n: float) -> str:
    return "" if n == 1 else "s"


# ---------- phrase ----------

def phrase(session: Session, question: str, query: Query, result: Result) -> str:
    """The model's wording if it kept the figure, else a plain sentence."""
    prompt, system_message = _phrase_prompt(session, question, query, result)
    try:
        text = llm_router.complete("summarize", prompt, system_message=system_message, max_output_tokens=130).strip()
    except Exception:
        logger.warning("Phrasing the answer failed: a plain sentence instead", exc_info=True)
        text = ""
    cur = currency.get(session).in_text
    return text if text and _keeps_the_figure(text, query, result) else _plain_sentence(query, result, cur)


def _phrase_prompt(session: Session, question: str, query: Query, result: Result) -> tuple[str, str]:
    """What the model is asked to word the answer from, and how."""
    cur = currency.get(session).in_text
    prompt = (
        f'User question: "{question}"\n'
        f"{_computed_line(query, result, cur)}"
        f"{_context_line(session, query, result, cur)}\n"
        "Answer the user's question directly in ONE-TWO natural, friendly sentences, using the computed "
        "answer/breakdown above as the headline and nothing else - do not add income/expense/net totals, a "
        "category breakdown, or a comparison to any other period unless they were actually given to you "
        "above. You may reference extra context given above only if the arithmetic is simple and exact - if "
        "the question asks about something not covered by the numbers given, say you don't have that "
        "instead of guessing. Never invent a number, category, or percentage that isn't derivable from the "
        "ones given."
    )
    # No earlier exchanges in there, on purpose: the model once copied "last
    # month" from one into an answer about this year, and an earlier answer
    # may itself have been wrong.
    return prompt, (f"The user's name is {active_username()}. You are a precise personal-finance "
                    "assistant. Never invent figures - only use the ones given.")


def _plain_sentence(query: Query, result: Result, cur: str) -> str:
    scope, kind, period, value = query.scope, query.type_label, result.period, result.value
    if query.aggregation == "breakdown":
        if not result.breakdown:
            return f"No transactions found {scope}{kind} {period}."
        top = result.breakdown[0]
        return f"Your top category {scope} {period} was {top['category']} at {cur}{top['total']:,.0f}."
    if query.aggregation == "count":
        return f"You had {int(value)} transaction{_s(value)} {scope}{kind} {period}."
    if query.aggregation == "avg":
        return f"Your average transaction {scope}{kind} {period} was {cur}{value:,.0f}."
    if query.transaction_type == "Income":
        return f"You received {cur}{value:,.0f} {scope} {period}."
    return f"You spent {cur}{value:,.0f} {scope}{kind} {period}."


def _category_lines(breakdown: list[dict], cur: str) -> str:
    return "\n".join(f"- {r['category']}: {cur}{r['total']:,.0f}" for r in breakdown)


def _computed_line(query: Query, result: Result, cur: str) -> str:
    about, n = f"{query.scope}{query.type_label}, {result.period}", len(result.rows)
    if query.aggregation == "breakdown":
        return (f"Computed breakdown ({about}):\n"
                f"{_category_lines(result.breakdown, cur) or '- (none)'}\n")
    if query.aggregation == "count":
        return f"Computed answer: {int(result.value)} transaction{_s(result.value)} {about}.\n"
    figure = f"average = {cur}{result.value:,.0f} per transaction" if query.aggregation == "avg" else f"sum = {cur}{result.value:,.0f}"
    return f"Computed answer: {figure}, {about} (from {n} transaction{_s(n)}).\n"


def _context_line(session: Session, query: Query, result: Result, cur: str) -> str:
    """The period's totals, for a sum only. Given with a count they once
    turned a right 245 transactions into a made-up 215."""
    if query.aggregation != "sum":
        return ""
    totals = calc.totals(session, result.date_from, result.date_to)
    text = (f"Period totals for context - Income: {cur}{totals['income']:,.0f}, "
            f"Expenses: {cur}{totals['expenses']:,.0f}, Net: {cur}{totals['net']:,.0f}.\n")
    # For the second half of "how much, and on which category?", which the
    # model would otherwise make up.
    if not query.categories:
        top = [r for r in calc.by_category(session, result.date_from, result.date_to, transaction_type="Expense")
               if r["category"] not in query.exclude_categories][:6]
        if top:
            text += f"\nTop expense categories this period (only ones you may name):\n{_category_lines(top, cur)}\n"
    return text


def _keeps_the_figure(text: str, query: Query, result: Result) -> bool:
    """A small model changes numbers while "just" wording them: it once made
    692,075 into 672,312."""
    if query.aggregation == "breakdown":
        top = result.breakdown[0] if result.breakdown else None
        return top is None or (top["category"] in text and f"{top['total']:,.0f}" in text)
    return (str(int(result.value)) if query.aggregation == "count" else f"{result.value:,.0f}") in text


# ---------- judge ----------

def judge(question: str, query: Query, result: Result, corrections: list[AskCorrection]) -> tuple[str, list[str]]:
    """How sure to be, with the reasons. Never asked of the model: a small one
    gives a good-looking number that means nothing."""
    similar = next((c for c in corrections if _word_overlap(question, c.question) > 0.5), None)
    reasons = []
    if not result.rows:
        reasons.append("No matching transactions were found for this query")
    if query.range_defaulted:
        reasons.append('Could not identify a specific time period, defaulted to "this month"')
    if query.aggregation_defaulted:
        reasons.append('Could not identify how to aggregate, defaulted to "sum"')
    if similar:
        reasons.append(f'A similar question was corrected before: "{similar.note}"')
    if not result.rows or similar:
        return "low", reasons
    return ("medium" if reasons else "high"), reasons


def _word_overlap(a: str, b: str) -> float:
    wa, wb = set(a.lower().split()), set(b.lower().split())
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0
