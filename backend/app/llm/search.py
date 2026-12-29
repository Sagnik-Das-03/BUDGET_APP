"""Turns a search sentence into the Transactions page's filters.

Rules read what has one right answer: times and amounts. The other words are
looked up in the profile itself: its categories, its accounts, and what its
transactions are called. Then come the rules it has learned (app/llm/rules.py).
A word found nowhere may be a slip of one that is ("zomto"). Only what is left
goes to the model, which picks a category for it. So the usual search needs no
model and no waiting, and a new shop is understood as soon as it has one transaction."""
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import get_close_matches
from typing import Callable, Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.money.amounts import NUMBER, number, plain, read_amounts
from app.models import Transaction
from app.llm.rules import FILLER, Rules, key, starting_with, stem, words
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
    used_rules: list[str] = field(default_factory=list)
    read_as: dict[str, str] = field(default_factory=dict)  # "zomto" -> "zomato"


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
_TOP = re.compile(r"\b(?:top|first|last|latest)\s+\d{1,3}\b|\b\d{1,3}\s+(?=(?:biggest|highest|largest|smallest|lowest|latest)\b)", re.IGNORECASE)
_BARE = re.compile(rf"(?<![\w.,/-]){NUMBER}(?![\w/-])", re.IGNORECASE)
# The spaces around are left to words(): \s* on both sides could make a long
# run of spaces slow to split (CodeQL).
_AND = re.compile(r"(?:,|&|\+|\band\b|\bor\b)", re.IGNORECASE)


class _Profile:
    """The words this profile knows."""

    def __init__(self, session: Session):
        self.session = session
        self.categories = {c.name: [stem(w) for w in words(c.name)] for c in CategoryRepository(session).list()}
        self.accounts = {a.name: [stem(w) for w in words(a.name)] for a in AccountRepository(session).list()}
        self.rules = Rules(session).used()
        self.used_rules: list[str] = []
        self.read_as: dict[str, str] = {}
        self._vocabulary: Optional[list[str]] = None

    def category(self, words: list[str]) -> Optional[str]:
        """Its whole name, or the beginning of exactly one ("food")."""
        stems = [stem(w) for w in words]
        exact = next((name for name, own in self.categories.items() if own == stems), None)
        begins = [name for name, own in self.categories.items() if own[:len(stems)] == stems]
        return exact or (begins[0] if len(begins) == 1 else None)

    def account(self, words: list[str]) -> Optional[str]:
        stems = [stem(w) for w in words]
        return next((name for name, own in self.accounts.items() if own == stems), None)

    def rule(self, part: list[str]) -> Optional[str]:
        phrase = key(" ".join(part))
        name = self.rules.get(phrase)
        if name:
            self.used_rules.append(phrase)
        return name

    def nearly(self, word: str) -> Optional[str]:
        """The word this profile has that is one slip away: "zomto" is zomato.
        Looked for only when the word itself is found nowhere."""
        if len(word) < 4 or not word.isalpha():
            return None
        if self._vocabulary is None:
            names = [*self.session.scalars(select(Transaction.description).where(Transaction.deleted_at.is_(None)).distinct()),
                     *self.categories, *self.accounts]
            self._vocabulary = sorted({w for name in names for w in words(name) if len(w) > 3 and w.isalpha()})
        same_start = [w for w in self._vocabulary if w[0] == word[0]]
        return next(iter(get_close_matches(word, same_start, n=1, cutoff=0.84)), None)

    def in_transactions(self, words: list[str]) -> Optional[str]:
        """How to search for these words, if some transaction has them all."""
        for form in (words, [stem(w) for w in words]):
            if any(len(w) < 2 for w in form):
                continue
            starts = []
            for column in (Transaction.description, Transaction.notes):
                starts.append([starting_with(column, w) for w in form])
            found = self.session.scalar(select(Transaction.id).where(
                Transaction.deleted_at.is_(None), or_(*(and_(*s) for s in starts))).limit(1))
            if found is not None:
                return " ".join(form)
        return None


def _resolve(text: str, profile: _Profile) -> tuple[list[str], list[str], list[str], list[str], list[str]]:
    """Categories, accounts, searches, amounts without a comparison, and words
    that mean nothing here."""
    categories, accounts, searches, numbers, unknown = [], [], [], [], []
    for part in _AND.split(text):
        said = words(part)
        missing, found, here, i = [], False, None, 0
        while i < len(said):
            for j in range(len(said), i, -1):
                window = said[i:j]
                if window[0] in FILLER or window[-1] in FILLER:
                    continue
                name = profile.account(window)
                if name:
                    accounts.append(name)
                    break
                name = profile.category(window)
                if name:
                    categories.append(name)
                    break
                search = None if window[0].isdecimal() and len(window) == 1 else profile.in_transactions([w for w in window if w not in FILLER])
                if search:
                    if here and i and said[i - 1] in ("from", "at"):
                        searches.remove(here)  # "groceries from blinkit" is about blinkit
                    searches.append(here := search)
                    break
                name = profile.rule(window)
                if name:
                    categories.append(name)
                    break
            else:
                if said[i].isdecimal():
                    if int(said[i]) >= 10:  # not the 2 of "2 coffees"
                        numbers.append(said[i])
                elif said[i] not in FILLER:
                    meant = profile.nearly(said[i])
                    if meant and meant != said[i] and said[i] not in profile.read_as.values():  # once only
                        profile.read_as[said[i]] = meant
                        said[i] = meant
                        continue
                    missing.append(said[i])
                i += 1
                continue
            found, i = True, j
        # "birthday cake from blinkit": what is known says enough.
        if missing and not found:
            unknown.append(" ".join(missing))
    return list(dict.fromkeys(categories)), list(dict.fromkeys(accounts)), list(dict.fromkeys(searches)), numbers, unknown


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
    rest = _TOP.sub(" ", rest)
    rest = _BARE.sub(lambda m: plain(int(number(m[0]))), rest)  # ₹1,200 and 1.2k are 1200

    wanted, *left_out = _EXCEPT.split(rest)
    unwanted = " , ".join(left_out)
    if _INCOME.search(wanted) or _EXPENSE.search(unwanted):
        out.type = "Income"
    elif _EXPENSE.search(wanted) or _INCOME.search(unwanted):
        out.type = "Expense"

    profile = _Profile(session)

    def resolve(part: str):
        categories, accounts, searches, numbers, unknown = _resolve(_INCOME.sub(" ", _EXPENSE.sub(" ", part)), profile)
        for phrase in unknown:
            out.used_model = True
            name = ask_model(phrase)
            (categories if name else searches).append(name or phrase)
        return list(dict.fromkeys(categories)), accounts, searches, numbers

    categories, accounts, searches, numbers = resolve(wanted)
    no_categories, no_accounts, no_searches, _ = resolve(unwanted)
    out.category, out.category_exclude = (categories, False) if categories else (no_categories, bool(no_categories))
    out.account, out.account_exclude = (accounts, False) if accounts else (no_accounts, bool(no_accounts))
    # A number alone stays in the search box, which finds 450 and 450.50.
    out.search = " ".join([*filter(None, [_search_text(searches, no_searches)]), *numbers])
    out.read_as = profile.read_as
    out.used_rules = profile.used_rules
    return out
