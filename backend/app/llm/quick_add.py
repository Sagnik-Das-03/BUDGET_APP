"""Turns "Zomato 250 yesterday" into a draft transaction, without the model.

The amount and the day are read by the same rules as a search. The category
and the type come from what this profile's transactions with those words were
filed under, its category names, and the rules it has learned. Only when none
of them knows is the category left empty, for the page to ask the model about
while the rest is already filled in."""
import re
from collections import Counter
from datetime import date, timedelta
from typing import NamedTuple, Optional

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.money import currency
from app.money.amounts import NUMBER, number
from app.llm.rules import FILLER, Rules, starting_with, stem, words
from app.llm.search import read_time
from app.models import Category, Transaction
from app.repositories.categories import CategoryRepository
from app.core.utils import normalize_description

_NUMBER = re.compile(rf"(?<![\w.,/-]){NUMBER}", re.IGNORECASE)
_LOOSE_NUMBER = re.compile(rf"(?:{currency.PREFIX}\s*)?\d[\d,]*(?:\.\d+)?", re.IGNORECASE)  # "zomato250"
_MEASURE = re.compile(r"\d\s*[lm]$", re.IGNORECASE)  # "milk 2 l" is hardly 2 lakh
_TOMORROW = re.compile(r"\btomorrow\b", re.IGNORECASE)
_DAY = re.compile(r"\b(?:on\s+)?(?:the\s+)?(\d{1,2})(?:st|nd|rd|th)\b", re.IGNORECASE)
_DAY_MONTH = re.compile(r"\b(?:on\s+)?(\d{1,2})/(\d{1,2})(?:/(\d{2}))?\b(?!/)", re.IGNORECASE)
_EDGE = r"(?:spent|paid|pay|got|received|for|on|of|a|an|the|to|at|in|from|by)"
_EDGES = re.compile(rf"^(?:{_EDGE}\b\s*)+|(?:\s*\b{_EDGE})+$", re.IGNORECASE)

_PAID = re.compile(r"\b(?:spent|paid|pay|bought|debited)\b", re.IGNORECASE)
_RECEIVED = re.compile(r"\b(?:received|credited|earned|refund(?:ed)?|cashback|reimbursed|reimbursement)\b", re.IGNORECASE)
_INCOME = re.compile(r"\b(?:got|salary|paycheck|income|bonus|dividends?|interest|stipend)\b", re.IGNORECASE)


class Draft(NamedTuple):
    date: date
    description: str
    amount: Optional[float]
    transaction_type: str
    category: Optional[str]


def read_day(text: str, today: date) -> tuple[str, date]:
    """The text without its day, and the day: the last one that fits, today
    when it says none (or a whole month: "jan rent")."""
    m = _TOMORROW.search(text)
    if m:
        return f"{text[:m.start()]} {text[m.end():]}", today + timedelta(days=1)
    rest, first, last = read_time(text, today)
    if first and first == last:
        return rest, first
    for pattern in (_DAY_MONTH, _DAY):
        m = pattern.search(text)
        if not m:
            continue
        try:
            if pattern is _DAY_MONTH:
                day, month = int(m[1]), int(m[2])
                found = date(2000 + int(m[3]) if m[3] else today.year, month, day)
                if not m[3] and found > today:
                    found = found.replace(year=today.year - 1)
            else:
                found = next(d for d in (today - timedelta(days=n) for n in range(62)) if d.day == int(m[1]))
        except (ValueError, StopIteration):  # 31/02, 45th
            continue
        return f"{text[:m.start()]} {text[m.end():]}", found
    return text, today


def read_amount(text: str) -> tuple[str, Optional[float]]:
    """The text without its amount, and the amount. Of several numbers it is
    the one with a currency, else the largest: "iphone 15 for 80000"."""
    found = list(_NUMBER.finditer(text)) or list(_LOOSE_NUMBER.finditer(text))
    if not found:
        return text, None
    best = max(found, key=lambda m: (not m[0][0].isdecimal(), not _MEASURE.search(m[0]), number(m[0])))
    amount = number(best[0])
    return f"{text[:best.start()]} {text[best.end():]}", round(amount, 2) if amount > 0 else None


def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" .,-")
    return _EDGES.sub("", text).strip(" .,-") or text


def from_history(session: Session, description: str) -> tuple[Optional[str], Optional[str]]:
    """The category and type this profile would use. The same description's
    last one, else what most transactions with as many of its words have."""
    said = [w for w in words(description) if w not in FILLER and len(w) > 2 and not w.isdecimal()]
    if not said:
        return None, None
    rows = session.execute(
        select(Transaction.description, Category.name, Transaction.transaction_type, func.count(), func.max(Transaction.date))
        .join(Category, Transaction.category_id == Category.id)
        .where(Transaction.deleted_at.is_(None), or_(*(starting_with(Transaction.description, stem(w)) for w in said)))
        .group_by(Transaction.description, Category.name, Transaction.transaction_type)).all()

    base = normalize_description(description)
    same = [r for r in rows if normalize_description(r[0]) == base]
    if same:
        _, category, kind, *_ = max(same, key=lambda r: r[4])
        return category, kind.value

    past = [({stem(o) for o in words(r[0])}, r[1], r[2].value, r[3]) for r in rows]
    for size in range(len(said), 0, -1):
        best = (0, None, None)
        for i in range(len(said) - size + 1):
            window = [stem(w) for w in said[i:i + size]]
            counts: Counter = Counter()
            for own, category, kind, n in past:
                if own.issuperset(window):
                    counts[category, kind] += n
            if not counts:
                continue
            (category, kind), n = counts.most_common(1)[0]
            # "swiggy" filed under two categories alike says nothing.
            if n >= 0.6 * sum(counts.values()) and n > best[0]:
                best = (n, category, kind)
        if best[1]:
            return best[1], best[2]
    return None, None


def from_names(session: Session, description: str) -> Optional[str]:
    """A category named in the text: "birthday gift" is Gift."""
    said = {stem(w) for w in words(description)}
    return next((c.name for c in CategoryRepository(session).choosable() if {stem(w) for w in words(c.name)} <= said), None)


def read(session: Session, text: str, today: date) -> Draft:
    rest, day = read_day(text.strip(), today)
    rest, amount = read_amount(rest)
    description = _tidy(rest) or text.strip()

    rules = Rules(session)
    past, kind = from_history(session, description)
    category = (next(iter(rules.mentioned(description).values()), None) or from_names(session, description) or past
                or next(iter(rules.mentioned(description, least=0.6).values()), None))
    if _RECEIVED.search(text):
        kind = "Income"
    elif _PAID.search(text):
        kind = "Expense"
    elif not kind:
        kind = "Income" if _INCOME.search(text) else "Expense"
    # This user's own way of writing them: "Zomato (28/08/26)".
    return Draft(day, f"{description} ({day:%d/%m/%y})", amount, kind, category)
