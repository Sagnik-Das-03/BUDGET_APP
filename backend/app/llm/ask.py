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
import re
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Iterator, Optional

from sqlalchemy.orm import Session

from app.money import currency
from app.dashboard import calculations as calc
from app.dashboard.goal_math import budget_vs_actual, savings_goal_progress
from app.dashboard.merchants import merchant_key, merchant_name
from app.dashboard.upcoming import bills_due
from app.llm.common import RANGE_LABELS, active_username, resolve_named_range
from app.llm.router import llm_router
from app.llm.rules import Rules
from app.llm import search
from app.llm.prompts import prompt as written
from app.llm.search import read_time
from app.money.amounts import read_amounts
from app.models import AskCorrection, ChatMessage, Transaction
from app.repositories.categories import CategoryRepository
from app.repositories.chat import ChatRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import AskOut, AskRowOut

logger = logging.getLogger(__name__)

RANGE_TYPES = ["this_week", "this_month", "last_month", "last_n_days", "last_n_months", "this_year", "all_time"]
AGGREGATIONS = ["sum", "count", "avg", "breakdown", "by_month", "by_shop", "biggest"]
GROUPED = ("breakdown", "by_month", "by_shop")
# Read from the words only, never offered to the model: each needs something a
# small model can't be trusted with (a second period, the whole to divide by).
WORDS_ONLY = ("compare", "share", "budget", "goal", "bills")
# The app's own figures, from what the dashboard shows: no Query of rows.
FIGURES = ("budget", "goal", "bills")
BILL_DAYS = 7  # "what bills are due?": the week ahead, as the dashboard shows
GROUPS_SHOWN = 8
BIGGEST_SHOWN = 5

# Read from the words by plain code, which a small model gets wrong: how to
# group, and how many. Dates and amounts too (search.read_time, read_amounts).
_BY_MONTH = re.compile(r"\b(?:per|each|every|by|which|what)\s+month\b|\bmonthly\b|\bmonth[- ](?:by[- ]month|wise|on[- ]month)\b"
                       r"|\b(?:highest|biggest|most expensive|costliest|worst|best)\s+(?:\w+\s+)?month\b", re.IGNORECASE)
_SHOPS = r"(?:shops?|stores?|merchants?|places?|restaurants?|apps?|vendors?|brands?|sellers?)"
_BY_SHOP = re.compile(rf"\b(?:which|what|top|by|per|each|most|favourite|favorite)\s+(?:\d{{1,2}}\s+)?{_SHOPS}\b"
                      r"|\bwhere\s+(?:did|do|have)\s+i\s+(?:spend|spent|shop|shopped|buy|bought|order|ordered)\b", re.IGNORECASE)
_BIGGEST = re.compile(r"\b(?:biggest|largest|highest|most expensive|costliest|priciest)\b(?!\s+(?:\w+\s+)?(?:categor|month|shop|store|merchant))"
                      r"|\btop\s+\d{1,2}\s+(?:transactions?|purchases?|expenses?|payments?|spends?|orders?|bills?)\b", re.IGNORECASE)
# Two periods side by side: "this month vs last month", "compare November and
# December", "more than last year". "than" only with a period on both sides:
# "more on food than on rent" compares categories, which this doesn't.
_VERSUS = re.compile(r"\b(?:vs|versus|compared?\s+(?:to|with)|against|than)\b\.?", re.IGNORECASE)
_COMPARE = re.compile(r"\bcompare\b", re.IGNORECASE)
_COMPARING = re.compile(r"\b(?:more|less|fewer)\b", re.IGNORECASE)
_AND = re.compile(r"\band\b", re.IGNORECASE)
_BEFORE = re.compile(r"^\W*(?:the\s+)?(?:(?:period|month|week|year|one|time)\s+)?(?:before|previous|prior|last)"
                     r"(?:\s+(?:period|month|week|year|one|time))?\W*$", re.IGNORECASE)
# A part of the whole: "what % of my spending is food", "how much of my income goes to rent".
_SHARE = re.compile(r"%|\bper\s?cent(?:age)?\b|\b(?:share|portion|proportion|fraction)\s+of\b|\bhow\s+much\s+of\s+(?:my|the)\b",
                    re.IGNORECASE)
_BUDGET = re.compile(r"\bbudget(?:s|ed)?\b|\bover\s+(?:my\s+)?limits?\b|\bleft\s+to\s+spend\b", re.IGNORECASE)
_GOAL = re.compile(r"\bsavings?\s+(?:goal|target)s?\b|\b(?:on\s+track|reach|hit|meet|make)\b[^.?!]*\bgoals?\b", re.IGNORECASE)
_BILL = r"(?:bills?|payments?|subscriptions?|emis?|dues)"
_BILLS = re.compile(rf"\b{_BILL}\b[^.?!]*\b(?:due|coming\s+up|upcoming|next)\b|\b(?:due|upcoming|next)\b[^.?!]*\b{_BILL}\b"
                    r"|\bwhat(?:'s|\s+is)\s+due\b", re.IGNORECASE)
