"""Parses a PhonePe transaction statement (History > Download Statement), as a
PDF or a CSV, into candidate transactions.

In the PDF, every payment is a few lines of text, with everything needed on the first:

    Nov 30, 2025 Paid to SAMPLE TEA STALL DEBIT ₹20
    08:07 am Transaction ID T2511300807300000000001
    UTR No. 100000000001
    Paid by XXXXXX1234

A row starts at a line with a month-first date. A long name can wrap onto the
lines after it, so what comes before the Transaction ID still belongs to the
name; from there on it is only references and the account paid from.

Loading UPI Lite, or closing it, moves your own money and isn't spending: the
payments made from it are. Those rows are kept but marked to be left out. A
payment made FROM UPI Lite says so on its "Paid by" line, not in its name, so
it is an ordinary row.

The CSV is read by its column names (read_csv). It has its own reader because
whether money went out is only in the Type column: the generic one would take
every payment as income.

Written from the layout of published statements, not yet from an own export.
"""

import csv
import io
import re
from datetime import date as date_type, datetime
from typing import Optional

from app.imports.statements.common import ParseResult, ParsedRow, StatementError, clean_description, make_row

NAME = "PhonePe"
KIND = "pdf:phonepe"

_DATE = r"([A-Za-z]{3,9})\.?\s+(\d{1,2}),?\s+(\d{4})"
_DATE_LINE_RE = re.compile(rf"^{_DATE}\b")
# The rupee sign is optional: some PDF fonts lose it, or turn it into another character.
_ROW_RE = re.compile(
    rf"^{_DATE}\s*(.*?)\s*\b(DEBIT|CREDIT)\s+(?:[^\d\s]{{1,4}}\s*)?([\d,]+(?:\.\d{{1,2}})?)$", re.IGNORECASE)
_TIME_RE = re.compile(r"^\d{1,2}:\d{2}\s*(?:am|pm)\b\s*", re.IGNORECASE)
_DETAILS_RE = re.compile(r"^(Transaction ID|UTR No|Paid by|Credited to|Debited from)\b", re.IGNORECASE)
_PAGE_RE = re.compile(
    r"^(Page \d+ of \d+|Date\s+Transaction Details|Transaction Statement for|This is an? \w+ generated)", re.IGNORECASE)
_PAID_TO_RE = re.compile(r"^(?:Paid|Payment|Transfer(?:red)?|Sent) to\s+", re.IGNORECASE)
_FROM_RE = re.compile(r"^(?:Received|Money received|Payment received) from\s+", re.IGNORECASE)
_RECHARGE_RE = re.compile(r"^(mobile|dth|fastag|data)\s+recharged?\b", re.IGNORECASE)
_BILL_RE = re.compile(r"^bill paid\s*[-:]?\s*", re.IGNORECASE)
_COMPANY_RE = re.compile(r"[\s,.-]+(private limited|pvt\.?\s*ltd\.?|limited|ltd\.?|llp|inc\.?)$", re.IGNORECASE)
_LITE_RE = re.compile(r"\bupi\s*[-/]?\s*lite\b", re.IGNORECASE)

LITE_REASON = "UPI Lite top-up"


def simple(said: str) -> str:
    """What the payment was, as you'd type it in Quick add: "Paid to SAMPLE TEA
    STALL" -> "Sample Tea Stall", "Received from TEST FRIEND" -> "From Test
    Friend", "Mobile recharged 9000000000" -> "Mobile recharge" (no number)."""
    said = clean_description(said)
    if _LITE_RE.search(said):
        return "UPI Lite"
    recharge = _RECHARGE_RE.match(said)
    if recharge:
        return f"{recharge.group(1).capitalize() if recharge.group(1).lower() != 'dth' else 'DTH'} recharge"
    prefix, name = "", said
    if _PAID_TO_RE.match(said):
        name = _PAID_TO_RE.sub("", said)
    elif _FROM_RE.match(said):
        prefix, name = "From ", _FROM_RE.sub("", said)
    elif _BILL_RE.match(said):
        name = f"{_BILL_RE.sub('', said)} bill"
    name = _COMPANY_RE.sub("", name).strip(" .,-")
    if name.isupper() or name.islower():
        name = name.title()
    return (prefix + name).strip() or "PhonePe payment"


def _date(month: str, day: str, year: str) -> Optional[date_type]:
    try:
        # "Sept" as well as "Sep" and "September".
        return datetime.strptime(f"{month[:3]} {day} {year}", "%b %d %Y").date()
    except ValueError:
        return None


def _row(n: int, day: date_type, said: str, debit: bool, amount: float) -> ParsedRow:
    # Only the name, so a merchant reads the same as when typed in Quick add.
    row = make_row(n, "phonepe-row", day, simple(said)[:255], amount, "Expense" if debit else "Income")
    if _LITE_RE.search(said):
        row.leave_out = LITE_REASON
    return row


