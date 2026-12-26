"""Bank statements in, candidate transactions out.

One module per layout; each has a NAME and a read(text) that returns a
ParseResult or raises StatementError. READERS says which layouts a file
type can be: they are tried in turn, so adding a bank is one module and
one entry below, not a format detector.
"""

from types import SimpleNamespace

from app.imports.statements import generic_csv, india_post, indian_bank, phonepe
from app.imports.statements.common import ParsedRow, ParseResult, StatementError, decode_text, pdf_text

__all__ = ["ParsedRow", "ParseResult", "StatementError", "read_statement"]

# PhonePe's CSV has its own reader in the same module as its PDF.
phonepe_csv = SimpleNamespace(NAME=phonepe.NAME, read=phonepe.read_csv)

# file extension -> (what the user calls it, how to get its text, readers in order)
READERS = {
    "pdf": ("PDF", pdf_text, [indian_bank, india_post, phonepe]),
    # Indian Bank's text download is the PDF's rows lined up with spaces.
    "txt": ("text file", decode_text, [indian_bank]),
    "csv": ("CSV", decode_text, [phonepe_csv, generic_csv]),
}


def read_statement(filename: str, content: bytes) -> ParseResult:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    what, to_text, readers = READERS.get(ext, READERS["csv"])
    text = to_text(content)
    errors = []
    for reader in readers:
        try:
            return reader.read(text)
        except StatementError as exc:
            errors.append(str(exc))
    if len(readers) == 1:
        raise StatementError(errors[0])
    names = " or ".join(r.NAME for r in readers)
    raise StatementError(f"This {what} isn't a statement this app can read ({names}).")
