"""Reads amounts out of a sentence: "over 5k", "> 500", "between 500 and 1000".
Used by the search box, Ask AI and quick add, so they all agree."""
import re
from typing import Optional

from app.money import currency

UNITS = {"k": 1e3, "thousand": 1e3, "l": 1e5, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5,
         "m": 1e6, "million": 1e6, "cr": 1e7, "crore": 1e7, "crores": 1e7}
NUMBER = (rf"(?:{currency.PREFIX}\s*)?\d[\d,]*(?:\.\d+)?(?:\s*(?:{'|'.join(sorted(UNITS, key=len, reverse=True))})\b)?"
          r"(?![\d.,]*\d)(?!\s*(?:days?|weeks?|months?|years?|times|st|nd|rd|th)\b)")
_THAN = r"\s+th[ae]n(?:\s+or\s+equals?(?:\s+to)?|\s+equals?(?:\s+to)?)?"  # "then" is a common slip
_MORE = (rf"(?:\b(?:no less{_THAN}|not less{_THAN}|not under|over|above|(?:more|greater|bigger|larger|higher){_THAN}|exceeding|at ?least"
         r"|min(?:imum)?(?: of)?|gte?)|>=?|=>|≥)")
_LESS = (rf"(?:\b(?:no more{_THAN}|not more{_THAN}|not over|under|below|(?:less|lower|smaller|cheaper){_THAN}|up ?to|at ?most"
         r"|max(?:imum)?(?: of)?|within|lte?)|<=?|=<|≤)")
_PATTERNS = [(re.compile(p, re.IGNORECASE), kind) for p, kind in (
    (rf"\b(?:between|from)\s+(?P<a>{NUMBER})\s*(?:and|to|-|–)\s*(?P<b>{NUMBER})", "range"),
    (rf"(?<![\w-])(?P<a>{NUMBER})\s*(?:to|-|–)\s*(?P<b>{NUMBER})", "range"),
    (rf"{_LESS}\s*(?P<a>{NUMBER})", "max"),
    (rf"{_MORE}\s*(?P<a>{NUMBER})", "min"),
    (rf"(?<![\w-])(?P<a>{NUMBER})\s*(?:or more|and more|or above|and above|or over|and up|plus\b|\+)", "min"),
    (rf"(?<![\w-])(?P<a>{NUMBER})\s*(?:or less|and less|or below|and below|or under|and under|max\b)", "max"),
    (rf"(?:\b(?:around|about|approximately|approx|roughly|near)|~)\s*(?P<a>{NUMBER})", "near"),
    (rf"(?:\b(?:exactly|equals?(?: to)?)|(?<![<>=])==?)\s*(?P<a>{NUMBER})", "exact"),
)]


def number(text: str) -> float:
    digits = re.search(r"\d[\d,]*(?:\.\d+)?", text)
    unit = text[digits.end():].strip().lower()
    return float(digits[0].replace(",", "")) * UNITS.get(unit, 1)


def plain(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _is_year(text: str) -> bool:
    return re.fullmatch(r"20\d\d", text.strip()) is not None


def read_amounts(text: str) -> tuple[str, Optional[float], Optional[float]]:
    """The text without its amounts, the smallest and the largest (both
    included, so "> 500" starts at 500.01, while "over 500" is meant loosely)."""
    low = high = None
    for pattern, kind in _PATTERNS:
        m = pattern.search(text)
        if not m or (kind == "range" and _is_year(m["a"]) and _is_year(m["b"])):
            continue
        a = number(m["a"])
        if kind == "range":
            b = number(m["b"])
            # "5-10k" is 5,000 to 10,000
            if a < b and a < 1000 <= b and not re.search(r"[a-z]\s*$", m["a"], re.IGNORECASE) and re.search(r"\d\s*[a-z]+$", m["b"], re.IGNORECASE):
                a *= UNITS[re.search(r"[a-z]+$", m["b"], re.IGNORECASE)[0].lower()]
            low, high = min(a, b), max(a, b)
        elif kind == "near":
            low, high = round(a * 0.9, 2), round(a * 1.1, 2)
        elif kind == "exact":
            low = high = a
        elif kind == "min":
            low = round(a + 0.01, 2) if re.match(r">(?!=)", m[0]) else a
        else:
            high = round(a - 0.01, 2) if re.match(r"<(?!=)", m[0]) else a
        text = f"{text[:m.start()]} {text[m.end():]}"
    return text, low, high


_ASKED_FOR = re.compile(r"(?<!\S)(?:txns?|transactions?)(?!\S)", re.IGNORECASE)


def as_typed_search(text: str) -> str:
    """For the search box, which looks for every word as it is typed:
    "zomato txns more than 1k" becomes "zomato >=1000"."""
    if '"' in text:
        return text
    for pattern, kind in _PATTERNS:
        if kind in ("min", "max"):
            sign = ">" if kind == "min" else "<"

            def short(m: re.Match) -> str:
                strict = re.match(r"[<>](?!=)", m[0])
                return f" {sign}{'' if strict else '='}{plain(number(m['a']))} "
            text = pattern.sub(short, text)
        elif kind == "exact":
            text = pattern.sub(lambda m: f" >={plain(number(m['a']))} <={plain(number(m['a']))} ", text)
    shorter = _ASKED_FOR.sub(" ", text)
    return shorter if shorter.strip() else text
