"""The statement readers from real PDF files: the text tests' statements laid
out on pages (columns, page breaks), read the way an import reads them."""
import re
import subprocess
import sys

import pytest

from app.imports.statements import read_statement
from tests import test_india_post_import, test_indian_bank_import, test_phonepe_import
from tests.pdf_maker import lines, make_pdf

ROW = re.compile(r"^(\d\d \w{3} \d{4}) (.*?) (INR [\d,.]+|-) (INR [\d,.]+|-) (INR [\d,.]+)$")


def _rows(result):
    return [(r.date, r.description, r.amount, r.transaction_type, r.leave_out) for r in result.rows]


def _pages(text: str, break_after: str = "") -> list:
    """In columns where a row has them, and a new page after `break_after`."""
    laid_out = ["  ".join(m.groups()) if (m := ROW.match(line)) else line for line in text.split("\n")]
    if break_after and break_after in laid_out:
        cut = laid_out.index(break_after) + 1
        return [lines(laid_out[:cut]), lines(laid_out[cut:])]
    return [lines(laid_out)]


@pytest.mark.parametrize("module, reader, text, break_after", [
    ("Indian Bank", test_indian_bank_import.indian_bank, test_indian_bank_import.STATEMENT_TEXT, "Indian Bank | | 1/2"),
    ("India Post", test_india_post_import.india_post, test_india_post_import.STATEMENT_TEXT, ""),
    # Helvetica has no rupee sign; the reader takes "Rs." as well.
    ("PhonePe", test_phonepe_import.phonepe, test_phonepe_import.STATEMENT_TEXT.replace("₹", "Rs."), "Page 1 of 2"),
])
def test_a_statement_pdf_reads_like_its_text(module, reader, text, break_after):
    from_pdf = read_statement("statement.pdf", make_pdf(_pages(text, break_after)))
    assert _rows(from_pdf) == _rows(reader.read(text)) and from_pdf.rows, module


def test_pdf_reading_needs_neither_pillow_nor_pypdfium2():
    """They are left out on purpose (backend/requirements-nodeps.txt): reading
    must work with both missing."""
    code = ("import sys; sys.modules['PIL'] = sys.modules['pypdfium2'] = None\n"
            "from tests.pdf_maker import lines, make_pdf\n"
            "from app.imports.statements.common import pdf_text\n"
            "print(pdf_text(make_pdf([lines(['Hello  there'])])))")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                          cwd=__import__("pathlib").Path(__file__).parents[1])
    assert done.returncode == 0 and done.stdout.strip() == "Hello there", done.stderr