_HOW_MANY_SHOWN = re.compile(r"\b(?:top|biggest|largest|highest|first)\s+(\d{1,2})\b|\b(\d{1,2})\s+(?:biggest|largest|highest|most expensive|costliest)\b",
                             re.IGNORECASE)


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
    # Read from the words themselves (_read_words), not by the model: exact
    # days, amounts, and how many to show.
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    amount_min: Optional[float] = None
    amount_max: Optional[float] = None
    top_n: Optional[int] = None
    # compare: the second period (the first is date_from..date_to).
    compare_from: Optional[date] = None
    compare_to: Optional[date] = None
    # share: of all "Income" or "Expense" in the period.
    share_of: Optional[str] = None

    def as_json(self) -> str:
        """Kept with the answer, so a thumbs-down has something to correct."""
        return json.dumps({
            "categories": self.categories, "exclude_categories": self.exclude_categories, "transaction_type": self.transaction_type,
            "range_type": self.range_type, "range_n": self.range_n, "aggregation": self.aggregation, "keyword": self.keyword,
            "date_from": self.date_from.isoformat() if self.date_from else None,
            "date_to": self.date_to.isoformat() if self.date_to else None,
            "amount_min": self.amount_min, "amount_max": self.amount_max, "top_n": self.top_n,
            "compare_from": self.compare_from.isoformat() if self.compare_from else None,
            "compare_to": self.compare_to.isoformat() if self.compare_to else None,
            "share_of": self.share_of,
        })

    @property
    def shown(self) -> int:
        return self.top_n or (BIGGEST_SHOWN if self.aggregation == "biggest" else GROUPS_SHOWN)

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

    def amounts(self, cur: str) -> str:
        """ over 500, under 1,000, of 500 to 1,000 (in the currency given), or nothing."""
        low, high = self.amount_min, self.amount_max
        if low is not None and high is not None:
            return f" of {cur}{low:,.0f}" if low == high else f" of {cur}{low:,.0f} to {cur}{high:,.0f}"
        if low is not None:
            return f" over {cur}{low:,.0f}"
        return f" under {cur}{high:,.0f}" if high is not None else ""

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
    # Grouped answers: [{"name", "total", "count"}], the biggest first (by
    # month: in order of the months). Its top one is the headline.
    breakdown: list[dict] = field(default_factory=list)
    # share: the whole the matching rows are a part of.
    whole: float = 0.0

    @property
    def share(self) -> float:
        return self.value / self.whole * 100 if self.whole else 0.0

    @property
    def top(self) -> Optional[dict]:
        return max(self.breakdown, key=lambda g: g["total"]) if self.breakdown else None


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
    yield {"step": "understood", "chips": _chips(query, currency.get(session).in_text),
           "seconds": round(time.monotonic() - step_started, 1)}

    step_started = time.monotonic()
    result = compute(session, query)
    confidence, confidence_reasons = judge(question, query, result, corrections)
    cur = currency.get(session).in_text
    counting = query.aggregation == "count"
    top = result.top
    if query.aggregation in GROUPED:
        amount = round(top["total"], 2) if top else None
        count = len(result.breakdown)
        category = top["name"] if top and query.aggregation == "breakdown" else None
    else:
        amount = None if counting else round(result.value, 2)
        count = len(result.breakdown) if query.aggregation == "bills" else len(result.rows)
        category = query.categories[0] if len(query.categories) == 1 else None
    plain = _plain_sentence(query, result, cur)
    found = dict(
        amount=amount, count=count, category=category, transaction_type=query.transaction_type, range=query.range_type,
        lead=_lead(query, result),
        confidence=confidence, confidence_reasons=confidence_reasons,
        # Every matching transaction, never cut short: this is the evidence.
        rows=[AskRowOut(date=r.date, description=r.description, amount=r.amount,
                        transaction_type=r.transaction_type.value, category=r.category.name) for r in result.rows],
        plain=plain, aggregation=query.aggregation, chips=_chips(query, cur), chart=_chart(query, result),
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
    return _read_words(session, question, earlier, Query(
        categories=[c for c in (parsed.get("categories") or []) if c in names],
        exclude_categories=[c for c in (parsed.get("exclude_categories") or []) if c in names],
        transaction_type=ttype if ttype in ("Income", "Expense") else None,
        range_type=range_type if range_type in RANGE_TYPES else "this_month",
        range_n=range_n if isinstance(range_n, int) and 1 <= range_n <= 365 else 1,
        aggregation=aggregation if aggregation in AGGREGATIONS else "sum",
        keyword=(parsed.get("keyword") or "").strip()[:80],
        range_defaulted=range_type not in RANGE_TYPES,
        aggregation_defaulted=aggregation not in AGGREGATIONS,
    ))


def _read_words(session: Session, question: str, earlier: list[ChatMessage], query: Query) -> Query:
    """What plain code reads surely, over what the model made of it: the days
    ("last 3 months", "in December", "since November"), the amounts ("over
    500"), how to group ("per month", "which shop", "5 biggest"), spending or
    income, and the categories and shops the words name (as Transactions
    search reads them). A small model adds ones nobody asked about: for "how
    much did I spend in the last 3 months?" it once looked in Income and
    Savings for "any". A follow-up with none of its own ("by category") keeps
    the last question's."""
    today = date.today()
    texts = [question, *[m.question for m in earlier[-1:]]]
    words = [search.parse(session, _without_days(t, today), today, lambda phrase: None) for t in texts]
    said = words[0]
    if said.type:
        query.transaction_type = said.type
    # A word rule may name a category as it's spelled elsewhere ("RENT" for
    # Rent), or one this profile doesn't have.
    real = {c.name.lower(): c.name for c in CategoryRepository(session).list()}
    named = list(dict.fromkeys(real[c.lower()] for c in said.category if c.lower() in real))
    if named:
        query.categories, query.exclude_categories = ([], named) if said.category_exclude else (named, [])
    elif not any(w.category or w.search or w.account for w in words):  # nothing named: everything
        query.categories, query.exclude_categories, query.keyword = [], [], ""
    if query.keyword and not any(query.keyword.lower().split()[0] in t.lower() for t in texts):
        query.keyword = ""  # a word from nowhere ("any")
    if query.keyword and any(c.lower().startswith(query.keyword.lower()) for c in named):
        query.keyword = ""  # "food" is the category the words named, not also a word to find in descriptions
    if query.transaction_type == "Expense":
        income = {c.name for c in CategoryRepository(session).list() if c.is_income}
        query.categories = [c for c in query.categories if c not in income]
    said_days = said_amounts = False
    rest_of_question = read_amounts(question)[0]  # "more than 500" is no comparison
    for text in texts:
        rest, low, high = read_amounts(text)
        if not said_amounts and (low is not None or high is not None):
            query.amount_min, query.amount_max, said_amounts = low, high, True
        after, start, end = read_time(rest, today)
        if not said_days and after != rest:
            said_days, query.range_defaulted = True, False
            query.date_from, query.date_to = start, end
            if not (start or end):
                query.range_type = "all_time"
    start, end, _ = _period(query)
    periods = _two_periods(rest_of_question, today, (start, end) if start and end else None)
    something_named = query.categories or query.exclude_categories or query.keyword
    if periods:
        query.aggregation, query.range_defaulted = "compare", False
        (query.date_from, query.date_to), (query.compare_from, query.compare_to) = periods
    elif _BILLS.search(question):
        _read_figure(query, "bills", today, said_days, named)
    elif _GOAL.search(question):
        _read_figure(query, "goal", today, said_days, named)
    elif _BUDGET.search(question):
        _read_figure(query, "budget", today, said_days, named)
    elif _SHARE.search(question) and something_named:
        _read_share(session, query)
    elif _SHARE.search(question):  # a share of nothing named: how it all splits
        query.aggregation = "breakdown"
    elif _BY_MONTH.search(question):
        query.aggregation = "by_month"
    elif _BY_SHOP.search(question):
        query.aggregation = "by_shop"
    elif _BIGGEST.search(question):
        query.aggregation = "biggest"
    if query.aggregation != "sum":
        query.aggregation_defaulted = False
    many = _HOW_MANY_SHOWN.search(question)
    if many and query.aggregation in (*GROUPED, "biggest"):
        query.top_n = max(1, min(int(many[1] or many[2]), 20))
    return query


def _without_days(text: str, today: date) -> str:
    """The words for naming categories and shops: without its days (up to two,
    for a comparison, whose second one would be read as a shop's name), nor
    "more" or "less" when it compares (a shop may be called More)."""
    if _VERSUS.search(text):
        text = _COMPARING.sub(" ", text)
    return read_time(read_time(text, today)[0], today)[0]


def _two_periods(text: str, today: date, earlier: Optional[tuple[date, date]]) -> Optional[tuple[tuple[date, date], tuple[date, date]]]:
    """The two periods a question sets side by side, the one it is about
    first. Only one named: the other is the one just before it ("this month vs
    the month before"), or after it ("compared to last month" is about this
    month). None named, "vs the period before": the earlier question's days."""
    versus = _VERSUS.search(text)
    compare = _COMPARE.search(text)
    m = versus or (_AND.search(text, compare.end()) if compare else None)
    if not m:
        return None
    left, right = text[:m.start()], text[m.end():]
    than = m[0].lower().startswith("than")
    a, b = _named_days(left, today), _named_days(right, today)
    if a and b:
        return a, b
    if a and (not than or _BEFORE.match(right)):
        return a, _shift(*a, back=True)
    if b and not than:
        return _shift(*b, back=False), b
    if not (a or b) and earlier and _BEFORE.match(right):
        return earlier, _shift(*earlier, back=True)
    return None


def _named_days(text: str, today: date) -> Optional[tuple[date, date]]:
    """The first and last day the text names, up to today for "since"."""
    after, start, end = read_time(text, today)
    if after == text or not start:
        return None
    return start, end or today


def _shift(start: date, end: date, *, back: bool) -> tuple[date, date]:
    """The period of the same length just before or after: whole months stay
    whole months (December before January), any other span moves by its days."""
    if start.day == 1 and end == _month_end(end):
        months = (end.year - start.year) * 12 + end.month - start.month + 1
        first = _add_months(start, -months if back else months)
        return first, _month_end(_add_months(first, months - 1))
    days = timedelta(days=(end - start).days + 1)
    return (start - days, end - days) if back else (start + days, end + days)


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.year * 12 + d.month - 1 + n, 12)
    return date(y, m + 1, 1)


