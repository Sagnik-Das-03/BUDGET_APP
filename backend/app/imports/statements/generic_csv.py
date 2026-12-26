"""Parses bank-statement CSVs into candidate transactions.

Built against a real SBI email-statement export (18-row account/branch preamble,
a real header row buried inside it, multi-line quoted "Details" cells, separate
Debit/Credit columns, and a "Statement Summary" + disclaimer footer) - so this
doesn't assume a clean file. The header is located by scanning every row for
recognizable column names rather than assuming a fixed row number, and parsing
stops the moment a row's date cell fails to parse (i.e. the footer), rather than
assuming the transaction table's length. Other Indian bank exports commonly use
the same Date/Narration/Withdrawal/Deposit shape, which the header-matching
regexes also cover.
"""

import csv
import io
import re
from datetime import date as date_type, datetime
from typing import Optional

from app.imports.statements.common import ParseResult, ParsedRow, StatementError, clean_description, make_row

NAME = "a CSV with Date, Description and Debit/Credit (or Amount) columns"

DATE_FORMATS = ["%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%y", "%d-%m-%y", "%d.%m.%Y",
                "%d %b %Y", "%d-%b-%Y", "%d %b %y", "%d-%b-%y", "%d %B %Y", "%b %d, %Y"]

DATE_HEADER_RE = re.compile(r"date", re.IGNORECASE)
DESC_HEADER_RE = re.compile(r"descri|detail|narration|particular", re.IGNORECASE)
DEBIT_HEADER_RE = re.compile(r"debit|withdrawal|wdl", re.IGNORECASE)
CREDIT_HEADER_RE = re.compile(r"credit|deposit", re.IGNORECASE)
AMOUNT_HEADER_RE = re.compile(r"^(?:txn\s+|transaction\s+)?amount\b|^amt\b", re.IGNORECASE)
# The column that says which way an Amount went: "Dr/Cr", "Cr / Dr", "Type".
DRCR_HEADER_RE = re.compile(r"^(?:dr\.?\s*/\s*cr\.?|cr\.?\s*/\s*dr\.?|type|txn\s+type|transaction\s+type)$", re.IGNORECASE)
_SIDE_RE = re.compile(r"\b(dr|cr|debit|credit)\.?\s*$", re.IGNORECASE)

def _try_parse_date(value: str, formats: list[str] = DATE_FORMATS) -> Optional[date_type]:
    value = value.strip()
    value = re.sub(r"[ T]\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AP]M)?$", "", value, flags=re.IGNORECASE)  # a time after the date
    for fmt in formats:
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _placeholder(cell: str) -> bool:
    """"--", "-", "N/A": a row whose date is missing, not the footer, which
    starts with words ("Statement Summary") or a date of its own."""
    cell = cell.strip()
    return bool(cell) and len(cell) <= 4 and not any(c.isdigit() for c in cell)


def _date_format(cells: list[str]) -> list[str]:
    """One date order for the whole file. Tried row by row, a US file mixes
    them: 12/05 would be read as 12 May but 12/25 as 25 December. The first
    format that reads every date in the table wins; day/month first."""
    dates = []
    for cell in cells:
        if not cell.strip() or _placeholder(cell):
            continue
        if _try_parse_date(cell) is None:
            break  # the footer, as in parse_csv
        dates.append(cell.strip())
    for fmt in DATE_FORMATS:
        if all(_try_parse_date(d, [fmt]) for d in dates):
            return [fmt]
    return DATE_FORMATS


def _signed(cell: str) -> tuple[Optional[float], Optional[str]]:
    """The number in "1,200.50", "₹ 1,200.50 Dr", "(500.00)" or "-500", and
    the side written after it (dr/cr), if any."""
    text = cell.strip()
    side = None
    found = _SIDE_RE.search(text)
    if found:
        side, text = found.group(1).lower()[:2], text[:found.start()]
    text = re.sub(r"[₹$€£,\s]|rs\.?|inr", "", text, flags=re.IGNORECASE)
    negative = text.startswith("(") and text.endswith(")")
    try:
        value = float(text.strip("()"))
    except ValueError:
        return None, side
    return (-value if negative else value), side


