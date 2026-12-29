"""Reads most bank statement PDFs: one table of Date, a description, Debit and
Credit (or one Amount column) and usually a Balance, whatever the bank.

It reads the PDF's text laid out as on the page (pdf_text(layout=True)), so
each amount is placed in the column it sits under. Then it checks itself:
each row's balance must be the one before it, less what went out or plus
what came in. A table that doesn't add up is refused, with the reason, rather
than read wrong. Tried after the readers made for one bank's layout.

What it can't do: a layout with no column headings, or a scanned statement
(a picture of text has no text to read).
"""
import re
from dataclasses import dataclass
from datetime import date as date_type
from typing import Optional

from app.imports.statements.common import FoundButWrong, ParseResult, ParsedRow, StatementError, clean_description, make_row
from app.imports.statements.generic_csv import DATE_FORMATS, _try_parse_date

NAME = "a PDF statement with Date, Description, Debit/Credit (or Amount) and Balance columns"
TEXT = "layout"  # read_statement gives this reader the text laid out as on the page

# A heading's words, matched on its own (\b) so "Credit Card" in a title isn't one.
_HEADINGS = {
    "date": r"(?:txn\.?\s+|tran\.?\s+|transaction\s+|posting\s+|value\s+)?date",
    "description": r"descriptions?|details|narration|particulars|remarks|transaction\s+details",
    "debit": r"debits?|withdrawals?(?:\s+amt\.?)?|withdrawal\s+amount|wdl|dr\.?(?:\s+amount)?",
    "credit": r"credits?|deposits?(?:\s+amt\.?)?|deposit\s+amount|cr\.?(?:\s+amount)?",
    "amount": r"(?:txn\.?\s+|transaction\s+)?amount|amt\.?",
    "balance": r"(?:closing\s+|running\s+|available\s+)?balance|bal\.?",
}
_HEADING_RE = {k: re.compile(rf"(?<![\w/]){v}(?![\w/])", re.IGNORECASE) for k, v in _HEADINGS.items()}
# A date at the start of a row: 01/12/2026, 1-12-26, 01.12.2026, 2026-12-01, 1 Dec 2026, 01-Dec-26, Dec 1, 2026.
_DATE = r"(?:\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{2,4}|[A-Za-z]{3} \d{1,2}, \d{4})"
_ROW_RE = re.compile(rf"^\s*({_DATE})(?:\s+({_DATE}))?\s+(.*)$")
# Money always has paise or cents: 1,234.56, 1,23,456.00, (500.00), -500.00, 450.00 Dr. Reference numbers don't.
_MONEY_RE = re.compile(r"(?<![\w.,/-])(?:₹|Rs\.?|INR)?\s?(\(?-?\d{1,3}(?:,\d{2,3})*\.\d{2}\)?|\(?-?\d+\.\d{2}\)?)(?:\s?(Dr|Cr)\.?)?(?![\w,.])",
                       re.IGNORECASE)
_OPENING_RE = re.compile(r"opening\s+balance|balance\s+(?:brought\s+)?(?:b/f|forward|b\.f\.)|brought\s+forward", re.IGNORECASE)
_PAGE_RE = re.compile(r"\bpage\s+\d+(\s+of\s+\d+)?\b|^\s*\d+\s*/\s*\d+\s*$", re.IGNORECASE)
_END_RE = re.compile(r"closing\s+balance|statement\s+summary|^\s*total\b|grand\s+total|end\s+of\s+statement", re.IGNORECASE)


@dataclass
class _Row:
    date: date_type
    parts: list
    money: list  # (value, side or None, column)
    line: int


def _number(text: str) -> float:
    negative = text.startswith("(") or text.startswith("-")
    value = float(text.strip("()-").replace(",", ""))
    return -value if negative else value


def _headings(line: str) -> dict[str, tuple[int, int]]:
    """Each heading on the line and its place (start, end). Debit and Credit
    are looked for before Amount, so "Withdrawal Amount" is one heading."""
    found: dict[str, tuple[int, int]] = {}
    for key, pattern in _HEADING_RE.items():
        for m in pattern.finditer(line):
            if not any(m.start() < end and start < m.end() for start, end in found.values()):
                found[key] = (m.start(), m.end())
                break
    return found


def _is_header(found: dict) -> bool:
    return "date" in found and (("debit" in found and "credit" in found) or "amount" in found) and len(found) >= 3


def _header(lines: list[str]) -> tuple[int, dict[str, tuple[int, int]]]:
    """The first line with Date, and Debit + Credit or Amount headings."""
    for i, line in enumerate(lines):
        found = _headings(line)
        if _is_header(found):
            return i, found
    raise StatementError("Couldn't find the table's headings (Date, Debit and Credit, or Amount, and Balance).")


def _opening(lines: list[str]) -> Optional[float]:
    """The balance before the first row: "Opening Balance 10,000.00", "Balance brought forward ...". """
    for line in lines:
        money = list(_MONEY_RE.finditer(line))
        if _OPENING_RE.search(line) and money:
            return _number(money[-1].group(1)) * (-1 if (money[-1].group(2) or "").lower() == "dr" else 1)
    return None


def _column(start: int, end: int, columns: dict[str, tuple[int, int]]) -> str:
    """The money column a number sits under: the heading nearest its middle."""
    middle = (start + end) / 2
    money = {k: v for k, v in columns.items() if k in ("debit", "credit", "amount", "balance")}
    return min(money, key=lambda k: abs((money[k][0] + money[k][1]) / 2 - middle))