def _month_end(d: date) -> date:
    return _add_months(d, 1) - timedelta(days=1)


def _read_figure(query: Query, figure: str, today: date, said_days: bool, named: list[str]) -> None:
    """A budget or the savings goal is a month's, the one named ("last month")
    or this one; bills are the days ahead, a week or up to the day named ("due
    this month"). The goal and bills are about everything; a budget is every
    one, or those of the categories the words themselves name."""
    query.aggregation, query.aggregation_defaulted, query.range_defaulted = figure, False, False
    if figure == "bills":
        end = query.date_to if said_days and query.date_to and query.date_to > today else today + timedelta(days=BILL_DAYS)
        query.date_from, query.date_to = today, min(end, today + timedelta(days=62))
    else:
        start = query.date_from if said_days and query.date_from else today
        query.date_from, query.date_to = start.replace(day=1), _month_end(start)
    if figure == "budget":
        query.transaction_type, query.keyword = "Expense", ""
        if not named:
            query.categories, query.exclude_categories = [], []
    else:
        query.categories, query.exclude_categories, query.keyword, query.transaction_type = [], [], "", None
    query.amount_min = query.amount_max = None


def _read_share(session: Session, query: Query) -> None:
    """A part of all spending, or of all income. "How much of my income goes to
    rent" divides spending on rent by income, so the part and the whole can be
    of different kinds: the part is income only if everything it names is."""
    income = {c.name for c in CategoryRepository(session).list() if c.is_income}
    whole = query.transaction_type or "Expense"
    named_income = bool(query.categories) and all(c in income for c in query.categories)
    query.aggregation, query.aggregation_defaulted, query.share_of = "share", False, whole
    query.transaction_type = "Income" if named_income or (whole == "Income" and not query.categories) else "Expense"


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
        + written("ask_understand_task")
    )