def _money(cell: str) -> Optional[float]:
    """A positive amount, or None for blank, "-", "0.00" or not a number:
    many banks fill the unused Debit/Credit cell with 0.00 or a dash."""
    value = _signed(cell)[0]
    return abs(value) if value else None


def _find_header(rows: list[list[str]]) -> tuple[int, dict[str, int]]:
    for i, row in enumerate(rows):
        cols: dict[str, int] = {}
        for j, cell in enumerate(row):
            cell = cell.strip()
            if not cell:
                continue
            if "date" not in cols and DATE_HEADER_RE.search(cell):
                cols["date"] = j
            elif "description" not in cols and DESC_HEADER_RE.search(cell):
                cols["description"] = j
            elif "debit" not in cols and DEBIT_HEADER_RE.search(cell):
                cols["debit"] = j
            elif "credit" not in cols and CREDIT_HEADER_RE.search(cell):
                cols["credit"] = j
            elif "amount" not in cols and AMOUNT_HEADER_RE.search(cell):
                cols["amount"] = j
            elif "side" not in cols and DRCR_HEADER_RE.search(cell):
                cols["side"] = j
        has_amount_cols = ("debit" in cols and "credit" in cols) or "amount" in cols
        if "date" in cols and "description" in cols and has_amount_cols:
            return i, cols
    raise StatementError(
        "Could not find a header row with Date/Description and Debit+Credit (or Amount) "
        "columns. This CSV format isn't recognized yet."
    )


def read(text: str) -> ParseResult:
    all_rows = list(csv.reader(io.StringIO(text)))
    if not all_rows:
        raise StatementError("The file is empty.")

    header_idx, cols = _find_header(all_rows)
    formats = _date_format([
        r[cols["date"]] if cols["date"] < len(r) else "" for r in all_rows[header_idx + 1:]
        if r and any(c.strip() for c in r)])

    rows: list[ParsedRow] = []
    skipped = 0
    for n, row in enumerate(all_rows[header_idx + 1:]):
        if not row or all(not c.strip() for c in row):
            continue

        date_idx = cols["date"]
        date_cell = row[date_idx] if date_idx < len(row) else ""
        parsed_date = _try_parse_date(date_cell, formats)
        if parsed_date is None and not date_cell.strip():
            # No date at all: the rest of a wrapped description, or a page
            # break's blank line. Not the end of the table.
            continue
        if parsed_date is None and _placeholder(date_cell):
            skipped += 1  # shown as left out, so the total can be checked
            continue
        if parsed_date is None:
            # First row whose date cell holds something else - the footer/disclaimer
            # block has begun. Stop rather than treating trailing noise as data.
            break

        desc_idx = cols["description"]
        description = clean_description(row[desc_idx]) if desc_idx < len(row) else ""

        amount: Optional[float] = None
        txn_type: Optional[str] = None

        if "debit" in cols and "credit" in cols:
            debit_idx, credit_idx = cols["debit"], cols["credit"]
            debit = _money(row[debit_idx]) if debit_idx < len(row) else None
            credit = _money(row[credit_idx]) if credit_idx < len(row) else None
            if debit:
                amount, txn_type = debit, "Expense"
            elif credit:
                amount, txn_type = credit, "Income"
        elif "amount" in cols:
            amount_idx = cols["amount"]
            value, side = _signed(row[amount_idx]) if amount_idx < len(row) else (None, None)
            if "side" in cols and cols["side"] < len(row):
                written = row[cols["side"]].strip().lower()
                side = "dr" if written.startswith(("dr", "debit", "withdraw")) else "cr" if written.startswith(("cr", "credit", "deposit")) else side
            if value:
                amount = abs(value)
                txn_type = "Expense" if (side == "dr" or (side is None and value < 0)) else "Income"

        if amount is None or amount <= 0 or not description:
            skipped += 1
            continue

        rows.append(make_row(n, "row", parsed_date, description, amount, txn_type))

    kind = "csv:" + "|".join(c.strip().lower() for c in all_rows[header_idx] if c.strip())
    return ParseResult(rows=rows, skipped_rows=skipped, detected_columns=cols, kind=kind)
