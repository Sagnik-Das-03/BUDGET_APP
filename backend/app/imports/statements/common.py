"""What every statement reader shares: the rows it returns, its one error,
the first category guess, and turning a file's bytes into text."""

import io
import logging
import re
from dataclasses import dataclass
from datetime import date as date_type


class StatementError(Exception):
    """The file can't be read as a statement; the message is shown to the user."""


class FoundButWrong(StatementError):
    """The file is this reader's kind of statement, but something in it is
    wrong (rows that don't add up): its reason is shown as it is, not "not a
    statement this app can read"."""


@dataclass
class ParsedRow:
    row_key: str
    date: date_type
    description: str
    amount: float
    transaction_type: str  # "Income" | "Expense"
    category_guess: str
    leave_out: str = ""  # why this row shouldn't be added, though it can be


@dataclass
class ParseResult:
    rows: list[ParsedRow]
    skipped_rows: int
    detected_columns: dict[str, int]
    # Which kind of statement: a bank's layout, or a CSV's headings (imports/memory.py).
    kind: str = ""


# (pattern, category name) - matched against Expense-type descriptions only;
# Income-type rows get no guess here (see guess_category) - the import API
# puts them in whichever category is flagged as income. Category names
# match app.repositories.categories.DEFAULT_CATEGORIES; unmatched rows default
# to "Other" rather than inventing new category names the user didn't create.
CATEGORY_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"upi\s*lite", re.IGNORECASE), "Savings"),
    (re.compile(r"groww invest|\bsip\b|achdr", re.IGNORECASE), "SIP"),
    (re.compile(r"zomato", re.IGNORECASE), "Food-Order"),
    (re.compile(r"blinkit|swiggy instamart|zepto", re.IGNORECASE), "Quick-Commerce"),
    (re.compile(r"flipkart|amazon|myntra", re.IGNORECASE), "Shopping"),
    (re.compile(r"\brent\b", re.IGNORECASE), "RENT"),
    (re.compile(r"makemytrip|redbus|irctc|\buber\b|\bola\b", re.IGNORECASE), "Transport"),
    (re.compile(r"netflix|udemy|zee ente|openai|spotify|playstore|google.*mandat", re.IGNORECASE), "Subscriptions"),
    (re.compile(r"electricity|broadband|\bdth\b|gas bill|water bill", re.IGNORECASE), "Utilities"),
]


def clean_description(raw: str) -> str:
    return re.sub(r"\s+", " ", raw).strip()


def guess_category(description: str, transaction_type: str) -> str:
    """"" for an Income row: the reader can't know the profile's income
    category (it's a flag, renameable), so app/api/imports.py fills it in."""
    if transaction_type == "Income":
        return ""
    for pattern, label in CATEGORY_RULES:
        if pattern.search(description):
            return label
    return "Other"


def make_row(n: int, prefix: str, date: date_type, description: str, amount: float, txn_type: str) -> ParsedRow:
    return ParsedRow(
        row_key=f"{prefix}-{n}", date=date, description=description, amount=round(amount, 2),
        transaction_type=txn_type, category_guess=guess_category(description, txn_type),
    )


def decode_text(content: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return content.decode(enc)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


def pdf_text(content: bytes, layout: bool = False) -> str:
    """The PDF's text; with `layout`, laid out as on the page, columns lined up."""
    import pdfplumber  # heavy import (pulls in pypdfium2/Pillow) - deferred to actual use

    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            return "\n".join(page.extract_text(layout=layout) or "" for page in pdf.pages)
    except Exception as exc:
        if "PasswordIncorrect" in repr(exc):
            raise StatementError("This PDF has a password. Open it with the password, print it to a new PDF "
                                 "and import that one.") from exc
        # The library's own words stay in the log: they can carry internals.
        logging.getLogger("budget_tracker.imports").warning("Could not read a PDF: %r", exc)
        raise StatementError("Could not read this PDF. If it opens elsewhere, print it to a new PDF and import that one.") from exc
