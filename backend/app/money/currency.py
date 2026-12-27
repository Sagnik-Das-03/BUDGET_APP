"""Which currency a profile's amounts are in. Only how a number looks changes;
nothing is ever converted, and nothing adds up two currencies."""
import math
import re
from typing import NamedTuple, Optional

from sqlalchemy.orm import Session

from app.core.db import session_for
from app.repositories.app_settings import AppSettingRepository
from app.security.user_registry import registry

CURRENCY_KEY = "currency"
DEFAULT = "INR"
_LAKH, _THOUSANDS = "en-IN", "en-US"  # 1,00,000 or 100,000


class Currency(NamedTuple):
    code: str
    name: str
    symbol: str  # goes right before the number, so a letter code ends in a space
    grouping: str = _THOUSANDS

    @property
    def shown(self) -> dict:
        """What the frontend needs to write an amount (lib/format.ts)."""
        return {"code": self.code, "symbol": self.symbol, "grouping": self.grouping}

    @property
    def sheet_pattern(self) -> str:
        symbol = self.symbol if len(self.symbol) == 1 else f'"{self.symbol}"'
        return f"{symbol}#,##0.00"

    @property
    def in_text(self) -> str:
        """For the AI's prompts and answers, which have always said Rs."""
        return "Rs " if self.code == "INR" else self.symbol


CURRENCIES = {c.code: c for c in (
    Currency("INR", "Indian rupee", "₹", _LAKH),
    Currency("USD", "US dollar", "$"),
    Currency("EUR", "Euro", "€"),
    Currency("GBP", "British pound", "£"),
    Currency("AED", "UAE dirham", "AED "),
    Currency("AUD", "Australian dollar", "A$"),
    Currency("BDT", "Bangladeshi taka", "৳", _LAKH),
    Currency("CAD", "Canadian dollar", "C$"),
    Currency("CHF", "Swiss franc", "CHF "),
    Currency("CNY", "Chinese yuan", "CN¥"),
    Currency("JPY", "Japanese yen", "¥"),
    Currency("MYR", "Malaysian ringgit", "RM "),
    Currency("NPR", "Nepalese rupee", "NPR ", _LAKH),
    Currency("PKR", "Pakistani rupee", "PKR ", _LAKH),
    Currency("SAR", "Saudi riyal", "SAR "),
    Currency("SGD", "Singapore dollar", "S$"),
)}

# Any of them in front of a number, longest first so "A$" isn't read as "$".
_WRITTEN = {c.code for c in CURRENCIES.values()} | {c.symbol.strip() for c in CURRENCIES.values()}
PREFIX = r"(?:rs\.?|" + "|".join(re.escape(w) for w in sorted(_WRITTEN, key=lambda w: (-len(w), w))) + ")"
_PREFIX_RE = re.compile(PREFIX + r"\s*", re.IGNORECASE)


def parse_amount(value: str) -> Optional[float]:
    """Strips a currency symbol or code and thousands commas. A cell of a Sheet
    often comes back the way Sheets shows it, e.g. "₹2,000.00". Stripping the
    prefix as a whole token first (rather than just filtering to digits/./-)
    avoids "Rs."'s own period being mistaken for the decimal point. Only a
    real number: Python reads "inf", "NaN" and "1e400" as numbers too, and
    one stored breaks every total."""
    cleaned = _PREFIX_RE.sub("", value, count=1).replace(",", "").strip()
    if not cleaned:
        return None
    try:
        number = float(cleaned)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def get(session: Session) -> Currency:
    return CURRENCIES.get(AppSettingRepository(session).get(CURRENCY_KEY) or DEFAULT, CURRENCIES[DEFAULT])


def set_in(session: Session, code: str) -> None:
    AppSettingRepository(session).set(CURRENCY_KEY, CURRENCIES[code].code)


def for_new_profile(account: str) -> Currency:
    """The one all of the account's profiles use, if they agree."""
    used = set()
    for user in registry.tenants_for_account(account):
        with session_for(user["db_file"]) as session:
            used.add(get(session))
    return used.pop() if len(used) == 1 else CURRENCIES[DEFAULT]
