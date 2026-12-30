"""Excel statements (.xlsx), which many banks offer next to the PDF: the first
sheet's rows, written out as CSV for generic_csv to read, so an Excel file and
a CSV with the same columns are read the same way.

Read with Python's own zipfile and XML parser: an .xlsx is a zip of XML files.
The older binary .xls isn't read: it needs a library of its own.
"""
import csv
import io
import re
import zipfile
from datetime import date, timedelta
from xml.etree import ElementTree

from app.imports.statements.common import StatementError
from app.imports.statements.generic_csv import _find_header

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
       "rel": "http://schemas.openxmlformats.org/package/2006/relationships"}
MAX_UNZIPPED = 50 * 1024 * 1024  # a statement is far smaller; a zip that unpacks bigger is refused
_EXCEL_DAY_ZERO = date(1899, 12, 30)


def _column(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for c in letters:
        n = n * 26 + ord(c) - 64
    return n - 1


def _text(node) -> str:
    return "".join(t.text or "" for t in node.iter(f"{{{_NS['m']}}}t"))


def rows(content: bytes) -> list[list[str]]:
    """The first sheet, row by row, every cell as text."""
    try:
        book = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise StatementError("This isn't an Excel (.xlsx) file. An older .xls can be saved as .xlsx or CSV from Excel.") from exc
    if sum(i.file_size for i in book.infolist()) > MAX_UNZIPPED:
        raise StatementError("This Excel file is too big to be a statement.")
    try:
        workbook = ElementTree.fromstring(book.read("xl/workbook.xml"))
        first = workbook.find("m:sheets/m:sheet", _NS).get(f"{{{_NS['r']}}}id")
        links = ElementTree.fromstring(book.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in links.findall("rel:Relationship", _NS) if r.get("Id") == first)
        sheet = ElementTree.fromstring(book.read("xl/" + target.lstrip("/").removeprefix("xl/")))
        shared = ([_text(si) for si in ElementTree.fromstring(book.read("xl/sharedStrings.xml")).findall("m:si", _NS)]
                  if "xl/sharedStrings.xml" in book.namelist() else [])
    except (KeyError, StopIteration, AttributeError, ElementTree.ParseError) as exc:
        raise StatementError("Couldn't read this Excel file's first sheet.") from exc
    out = []
    for row in sheet.iter(f"{{{_NS['m']}}}row"):
        cells: dict[int, str] = {}
        for c in row.findall("m:c", _NS):
            kind, value = c.get("t"), c.find("m:v", _NS)
            if kind == "s" and value is not None:
                text = shared[int(value.text)]
            elif kind == "inlineStr":
                text = _text(c)
            else:
                text = value.text if value is not None and value.text else ""
            cells[_column(c.get("r"))] = text
        out.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
    return out


def _as_date(cell: str) -> str:
    """Excel keeps a date as the number of days since 1899-12-30: 46357 is 1 December 2026."""
    try:
        days = float(cell)
    except ValueError:
        return cell
    return (_EXCEL_DAY_ZERO + timedelta(days=int(days))).strftime("%d/%m/%Y") if 20000 < days < 80000 else cell


def to_csv(content: bytes) -> str:
    """The first sheet as CSV text, its dates written out."""
    found = rows(content)
    try:
        top, columns = _find_header(found)
    except StatementError:
        top, columns = None, {}
    if top is not None:
        at = columns["date"]
        for row in found[top + 1:]:
            if at < len(row):
                row[at] = _as_date(row[at])
    out = io.StringIO()
    csv.writer(out).writerows(found)
    return out.getvalue()
