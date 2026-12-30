"""Bank statements in, candidate transactions out.

One module per layout; each has a NAME and a read(text) that returns a
ParseResult or raises StatementError. READERS says which layouts a file
type can be: they are tried in turn, so adding a bank is one module and
one entry below, not a format detector.
"""

from types import SimpleNamespace

from app.imports.statements import excel, general_pdf, generic_csv, india_post, indian_bank, phonepe
from app.imports.statements.common import FoundButWrong, ParsedRow, ParseResult, StatementError, decode_text, pdf_text

__all__ = ["ParsedRow", "ParseResult", "StatementError", "read_statement"]

# PhonePe's CSV has its own reader in the same module as its PDF.
phonepe_csv = SimpleNamespace(NAME=phonepe.NAME, read=phonepe.read_csv)

# file extension -> (what the user calls it, how to get its text, readers in order)
READERS = {
    # The general reader last: a layout made for one bank is read by its own reader first.
    "pdf": ("PDF", pdf_text, [indian_bank, india_post, phonepe, general_pdf]),
    # Indian Bank's text download is the PDF's rows lined up with spaces.
    "txt": ("text file", decode_text, [indian_bank]),
    "csv": ("CSV", decode_text, [phonepe_csv, generic_csv]),
    # An Excel file's first sheet, as CSV: the same columns read the same way.
    "xlsx": ("Excel file", excel.to_csv, [generic_csv]),
}


def read_statement(filename: str, content: bytes) -> ParseResult:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    what, to_text, readers = READERS.get(ext, READERS["csv"])
    text = to_text(content)
    errors, empty = [], None
    for reader in readers:
        try:
            # general_pdf reads the text laid out as on the page, to see which column a number is in.
            result = reader.read(pdf_text(content, layout=True) if getattr(reader, "TEXT", "") == "layout" else text)
        except FoundButWrong:
            raise
        except StatementError as exc:
            errors.append(str(exc))
            continue
        if result.rows:
            return result
        empty = empty or result  # it knew the layout but found no rows: the next reader may do better
    if empty is not None:
        return empty
    if len(readers) == 1:
        raise StatementError(errors[0])
    names = " or ".join(r.NAME for r in readers)
    raise StatementError(f"This {what} isn't a statement this app can read ({names}).")