def _question_system_message(categories: list[str], essential: list[str], discretionary: list[str]) -> str:
    """The names are spelled out because the schema only says which are valid,
    not that "food" is Food-Order. Dates are worked out in compute(): a small
    model gets date arithmetic wrong. The words: prompts/ask_understand.md."""
    return written("ask_understand", name=active_username(), categories=", ".join(categories),
                   essential=", ".join(essential) or "(none)", discretionary=", ".join(discretionary) or "(none)")


# ---------- compute ----------

def compute(session: Session, query: Query) -> Result:
    """Every kind of answer comes from the same matching transactions."""
    date_from, date_to, period = _period(query)
    ids = {c.name: c.id for c in CategoryRepository(session).list()}

    def matching(start: Optional[date], end: Optional[date]) -> list[Transaction]:
        return TransactionRepository(session).filter(
            category_ids=[ids[n] for n in query.categories or query.exclude_categories] or None,
            category_exclude=bool(query.exclude_categories and not query.categories),
            transaction_type=query.transaction_type, date_from=start, date_to=end, search=query.keyword or None,
            amount_min=query.amount_min, amount_max=query.amount_max,
        )
    rows = matching(date_from, date_to)

    breakdown: list[dict] = []
    whole = 0.0
    if query.aggregation == "compare" and query.compare_from and query.compare_to:
        before = matching(query.compare_from, query.compare_to)
        breakdown = [{"name": name, "from": str(start), "total": round(sum(r.amount for r in got), 2), "count": len(got)}
                     for name, start, got in ((period, date_from, rows), (_named(query.compare_from, query.compare_to),
                                                                           query.compare_from, before))]
        value = breakdown[0]["total"]
        rows = sorted([*rows, *before], key=lambda r: r.date, reverse=True)
    elif query.aggregation == "budget" and date_from:
        wanted = set(query.categories)
        goals = [g for g in budget_vs_actual(session, f"{date_from.year:04d}-{date_from.month:02d}")
                 if g["goal"] > 0 and (not wanted or g["category"] in wanted) and g["category"] not in query.exclude_categories]
        breakdown = [{"name": g["category"], "total": g["actual"], "goal": g["goal"], "kind": g["kind"], "count": 0} for g in goals]
        value, whole = round(sum(g["total"] for g in breakdown), 2), round(sum(g["goal"] for g in breakdown), 2)
        names = {g["name"] for g in breakdown}
        rows = [r for r in rows if r.category.name in names]
        for g in breakdown:
            g["count"] = sum(1 for r in rows if r.category.name == g["name"])
    elif query.aggregation == "goal" and date_from:
        progress = savings_goal_progress(session, f"{date_from.year:04d}-{date_from.month:02d}")
        value, whole, rows = (progress["actual"], progress["goal"], []) if progress else (0.0, 0.0, [])
    elif query.aggregation == "bills" and date_from and date_to:
        breakdown = [{"name": b["name"], "total": b["amount"], "due": b["due"], "late": b["late"], "count": 1}
                     for b in bills_due(session, date_from, (date_to - date_from).days)]
        value, rows = round(sum(b["total"] for b in breakdown), 2), []
    elif query.aggregation == "share":
        value = sum(r.amount for r in rows)
        whole = sum(r.amount for r in TransactionRepository(session).filter(
            transaction_type=query.share_of, date_from=date_from, date_to=date_to))
    elif query.aggregation in GROUPED:
        breakdown = _groups(query, rows)
        top = max(breakdown, key=lambda g: g["total"]) if breakdown else None
        value = top["total"] if top else 0.0
    elif query.aggregation == "biggest":
        rows = sorted(rows, key=lambda r: (-r.amount, r.date))[:query.shown]
        value = rows[0].amount if rows else 0.0
    elif query.aggregation == "count":
        value = float(len(rows))
    else:
        value = sum(r.amount for r in rows)
        if query.aggregation == "avg":
            value = value / len(rows) if rows else 0.0
    return Result(date_from, date_to, period, rows, value, breakdown, whole)


