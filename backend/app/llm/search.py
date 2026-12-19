"""Turns a search sentence into the Transactions page's filters.

Rules read what has one right answer: times and amounts. The other words are
looked up in the profile itself: its categories, its accounts, and what its
transactions are called. Only a word found nowhere goes to the model, which
picks a category for it. So the usual search needs no model and no waiting,
and a new shop is understood as soon as it has one transaction."""
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable, Optional

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app import currency
from app.models import Transaction
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository

DAY = timedelta(days=1)


@dataclass
class Filters:
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    amount_min: Optional[float] = None
    amount_max: Optional[float] = None
    type: str = ""
    category: list[str] = field(default_factory=list)
    category_exclude: bool = False
    account: list[str] = field(default_factory=list)
    account_exclude: bool = False
    search: str = ""
    used_model: bool = False


# ---------- amounts ----------

_UNITS = {"k": 1e3, "thousand": 1e3, "l": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
          "m": 1e6, "million": 1e6, "cr": 1e7, "crore": 1e7, "crores": 1e7}
_N = (rf"(?:{currency.PREFIX}\s*)?\d[\d,]*(?:\.\d+)?(?:\s*(?:{'|'.join(sorted(_UNITS, key=len, reverse=True))})\b)?"
      r"(?![\d.,]*\d)(?!\s*(?:days?|weeks?|months?|years?|times|st|nd|rd|th)\b)")
_AMOUNTS = [(re.compile(p, re.IGNORECASE), kind) for p, kind in (
    (rf"\b(?:between|from)\s+(?P<a>{_N})\s*(?:and|to|-|–)\s*(?P<b>{_N})", "range"),
    (rf"(?<![\w-])(?P<a>{_N})\s*(?:to|-|–)\s*(?P<b>{_N})", "range"),
    (rf"(?:\b(?:no more than|not more than|not over|under|below|less than|lower than|smaller than|cheaper than|up ?to|at most|max(?:imum)?(?: of)?|within)|<=?)\s*(?P<a>{_N})", "max"),
    (rf"(?:\b(?:no less than|not less than|not under|over|above|more than|greater than|bigger than|larger than|higher than|exceeding|at least|min(?:imum)?(?: of)?)|>=?)\s*(?P<a>{_N})", "min"),
    (rf"(?<![\w-])(?P<a>{_N})\s*(?:or more|and more|or above|and above|or over|and up|plus\b|\+)", "min"),
    (rf"(?<![\w-])(?P<a>{_N})\s*(?:or less|and less|or below|and below|or under|and under|max\b)", "max"),
    (rf"(?:\b(?:around|about|approximately|approx|roughly|near)|~)\s*(?P<a>{_N})", "near"),
)]


def _number(text: str) -> float:
    digits = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    unit = text[digits.end():].strip().lower()
    return float(digits[0].replace(",", "")) * _UNITS.get(unit, 1)


def _is_year(text: str) -> bool:
    return re.fullmatch(r"20\d\d", text.strip()) is not None


def read_amounts(text: str) -> tuple[str, Optional[float], Optional[float]]:
    """The text without its amounts, the smallest and the largest."""
    low = high = None
    for pattern, kind in _AMOUNTS:
        m = pattern.search(text)
        if not m or (kind == "range" and _is_year(m["a"]) and _is_year(m["b"])):
            continue
        a = _number(m["a"])
        if kind == "range":
            b = _number(m["b"])
            # "5-10k" is 5,000 to 10,000
            if a < b and a < 1000 <= b and not re.search(r"[a-z]\s*$", m["a"], re.IGNORECASE) and re.search(r"\d\s*[a-z]+$", m["b"], re.IGNORECASE):
                a *= _UNITS[re.search(r"[a-z]+$", m["b"], re.IGNORECASE)[0].lower()]
            low, high = min(a, b), max(a, b)
        elif kind == "near":
            low, high = round(a * 0.9, 2), round(a * 1.1, 2)
        elif kind == "min":
            low = a
        else:
            high = a
        text = f"{text[:m.start()]} {text[m.end():]}"
    return text, low, high


# ---------- times ----------

_MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_M = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_COUNTS = {"a": 1, "an": 1, "one": 1, "two": 2, "couple of": 2, "couple": 2, "three": 3, "few": 3, "four": 4, "five": 5, "six": 6,
           "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12}
_C = rf"(?:\d{{1,3}}|{'|'.join(sorted(_COUNTS, key=len, reverse=True))})"
_IN = r"(?:\b(?:in|on|during|for|from|of|within|over|made in)\s+)?(?:\bthe\s+)?"


def _month_number(name: str) -> int:
    return next(i for i, m in enumerate(_MONTH_NAMES, 1) if m.startswith(name.lower()[:3]))


def _month(year: int, month: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, monthrange(year, month)[1])


def _months_earlier(d: date, n: int) -> date:
    year, month = divmod(d.year * 12 + d.month - 1 - n, 12)
    return date(year, month + 1, min(d.day, monthrange(year, month + 1)[1]))


def _named_month(name: str, year: Optional[str], today: date) -> tuple[date, date]:
    """Without a year: the last one that has begun."""
    number = _month_number(name)
    if year:
        return _month(int(year) if len(year) == 4 else 2000 + int(year), number)
    return _month(today.year if number <= today.month else today.year - 1, number)


def _span(word: str, unit: str, today: date) -> tuple[date, date]:
    """this/last week, month, quarter or year."""
    last = word != "this"
    if unit == "week":
        start = today - DAY * (today.weekday() + (7 if last else 0))
        return start, start + DAY * 6
    if unit == "month":
        d = _months_earlier(today.replace(day=1), 1 if last else 0)
        return _month(d.year, d.month)
    if unit == "quarter":
        start = _months_earlier(today.replace(month=(today.month - 1) // 3 * 3 + 1, day=1), 3 if last else 0)
        end = _months_earlier(start, -2)
        return start, _month(end.year, end.month)[1]
    year = today.year - (1 if last else 0)
    return date(year, 1, 1), date(year, 12, 31)


def _counted(count: str, unit: str, today: date) -> tuple[date, date]:
    """The last 3 months, counted back from today."""
    n = int(count) if count.isdigit() else _COUNTS[count.lower()]
    if unit in ("day", "week"):
        return today - DAY * (n * (7 if unit == "week" else 1) - 1), today
    return _months_earlier(today, n * (12 if unit == "year" else 1)) + DAY, today


def _ago(count: str, unit: str, today: date) -> tuple[date, date]:
    n = int(count) if count.isdigit() else _COUNTS[count.lower()]
    if unit in ("day", "week"):
        d = today - DAY * n * (7 if unit == "week" else 1)
        return d, d
    d = _months_earlier(today, n * (12 if unit == "year" else 1))
    return _month(d.year, d.month) if unit == "month" else (date(d.year, 1, 1), date(d.year, 12, 31))


def _single(d: date) -> tuple[date, date]:
    return d, d


def _day_of(day: str, name: str, year: Optional[str], today: date) -> tuple[date, date]:
    d = date(int(year) if year else today.year, _month_number(name), int(day))
    return _single(d if year or d <= today else d.replace(year=d.year - 1))


def _between_months(m: re.Match, today: date) -> tuple[date, date]:
    end = _named_month(m["m2"], m["y2"], today)[1]
    start = _named_month(m["m1"], m["y1"] or (str(end.year) if _month_number(m["m1"]) <= end.month else str(end.year - 1)), today)[0]
    return start, end


_OPEN = {"since": "from", "from": "from", "starting": "from", "after": "after", "before": "before", "until": "to", "till": "to"}


def _open_ended(word: str, span: tuple[date, date], today: date) -> tuple[Optional[date], Optional[date]]:
    kind = _OPEN[word.lower()]
    if kind in ("from", "after"):
        return (span[0] if kind == "from" else span[1] + DAY), today
    return None, (span[1] if kind == "to" else span[0] - DAY)


_Y = r"(?:(?:\s+|\s*')(?P<{0}>20\d\d|(?<=')\d\d))?"
_TIMES: list[tuple[re.Pattern, Callable]] = [(re.compile(p, re.IGNORECASE), read) for p, read in (
    (r"\b(?:all time|ever|of all time|so far|to date)\b", lambda m, t: None),
    (rf"{_IN}\b(?P<y>20\d\d)-(?P<m>\d\d)-(?P<d>\d\d)\b", lambda m, t: _single(date(int(m["y"]), int(m["m"]), int(m["d"])))),
    (rf"{_IN}\b(?P<d>\d{{1,2}})/(?P<m>\d{{1,2}})/(?P<y>20\d\d)\b", lambda m, t: _single(date(int(m["y"]), int(m["m"]), int(m["d"])))),
    (rf"\b(?:between|from)\s+(?P<m1>{_M})\b{_Y.format('y1')}\s*(?:to|and|-|–|until|till)\s*(?P<m2>{_M})\b{_Y.format('y2')}", _between_months),
    (r"\b(?:between|from)\s+(?P<a>20\d\d)\s*(?:to|and|-|–)\s*(?P<b>20\d\d)\b", lambda m, t: (date(int(m["a"]), 1, 1), date(int(m["b"]), 12, 31))),
    (rf"{_IN}\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m>{_M})\b{_Y.format('y')}", lambda m, t: _day_of(m["d"], m["m"], m["y"], t)),
    (rf"{_IN}\b(?P<m>{_M})\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\b(?:,?\s+(?P<y>20\d\d))?", lambda m, t: _day_of(m["d"], m["m"], m["y"], t)),
    (rf"\b(?P<w>since|from|starting|after|before|until|till)\s+(?:last\s+)?(?P<m>{_M})\b{_Y.format('y')}", lambda m, t: _open_ended(m["w"], _named_month(m["m"], m["y"], t), t)),
    (r"\b(?P<w>since|after|before|until|till)\s+(?P<y>20\d\d)\b", lambda m, t: _open_ended(m["w"], (date(int(m["y"]), 1, 1), date(int(m["y"]), 12, 31)), t)),
    (r"\b(?P<w>since|after|before|until|till)\s+(?P<l>last|this)\s+(?P<u>week|month|quarter|year)\b", lambda m, t: _open_ended(m["w"], _span(m["l"].lower(), m["u"].lower(), t), t)),
    (rf"{_IN}\b(?:last|past|previous)\s+(?P<n>{_C})\s+(?P<u>day|week|month|year)s?\b", lambda m, t: _counted(m["n"], m["u"].lower(), t)),
    (rf"\b(?P<n>{_C})\s+(?P<u>day|week|month|year)s?\s+ago\b", lambda m, t: _ago(m["n"], m["u"].lower(), t)),
    (rf"{_IN}\b(?P<w>this|current|last|previous|past)\s+(?P<u>week|month|quarter|year)(?:'s)?\b",
     lambda m, t: _span("this" if m["w"].lower() in ("this", "current") else "last", m["u"].lower(), t)),
    (rf"{_IN}\bday before yesterday\b", lambda m, t: _single(t - DAY * 2)),
    (rf"{_IN}\byesterday(?:'s)?\b", lambda m, t: _single(t - DAY)),
    (rf"{_IN}\btoday(?:'s)?\b", lambda m, t: _single(t)),
    (rf"{_IN}(?:last\s+)?\b(?P<d>{'|'.join(_WEEKDAYS)})\b",
     lambda m, t: _single(t - DAY * ((t.weekday() - _WEEKDAYS.index(m["d"].lower())) % 7 or (7 if "last" in m[0].lower() else 0)))),
    (rf"{_IN}(?:last\s+)?\b(?P<m>{_M})\b{_Y.format('y')}", lambda m, t: _named_month(m["m"], m["y"], t)),
    (rf"{_IN}\b(?P<y>20\d\d)\b", lambda m, t: (date(int(m["y"]), 1, 1), date(int(m["y"]), 12, 31))),
)]


def read_time(text: str, today: date) -> tuple[str, Optional[date], Optional[date]]:
    """The text without its time, the first and the last day."""
    for pattern, read in _TIMES:
        m = pattern.search(text)
        if not m:
            continue
        try:
            span = read(m, today)
        except ValueError:  # 31 June
            continue
        return (f"{text[:m.start()]} {text[m.end():]}", *(span or (None, None)))
    return text, None, None


# ---------- everything else ----------

_EXCEPT = re.compile(r"\b(?:except(?: for)?|excluding|exclude|without|other than|aside from|apart from|but not|not|non|minus)\b", re.IGNORECASE)
_EXPENSE = re.compile(r"\b(?:spend|spent|spending|spendings|expenses?|expenditures?|purchases?|bought|debits?|debited)\b", re.IGNORECASE)
_INCOME = re.compile(r"\b(?:incomes?|earnings?|earned|received|credited)\b", re.IGNORECASE)
_AND = re.compile(r"\s*(?:,|&|\+|\band\b|\bor\b)\s*", re.IGNORECASE)
_FILLER = set("""a about all am an any anything are at by did do does every everything find for from get give gave got had has have how i in is it
 list made make many me money much my of on only out paid pay payment payments please pull see show some something than that the them there these
 thing things this to total transaction transactions txn txns up was we were what whats when where which with you biggest highest largest smallest
 lowest top latest recent bill bills amount amounts amounting costing cost costs item items stuff related""".split())


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def _stem(word: str) -> str:
    """Enough to see that "rides" is "ride" and "gifts" is "gift"."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


class _Profile:
    """The words this profile knows."""

    def __init__(self, session: Session):
        self.session = session
        self.categories = {c.name: [_stem(w) for w in _words(c.name)] for c in CategoryRepository(session).list()}
        self.accounts = {a.name: [_stem(w) for w in _words(a.name)] for a in AccountRepository(session).list()}

    def category(self, words: list[str]) -> Optional[str]:
        """Its whole name, or the beginning of exactly one ("food")."""
        stems = [_stem(w) for w in words]
        exact = next((name for name, own in self.categories.items() if own == stems), None)
        begins = [name for name, own in self.categories.items() if own[:len(stems)] == stems]
        return exact or (begins[0] if len(begins) == 1 else None)

    def account(self, words: list[str]) -> Optional[str]:
        stems = [_stem(w) for w in words]
        return next((name for name, own in self.accounts.items() if own == stems), None)

    def in_transactions(self, words: list[str]) -> Optional[str]:
        """How to search for these words, if some transaction has them all."""
        for form in (words, [_stem(w) for w in words]):
            if any(len(w) < 2 for w in form):
                continue
            starts = []
            for column in (Transaction.description, Transaction.notes):
                text = func.lower(column)
                starts.append([or_(text.startswith(w, autoescape=True), text.contains(f" {w}", autoescape=True)) for w in form])
            found = self.session.scalar(select(Transaction.id).where(
                Transaction.deleted_at.is_(None), or_(*(and_(*s) for s in starts))).limit(1))
            if found is not None:
                return " ".join(form)
        return None


def _resolve(text: str, profile: _Profile) -> tuple[list[str], list[str], list[str], list[str]]:
    """Categories, accounts, searches, and words that mean nothing here."""
    categories, accounts, searches, unknown = [], [], [], []
    for part in _AND.split(text):
        words = _words(part)
        missing, found, here, i = [], False, None, 0
        while i < len(words):
            for j in range(len(words), i, -1):
                window = words[i:j]
                if window[0] in _FILLER or window[-1] in _FILLER:
                    continue
                name = profile.account(window)
                if name:
                    accounts.append(name)
                    break
                name = profile.category(window)
                if name:
                    categories.append(name)
                    break
                search = profile.in_transactions([w for w in window if w not in _FILLER])
                if search:
                    if here and i and words[i - 1] in ("from", "at"):
                        searches.remove(here)  # "groceries from blinkit" is about blinkit
                    searches.append(here := search)
                    break
            else:
                if words[i] not in _FILLER:
                    missing.append(words[i])
                i += 1
                continue
            found, i = True, j
        # "birthday cake from blinkit": what is known says enough.
        if missing and not found:
            unknown.append(" ".join(missing))
    return list(dict.fromkeys(categories)), list(dict.fromkeys(accounts)), list(dict.fromkeys(searches)), unknown


def _search_text(searches: list[str], leave_out: list[str]) -> str:
    def quoted(s: str) -> str:
        return f'"{s}"' if " " in s else s
    wanted = searches[0] if len(searches) == 1 else "|".join(quoted(s) for s in searches)
    return " ".join([wanted, *(f"-{quoted(s)}" for s in leave_out)]).strip()


def parse(session: Session, text: str, today: date, ask_model: Callable[[str], Optional[str]]) -> Filters:
    """ask_model gets words found nowhere, and answers with a category or None."""
    out = Filters()
    rest, out.amount_min, out.amount_max = read_amounts(text)
    rest, out.date_from, out.date_to = read_time(rest, today)

    wanted, *left_out = _EXCEPT.split(rest)
    unwanted = " , ".join(left_out)
    if _INCOME.search(wanted) or _EXPENSE.search(unwanted):
        out.type = "Income"
    elif _EXPENSE.search(wanted) or _INCOME.search(unwanted):
        out.type = "Expense"

    profile = _Profile(session)

    def resolve(part: str):
        categories, accounts, searches, unknown = _resolve(_INCOME.sub(" ", _EXPENSE.sub(" ", part)), profile)
        for words in unknown:
            out.used_model = True
            name = ask_model(words)
            (categories if name else searches).append(name or words)
        return list(dict.fromkeys(categories)), accounts, searches

    categories, accounts, searches = resolve(wanted)
    no_categories, no_accounts, no_searches = resolve(unwanted)
    out.category, out.category_exclude = (categories, False) if categories else (no_categories, bool(no_categories))
    out.account, out.account_exclude = (accounts, False) if accounts else (no_accounts, bool(no_accounts))
    out.search = _search_text(searches, no_searches)
    return out
