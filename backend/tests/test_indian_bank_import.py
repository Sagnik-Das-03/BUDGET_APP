import pytest

from app.imports.statements import StatementError, indian_bank, read_statement

# Mirrors the real-world shape this parser was built against: an Indian Bank
# statement with no drawn table gridlines, a narration that wraps across
# several lines and sometimes across a page break before the next dated row
# begins, a table header repeated on every page, and an embedded hyphen in a
# narration (ATM "TRAN DATE -(MMDD)...") that must not be mistaken for an
# empty Debits/Credits cell. All names/accounts/refs below are placeholders.
STATEMENT_TEXT = "\n".join([
    "ACCOUNT STATEMENT",
    "Account Holder Name TEST USER",
    "Account Number 1234567890",
    "Date Transaction Details Debits Credits Balance",
    "01 Jun 2026 TESTBANK/TESTUSER/UPI/111111111111/Pay - INR 1,000.00 INR 1,000.00",
    "02 Jun 2026 Card Issuance Fee INR 177.00 - INR 823.00",
    "03 Jun 2026 WDL TFR UPI/DR/22222/MERCHANT NAME INR 164.45 - INR 658.55",
    "CONTINUED ON NEXT LINE",
    "Indian Bank | | 1/2",
    "Date Transaction Details Debits Credits Balance",
    "CONTINUED AFTER PAGE BREAK",
    "04 Jun 2026 TRAN DATE -(MMDD)0604TRAN TIME - INR 5,000.00 - INR 341.45",
    "Ending Balance INR 341.45",
    "Total INR 5,341.00 INR 1,000.00",
    "Indian Bank | | 2/2",
])


def _parse():
    return indian_bank.read(STATEMENT_TEXT)


def test_parses_all_four_transactions():
    result = _parse()
    assert len(result.rows) == 4
    assert result.skipped_rows == 0


def test_debit_credit_cells_map_to_expense_income():
    result = _parse()
    income = [r for r in result.rows if r.transaction_type == "Income"]
    expense = [r for r in result.rows if r.transaction_type == "Expense"]
    assert len(income) == 1 and income[0].amount == 1000.00
    assert len(expense) == 3


def test_description_wraps_across_lines_without_date():
    result = _parse()
    merchant = next(r for r in result.rows if "MERCHANT NAME" in r.description.upper())
    assert "CONTINUED ON NEXT LINE" in merchant.description.upper()
    assert "\n" not in merchant.description


def test_description_continues_across_page_break():
    result = _parse()
    # "CONTINUED AFTER PAGE BREAK" sits between the page footer and the next
    # dated line, so it's still part of the PREVIOUS (merchant) transaction's
    # narration, not dropped and not attached to the ATM transaction that
    # follows it.
    merchant = next(r for r in result.rows if "MERCHANT NAME" in r.description.upper())
    assert "CONTINUED AFTER PAGE BREAK" in merchant.description.upper()


def test_embedded_hyphen_in_narration_not_mistaken_for_empty_cell():
    result = _parse()
    atm = next(r for r in result.rows if "TRAN DATE" in r.description.upper())
    assert "-(MMDD)0604TRAN TIME" in atm.description
    assert atm.amount == 5000.00


def test_dates_parsed_as_dd_mon_yyyy():
    result = _parse()
    assert result.rows[0].date.isoformat() == "2026-06-01"


def test_header_and_footer_lines_are_not_transactions():
    result = _parse()
    joined = " ".join(r.description for r in result.rows).upper()
    assert "ENDING BALANCE" not in joined
    assert "TOTAL INR" not in joined
    assert "INDIAN BANK" not in joined


# Indian Bank's .txt download: the same rows, columns lined up with spaces, a
# wide preamble, wrapped details indented under the Details column. All names,
# ids and amounts are made up.
TXT_STATEMENT = "\n".join([
    " " * 68 + "Account Statement",
    "",
    "             Account Holder Name                    TEST USER                         Account Type          Savings",
    "",
    "                       Date              Transaction Details              Debits                 Credits                Balance",
    "",
    "                    01 Jun 2026      UPI/CR/111111/TESTUSER /SBIN0          -                 INR 2,500.00           INR 2,500.00",
    "                                     0000/testuser00@upi/UPI/0000",
    "                                     XXXXXXXX/Payment from friend",
    "",
    "                    03 Jun 2026      Cash Deposit Self                  INR 400.00                   -                 INR 2,100.00",
    "",
    "                    12 Jun 2026      CREDIT INTEREST                          -                   INR 7.50              INR 2,107.50",
    "",
    "             Ending Balance" + " " * 90 + "INR 2,107.50",
    "             Total" + " " * 55 + "INR 400.00            INR 2,507.50",
]).encode("utf-8")


def test_txt_statement_reads_like_the_pdf():
    result = read_statement("AccountStatement.txt", TXT_STATEMENT)
    assert [(r.date.isoformat(), r.amount, r.transaction_type) for r in result.rows] == [
        ("2026-06-01", 2500.00, "Income"), ("2026-06-03", 400.00, "Expense"), ("2026-06-12", 7.50, "Income")]
    assert "Payment from friend" in result.rows[0].description and result.skipped_rows == 0
    assert "Ending" not in result.rows[-1].description
    # The same bank account as the PDF: the import memory is shared.
    assert result.kind == "pdf:indian-bank"


def test_a_txt_that_isnt_a_statement_says_so():
    with pytest.raises(StatementError, match="Could not find any dated transaction rows"):
        read_statement("notes.txt", b"just some notes\nnothing dated here\n")


def test_a_pdf_is_tried_against_each_bank_in_turn(monkeypatch):
    from app.imports import statements
    from tests.test_india_post_import import STATEMENT_TEXT as POST_TEXT

    monkeypatch.setattr(statements, "READERS", {**statements.READERS, "pdf": ("PDF", lambda c: c.decode(), [indian_bank, statements.india_post])})
    assert read_statement("a.PDF", STATEMENT_TEXT.encode()).kind == "pdf:indian-bank"
    assert read_statement("b.pdf", POST_TEXT.encode()).kind == "pdf:india-post"
    with pytest.raises(StatementError, match="Indian Bank or India Post"):
        read_statement("c.pdf", b"a menu, not a statement")


def test_an_unreadable_pdf_says_so_without_the_library_text():
    import pytest
    from app.imports.statements.common import StatementError, pdf_text
    with pytest.raises(StatementError) as caught:
        pdf_text(b"%PDF-1.4 not really a pdf")
    assert str(caught.value).startswith("Could not read this PDF.") and "Error" not in str(caught.value)