def _groups(query: Query, rows: list[Transaction]) -> list[dict]:
    """By category or shop, the biggest first, or every month in order."""
    totals: dict[str, float] = {}
    counts: Counter = Counter()
    names: dict[str, Counter] = {}
    for r in rows:
        if query.aggregation == "by_month":
            key = f"{r.date.year:04d}-{r.date.month:02d}"
        elif query.aggregation == "by_shop":
            key = merchant_key(r.description)
            names.setdefault(key, Counter())[r.description.strip()] += 1
        else:
            key = r.category.name
        totals[key] = totals.get(key, 0.0) + r.amount
        counts[key] += 1
    if query.aggregation == "by_month":
        return [{"name": _month_name(k), "key": k, "total": round(totals[k], 2), "count": counts[k]} for k in sorted(totals)]
    groups = [{"name": merchant_name(k, names[k]) if k in names else k, "total": round(t, 2), "count": counts[k]}
              for k, t in totals.items()]
    return sorted(groups, key=lambda g: -g["total"])[:query.shown]


def _month_name(key: str) -> str:
    return date(int(key[:4]), int(key[5:]), 1).strftime("%B %Y")


def _days(start: Optional[date], end: Optional[date]) -> str:
    """The days a question named, as words: "in December 2026", "on 5 Jan 2027"."""
    def day(d: date) -> str:
        return f"{d.day} {d.strftime('%b %Y')}"
    if start and end:
        if start == end:
            return f"on {day(start)}"
        month_end = (date(end.year + end.month // 12, end.month % 12 + 1, 1) - timedelta(days=1))
        if start.day == 1 and end == month_end:
            if (start.year, start.month) == (end.year, end.month):
                return f"in {start.strftime('%B %Y')}"
            if start.month == 1 and end.month == 12:
                return f"in {start.year}" if start.year == end.year else f"from {start.year} to {end.year}"
            return f"from {start.strftime('%B %Y')} to {end.strftime('%B %Y')}"
        return f"from {day(start)} to {day(end)}"
    return f"since {day(start)}" if start else f"until {day(end)}" if end else "all time"


def _named(start: Optional[date], end: Optional[date]) -> str:
    """"last month" when the days are exactly that, else the days in words."""
    named = next((RANGE_LABELS[r] for r in ("this_week", "this_month", "last_month", "this_year")
                  if resolve_named_range(r) == (start, end)), None)
    return named or _days(start, end)


def _period(query: Query) -> tuple[Optional[date], Optional[date], str]:
    today, n = date.today(), query.range_n
    if query.aggregation == "bills" and query.date_from and query.date_to:
        days, end = (query.date_to - query.date_from).days, query.date_to
        label = f"in the next {days} days" if days == BILL_DAYS else f"by {end.day} {end.strftime('%b')}"
        return query.date_from, query.date_to, label
    if query.date_from or query.date_to:
        return query.date_from, query.date_to, _named(query.date_from, query.date_to)
    if query.range_type in ("last_n_days", "last_n_months"):
        unit, days = ("day", 1) if query.range_type == "last_n_days" else ("month", 30)
        return today - timedelta(days=days * n), today, f"the last {n} {unit}{_s(n)}"
    return *resolve_named_range(query.range_type), RANGE_LABELS[query.range_type]


AGGREGATION_CHIPS = {"sum": "total", "count": "how many", "avg": "average", "breakdown": "by category",
                     "by_month": "by month", "by_shop": "by shop", "biggest": "biggest", "compare": "compared",
                     "share": "share", "budget": "budget", "goal": "savings goal", "bills": "bills due"}


def _chips(query: Query, cur: str = "") -> list[str]:
    """What the question was read as, in a few words: shown before the answer."""
    chips = [{"Income": "Income", "Expense": "Spending"}.get(query.transaction_type or "", "Income and spending")]
    chips += query.categories or [f"not {c}" for c in query.exclude_categories] or ["All categories"]
    if query.keyword:
        chips.append(f'"{query.keyword}"')
    if query.amount_min is not None or query.amount_max is not None:
        chips.append(query.amounts(cur).strip())
    period = _period(query)[2]
    chips.append(f"{_bare(period)} vs {_bare(_named(query.compare_from, query.compare_to))}" if query.aggregation == "compare" else period)
    label = AGGREGATION_CHIPS[query.aggregation]
    if query.aggregation in FIGURES:
        chips = chips[:2] if query.aggregation == "budget" else []  # the goal and bills are about everything
        return [*chips, period, label]
    if query.aggregation == "share":
        label = f"share of {'income' if query.share_of == 'Income' else 'spending'}"
    chips.append(f"{label} {query.top_n}" if query.top_n and query.aggregation == "biggest" else
                 f"top {query.top_n} {label}" if query.top_n else label)
    return chips


def _lead(query: Query, result: Result) -> Optional[str]:
    """What the headline figure is, under it on the card."""
    top = result.top
    if query.aggregation == "compare" and result.breakdown:
        now, then = result.breakdown
        name = _bare(now["name"])
        if result.date_from and result.date_to and result.date_from <= date.today() < result.date_to:
            name += " so far"  # 2 days of January against all of December
        if not then["total"]:
            return f"{name}: nothing in {_bare(then['name'])} to compare"
        change = (now["total"] - then["total"]) / then["total"] * 100
        way = "up" if change > 0 else "down"
        return f"{name}, the same as {_bare(then['name'])}" if not round(change, 1) else \
            f"{name}, {way} {_pct(abs(change))}% on {_bare(then['name'])}"
    if query.aggregation == "budget":
        if not result.whole:
            return None
        over = [g for g in result.breakdown if g["kind"] == "cap" and g["total"] > g["goal"]]
        what = f"the {result.breakdown[0]['name']} budget" if len(result.breakdown) == 1 else "your budgets"
        return f"{_pct(result.share)}% of {what} {result.period}" + (f", {len(over)} over" if over and len(result.breakdown) > 1 else "")
    if query.aggregation == "goal":
        return f"{_pct(result.share)}% of your savings goal {result.period}" if result.whole else None
    if query.aggregation == "bills":
        if not result.breakdown:
            return None
        first = result.breakdown[0]
        return f"{first['name']} next, {_day(first['due'])}" + (" (late)" if first["late"] else "")
    if query.aggregation == "share":
        return f"{_pct(result.share)}% of your {_whole_word(query)} {result.period}" if result.whole else None
    if query.aggregation in GROUPED:
        kind = {"breakdown": "the top category", "by_month": "the highest month", "by_shop": "the top shop"}[query.aggregation]
        return f"{top['name']}, {kind}" if top else None
    if query.aggregation == "biggest" and result.rows:
        first = result.rows[0]
        return f"{first.description}, {first.date.day} {first.date.strftime('%b %Y')}: the biggest of {len(result.rows)}"
    return None


def _chart(query: Query, result: Result) -> Optional[dict]:
    """The found figure spread out: by category for a breakdown, else by day
    (a month or less) or by month, every day or month in the range up to
    today, empty ones too. None when there'd be one bar or none."""
    if query.aggregation == "compare":  # the two periods, the earlier first
        points = [{"key": _bare(g["name"]), "value": g["total"]} for g in sorted(result.breakdown, key=lambda g: g["from"])]
        return {"by": "period", "points": points} if len(points) > 1 else None
    if query.aggregation == "bills":  # each bill, soonest first
        points = [{"key": b["name"], "value": b["total"]} for b in result.breakdown]
        return {"by": "shop", "points": points} if len(points) > 1 else None
    if query.aggregation in ("share", "budget", "goal"):  # a part of one whole: the sentence says it
        return None
    if query.aggregation in ("breakdown", "by_shop"):
        points = [{"key": b["name"], "value": b["total"]} for b in result.breakdown]
        by = "category" if query.aggregation == "breakdown" else "shop"
        return {"by": by, "points": points} if len(points) > 1 else None
    if not result.rows or query.aggregation == "biggest":  # the rows are the answer
        return None
    dates = [r.date for r in result.rows]
    start, end = result.date_from or min(dates), result.date_to or max(dates)
    end = max(min(end, date.today()), max(dates))  # "this year" ends in December: no bars for months to come
    by_day = (end - start).days <= 31 and query.aggregation != "by_month"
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


def _search(query: Query, result: Result) -> Optional[dict]:
    """The exact search, with real dates: opens the same rows on the Transactions page later
    (for a comparison, the days from the first period's start to the last one's end)."""
    if query.aggregation in ("goal", "bills"):  # no rows behind the figure
        return None
    start, end = result.date_from, result.date_to
    if query.aggregation == "compare" and start and end and query.compare_from and query.compare_to:
        start, end = min(start, query.compare_from), max(end, query.compare_to)
    return {"from": start.isoformat() if start else None,
            "to": end.isoformat() if end else None,
            "categories": query.categories, "exclude_categories": query.exclude_categories,
            "transaction_type": query.transaction_type, "keyword": query.keyword,
            "amount_min": query.amount_min, "amount_max": query.amount_max}


def _s(n: float) -> str:
    return "" if n == 1 else "s"


def _pct(n: float) -> str:
    """34, 4.5, 0.3: one place after the point only while it matters."""
    return f"{n:.0f}" if n >= 10 or n == round(n) else f"{n:.1f}"


def _day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%b')}"


def _bare(period: str) -> str:
    """"in December 2026" as "December 2026", for where a sentence doesn't go on."""
    return re.sub(r"^(?:in|on) ", "", period)


def _whole_word(query: Query) -> str:
    return "income" if query.share_of == "Income" else "spending"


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
        + written("ask_answer_task")
    )
    # No earlier exchanges in there, on purpose: the model once copied "last
    # month" from one into an answer about this year, and an earlier answer
    # may itself have been wrong.
    return prompt, written("ask_answer", name=active_username())


def _plain_sentence(query: Query, result: Result, cur: str) -> str:
    scope, kind, period, value = query.scope + query.amounts(cur), query.type_label, result.period, result.value
    if query.aggregation == "compare" and result.breakdown:
        now, then = result.breakdown
        diff = now["total"] - then["total"]
        change = f"the same as {then['name']}" if not round(diff) else \
            f"{cur}{abs(diff):,.0f} {'more' if diff > 0 else 'less'} than {then['name']} ({cur}{then['total']:,.0f})"
        verb = "received" if query.transaction_type == "Income" else "spent"
        return f"You {verb} {cur}{now['total']:,.0f} {scope}{kind} {now['name']}, {change}."
    if query.aggregation in FIGURES:
        return _figure_sentence(query, result, cur)
    if query.aggregation == "share":
        if not result.whole:
            return f"No {_whole_word(query)} found {period}."
        return (f"{cur}{value:,.0f} {scope}{kind} {period} was {_pct(result.share)}% of your "
                f"{_whole_word(query)} ({cur}{result.whole:,.0f}).")
    if query.aggregation in (*GROUPED, "biggest") and not (result.breakdown or result.rows):
        return f"No transactions found {scope}{kind} {period}."
    if query.aggregation in GROUPED:
        top = result.top or {}
        kind_of = {"breakdown": "top category", "by_month": "highest month", "by_shop": "top shop"}[query.aggregation]
        return f"Your {kind_of} {scope} {period} was {top['name']} at {cur}{top['total']:,.0f}."
    if query.aggregation == "biggest":
        first = result.rows[0]
        return (f"Your biggest transaction {scope}{kind} {period} was {first.description} at {cur}{first.amount:,.0f}, "
                f"on {first.date.day} {first.date.strftime('%b %Y')}.")
    if query.aggregation == "count":
        return f"You had {int(value)} transaction{_s(value)} {scope}{kind} {period}."
    if query.aggregation == "avg":
        return f"Your average transaction {scope}{kind} {period} was {cur}{value:,.0f}."
    if query.transaction_type == "Income":
        return f"You received {cur}{value:,.0f} {scope} {period}."
    return f"You spent {cur}{value:,.0f} {scope}{kind} {period}."


def _figure_sentence(query: Query, result: Result, cur: str) -> str:
    """A budget, the savings goal or the bills due, said plainly."""
    period, value, whole = result.period, result.value, result.whole
    if query.aggregation == "bills":
        bills = result.breakdown
        if not bills:
            return f"No bills are due {period}."
        named = ", ".join(f"{b['name']} {'was due' if b['late'] else 'on'} {_day(b['due'])} ({cur}{b['total']:,.0f})" for b in bills[:5])
        more = f" and {len(bills) - 5} more" if len(bills) > 5 else ""
        return f"{len(bills)} bill{_s(len(bills))} due {period}, {cur}{value:,.0f} in all: {named}{more}."
    if query.aggregation == "goal":
        if not whole:
            return f"No savings goal is set for {period}."
        return f"You saved {cur}{value:,.0f} of your {cur}{whole:,.0f} goal {period} ({_pct(result.share)}%)."
    if not whole:
        return f"No budget is set {query.scope} {period}." if query.categories else f"No budgets are set {period}."
    left = whole - value
    what = f"your {cur}{whole:,.0f} {result.breakdown[0]['name']} budget" if len(result.breakdown) == 1 else f"{cur}{whole:,.0f} budgeted"
    text = f"You spent {cur}{value:,.0f} of {what} {period}: " + \
        (f"{cur}{left:,.0f} left." if left >= 0 else f"{cur}{-left:,.0f} over.")
    over = [g for g in result.breakdown if g["kind"] == "cap" and g["total"] > g["goal"]]
    if over and len(result.breakdown) > 1:
        text += " Over: " + ", ".join(f"{g['name']} by {cur}{g['total'] - g['goal']:,.0f}" for g in over[:5]) + "."
    return text


def _category_lines(breakdown: list[dict], cur: str) -> str:
    return "\n".join(f"- {r.get('name', r.get('category'))}: {cur}{r['total']:,.0f}" for r in breakdown)


def _computed_line(query: Query, result: Result, cur: str) -> str:
    about, n = f"{query.scope}{query.amounts(cur)}{query.type_label}, {result.period}", len(result.rows)
    if query.aggregation == "compare" and result.breakdown:
        now, then = result.breakdown
        diff = now["total"] - then["total"]
        lines = "\n".join(f"- {g['name']}: {cur}{g['total']:,.0f} from {g['count']} transaction{_s(g['count'])}" for g in result.breakdown)
        return (f"Computed comparison ({query.scope}{query.amounts(cur)}{query.type_label}):\n{lines}\n"
                f"- Difference: {cur}{abs(diff):,.0f} {'more' if diff >= 0 else 'less'} in {now['name']}\n")
    if query.aggregation in FIGURES:
        return f"Computed answer: {_figure_sentence(query, result, cur)}\n"
    if query.aggregation == "share":
        return (f"Computed answer: {cur}{result.value:,.0f} {about} is {_pct(result.share)}% of all "
                f"{_whole_word(query)} in that period ({cur}{result.whole:,.0f}).\n")
    if query.aggregation in GROUPED:
        by = {"breakdown": "by category", "by_month": "by month", "by_shop": "by shop"}[query.aggregation]
        return (f"Computed breakdown {by} ({about}):\n"
                f"{_category_lines(result.breakdown, cur) or '- (none)'}\n")
    if query.aggregation == "biggest":
        lines = "\n".join(f"- {r.date.isoformat()} {r.description}: {cur}{r.amount:,.0f}" for r in result.rows)
        return f"Computed answer: the {n} biggest transaction{_s(n)} ({about}):\n{lines or '- (none)'}\n"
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
    if query.aggregation == "compare":
        return all(f"{g['total']:,.0f}" in text for g in result.breakdown)
    if query.aggregation == "share":
        return f"{_pct(result.share)}%" in text or f"{_pct(result.share)} per" in text
    if query.aggregation in GROUPED:
        top = result.top
        return top is None or (top["name"] in text and f"{top['total']:,.0f}" in text)
    return (str(int(result.value)) if query.aggregation == "count" else f"{result.value:,.0f}") in text


# ---------- judge ----------

def judge(question: str, query: Query, result: Result, corrections: list[AskCorrection]) -> tuple[str, list[str]]:
    """How sure to be, with the reasons. Never asked of the model: a small one
    gives a good-looking number that means nothing."""
    similar = next((c for c in corrections if _word_overlap(question, c.question) > 0.5), None)
    reasons = []
    found_nothing = not (result.rows or result.breakdown or result.whole)
    if found_nothing:
        reasons.append("Nothing was found for this question" if query.aggregation in FIGURES
                       else "No matching transactions were found for this query")
    if query.range_defaulted:
        reasons.append('Could not identify a specific time period, defaulted to "this month"')
    if query.aggregation_defaulted:
        reasons.append('Could not identify how to aggregate, defaulted to "sum"')
    if similar:
        reasons.append(f'A similar question was corrected before: "{similar.note}"')
    if found_nothing or similar:
        return "low", reasons
    return ("medium" if reasons else "high"), reasons


def _word_overlap(a: str, b: str) -> float:
    wa, wb = set(a.lower().split()), set(b.lower().split())
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0