def _rows(lines: list[str], top: int, columns: dict[str, tuple[int, int]], formats: list[str]) -> tuple[list[_Row], Optional[float], int]:
    """The dated rows, the opening balance, and how many dated lines had no
    amount it could read (shown as skipped, never dropped without a word)."""
    rows: list[_Row] = []
    unread = 0
    opening = _opening(lines[:top])  # often above the table; or as its first line, below
    first_money = min(v[0] for k, v in columns.items() if k in ("debit", "credit", "amount", "balance"))
    for n, line in enumerate(lines[top + 1:], top + 1):
        if not line.strip() or _PAGE_RE.search(line) or _is_header(_headings(line)):
            continue  # blank, a page's number, or the headings again on the next page
        # Only numbers under the money columns: one in a description ("REFUND 450.00") is text.
        money = [(m.start(1), m.end(), m.group(1), m.group(2)) for m in _MONEY_RE.finditer(line) if m.end() > first_money - 2]
        if _OPENING_RE.search(line) and money:
            opening = _number(money[-1][2]) * (-1 if (money[-1][3] or "").lower() == "dr" else 1)
            continue
        if _END_RE.search(line):
            if rows:
                break
            continue
        row = _ROW_RE.match(line)
        day = _try_parse_date(row.group(1), formats) if row else None
        if day and money:
            text = line[row.start(3):money[0][0]]
            rows.append(_Row(day, [text], [(_number(v), (s or "").lower() or None, _column(a, b, columns)) for a, b, v, s in money], n))
        elif day:
            unread += 1  # a date but no amount like 1,234.00 under the money columns
        elif rows and not money and not row and n - rows[-1].line <= 3:
            rows[-1].parts.append(line.strip())  # the rest of a wrapped description
            rows[-1].line = n
    return rows, opening, unread


def _date_formats(lines: list[str]) -> list[str]:
    """One date order for the whole statement, as generic_csv does: 05/12 is
    the 5th of December in every row, or the 12th of May in every row."""
    found = [m.group(1) for m in (_ROW_RE.match(line) for line in lines) if m]
    for fmt in DATE_FORMATS:
        if found and all(_try_parse_date(d, [fmt]) for d in found):
            return [fmt]
    return DATE_FORMATS


def _sides(rows: list[_Row], has_balance: bool, opening: Optional[float]) -> list[tuple[float, str, Optional[float]]]:
    """(amount, "Expense" | "Income", balance after) for each row, in the
    statement's order; checked against the balance column when there is one."""
    out = []
    for r in rows:
        balance = None
        if has_balance:
            on = [m for m in r.money if m[2] == "balance"] or r.money[-1:]
            value, side, _ = on[-1]
            balance = -abs(value) if side == "dr" else value
        moves = [m for m in r.money if m[2] != "balance"] if has_balance else r.money
        if len(moves) != 1:
            raise FoundButWrong(f"A row on {r.date:%d %b %Y} has {len(moves)} amounts where one was expected.")
        value, side, column = moves[0]
        kind = ("Expense" if column == "debit" or side == "dr" or (column == "amount" and side is None and value < 0) else
                "Income" if column == "credit" or side == "cr" else None)
        out.append([abs(value), kind, balance])
    if not has_balance:
        if any(k is None for _, k, _ in out):
            raise FoundButWrong("Some amounts don't say whether money went out or came in, and there is no balance to tell.")
        return [tuple(o) for o in out]

    def checked(order: list, start: Optional[float]) -> Optional[list]:
        before, done = start, []
        for amount, kind, balance in order:
            fits = [k for k in ("Expense", "Income") if before is not None
                    and abs(before + (amount if k == "Income" else -amount) - balance) < 0.011]
            if kind is None:
                if before is None or not fits:
                    return None
                kind = fits[0]
            elif before is not None and kind not in fits:
                return None
            done.append((amount, kind, balance))
            before = balance
        return done

    found = checked(out, opening)
    if found is None:  # newest first: the balance runs the other way
        backwards = checked(out[::-1], None)
        if backwards is not None and opening is None:
            return backwards[::-1]
        raise FoundButWrong("The rows don't add up to the balance column, so nothing was read: "
                             "this layout isn't one the app can read yet.")
    return found


def read(text: str) -> ParseResult:
    lines = text.split("\n")
    top, columns = _header(lines)
    has_balance = "balance" in columns
    rows, opening, unread = _rows(lines, top, columns, _date_formats(lines[top + 1:]))
    if not rows:
        raise FoundButWrong("Found the table's headings but no dated rows under them.")
    sides = _sides(rows, has_balance, opening)
    parsed: list[ParsedRow] = []
    skipped = unread
    for n, (r, (amount, kind, _)) in enumerate(zip(rows, sides)):
        description = clean_description(" ".join(p.strip() for p in r.parts))
        if not description or amount <= 0:
            skipped += 1
            continue
        parsed.append(make_row(n, "pdf-row", r.date, description, amount, kind))
    # The headings as written: the same bank's next statement is known again
    # (its account, the categories picked: imports/memory.py), another bank's isn't.
    heads = " ".join(lines[top].lower().split())
    return ParseResult(rows=parsed, skipped_rows=skipped, detected_columns={k: v[0] for k, v in columns.items()},
                       kind=f"pdf:{heads}")