def read(text: str) -> ParseResult:
    rows: list[ParsedRow] = []
    skipped = 0
    pending: Optional[tuple[date_type, str, float]] = None
    name: list[str] = []
    in_name = False

    def flush() -> None:
        nonlocal pending
        if pending is None:
            return
        day, kind, amount = pending
        pending = None
        rows.append(_row(len(rows), day, " ".join(name), kind == "DEBIT", amount))

    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line or _PAGE_RE.match(line):
            continue
        dated = _DATE_LINE_RE.match(line)
        if dated and _date(*dated.groups()):
            flush()
            in_name = False
            m = _ROW_RE.match(line)
            amount = float(m.group(6).replace(",", "") or 0) if m else 0.0
            if not m or amount <= 0:
                skipped += 1  # said on the page, never dropped silently
                continue
            pending = (_date(*m.group(1, 2, 3)), m.group(5).upper(), amount)
            name, in_name = [m.group(4)], True
            continue
        line = _TIME_RE.sub("", line)
        if _DETAILS_RE.match(line):
            in_name = False
        elif in_name and line:
            name.append(line)
    flush()

    if not rows and not skipped:
        raise StatementError(
            "Could not find any dated transaction rows in this file. "
            "This statement format isn't recognized yet."
        )
    return ParseResult(rows=rows, skipped_rows=skipped,
                       detected_columns={"date": 0, "description": 1, "type": 2, "amount": 3}, kind=KIND)


# ---------- the CSV ----------

_COLUMNS = {
    "date": re.compile(r"\bdate\b", re.IGNORECASE),
    "description": re.compile(r"detail|description|particular|paid to|merchant", re.IGNORECASE),
    "type": re.compile(r"^(transaction\s*)?type$|debit\s*/\s*credit|dr\s*/\s*cr", re.IGNORECASE),
    "amount": re.compile(r"^(transaction\s*)?amount\b", re.IGNORECASE),
    "status": re.compile(r"\bstatus\b", re.IGNORECASE),
}
# What only PhonePe's file has: a bank's CSV with a Type column isn't this one.
_ITS_OWN_RE = re.compile(r"\butr\b|transaction\s*id", re.IGNORECASE)
_NOT_DONE_RE = re.compile(r"fail|pending|declin|cancel", re.IGNORECASE)
_CSV_DATES = (
    (re.compile(r"\d{4}-\d{1,2}-\d{1,2}"), ("%Y-%m-%d",)),
    (re.compile(r"\d{1,2}[-/ ][A-Za-z]{3}[A-Za-z]*,?[-/ ]\d{4}"), ("%d %b %Y",)),
    (re.compile(r"\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"), ("%d/%m/%Y", "%d/%m/%y")),  # day first, as in India
)


def _csv_date(cell: str) -> Optional[date_type]:
    """The day of a cell that may hold the time as well."""
    cell = cell.strip()
    named = _DATE_LINE_RE.match(cell)
    if named:
        return _date(*named.groups())
    for shape, formats in _CSV_DATES:
        m = shape.match(cell)
        if not m:
            continue
        found = m.group(0)
        if formats[0] == "%d %b %Y":
            day, month, year = re.split(r"[-/ ,]+", found)
            return _date(month, day, year)
        for fmt in formats:
            try:
                return datetime.strptime(found if fmt == "%Y-%m-%d" else found.replace("-", "/"), fmt).date()
            except ValueError:
                continue
    return None


def _csv_amount(cell: str) -> Optional[float]:
    m = re.fullmatch(r"[-+]?\s*(?:[^\d\s+-]{1,4}\s*)?[-+]?([\d,]+(?:\.\d+)?)", cell.strip())
    value = float(m.group(1).replace(",", "") or 0) if m else 0.0
    return value or None


def read_csv(text: str) -> ParseResult:
    table = list(csv.reader(io.StringIO(text)))
    for start, header in enumerate(table):
        cols: dict[str, int] = {}
        for i, cell in enumerate(header):
            name = next((n for n, shape in _COLUMNS.items() if n not in cols and shape.search(cell.strip())), None)
            if name:
                cols[name] = i
        if {"date", "description", "type", "amount"} <= set(cols) and any(_ITS_OWN_RE.search(c) for c in header):
            break
    else:
        raise StatementError("This isn't a PhonePe statement.")

    rows: list[ParsedRow] = []
    skipped = 0
    for line in table[start + 1:]:
        cell = {n: line[i].strip() if i < len(line) else "" for n, i in cols.items()}
        if not cell["date"] and not cell["amount"] or not cell["type"] and not cell["amount"]:
            continue  # an empty line or a note at the end
        day, amount = _csv_date(cell["date"]), _csv_amount(cell["amount"])
        kind = re.match(r"(debit|dr)\b|(credit|cr)\b", cell["type"], re.IGNORECASE)
        if day is None or amount is None or kind is None or _NOT_DONE_RE.search(cell.get("status", "")):
            skipped += 1  # said on the page; the rows after it are still read
            continue
        rows.append(_row(len(rows), day, cell["description"], bool(kind.group(1)), amount))
    if not rows and not skipped:
        raise StatementError("This PhonePe statement has no payments in it.")
    # The PDF's kind too: the same payments, so what one taught the import counts for the other.
    return ParseResult(rows=rows, skipped_rows=skipped, detected_columns=cols, kind=KIND)
