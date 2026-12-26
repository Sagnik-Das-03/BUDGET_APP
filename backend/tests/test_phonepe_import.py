import json
from datetime import date

import pytest

from app.api.imports import _stream_preview
from app.imports import statements
from app.imports.statements import india_post, indian_bank, phonepe
from app.imports.statements.common import StatementError

# The shape of a PhonePe "Transaction Statement" PDF's text. Names, numbers
# and amounts are all made up.
STATEMENT_TEXT = "\n".join([
    "Transaction Statement for 9000000000",
    "01 Sept, 2026 - 30 Nov, 2026",
    "Date Transaction Details Type Amount",
    "Nov 30, 2026 Paid to SAMPLE TEA STALL DEBIT ₹20",
    "08:07 am Transaction ID T2611300807300000000001",
    "UTR No. 100000000001",
    "Paid by XXXXXX1234",
    "Nov 29, 2026 Received from Test Friend CREDIT ₹1,250.50",
    "10:51 AM Transaction ID T2611291051330000000002 UTR No. 100000000002",
    "Credited to XXXXXX1234",
    "Page 1 of 2",
    "This is a system generated statement.",
    "Date Transaction Details Type Amount",
    "Nov 28, 2026 Paid to A Very Long Sample Merchant Name DEBIT ₹ 1,10,000",
    "Private Limited",
    "05:00 pm Transaction ID T2611281700000000000003 UTR No. 100000000003",
    "Paid by XXXXXX1234 ₹ 7 Gift Card ₹ 3",
    "Sept 05, 2026 Paid to UPI Lite DEBIT ₹500",
    "09:00 am Transaction ID T2609050900000000000004 UTR No. 100000000004",
    "Paid by XXXXXX1234",
    "Sep 04, 2026 Paid to Corner Shop DEBIT ₹15",
    "09:30 am Transaction ID T2609040930000000000005 UTR No. 100000000005",
    "Paid by UPI Lite",
    "Page 2 of 2",
])


def test_reads_every_payment():
    result = phonepe.read(STATEMENT_TEXT)
    assert [(r.date, r.description, r.amount, r.transaction_type) for r in result.rows] == [
        (date(2026, 11, 30), "Sample Tea Stall", 20.0, "Expense"),
        (date(2026, 11, 29), "From Test Friend", 1250.5, "Income"),
        (date(2026, 11, 28), "A Very Long Sample Merchant Name", 110000.0, "Expense"),
        (date(2026, 9, 5), "UPI Lite", 500.0, "Expense"),
        (date(2026, 9, 4), "Corner Shop", 15.0, "Expense"),
    ]
    assert result.skipped_rows == 0
    assert result.kind == "pdf:phonepe"
    assert len({r.row_key for r in result.rows}) == 5


def test_only_the_upi_lite_top_up_is_left_out_not_a_payment_made_from_it():
    assert [r.description for r in phonepe.read(STATEMENT_TEXT).rows if r.leave_out] == ["UPI Lite"]


@pytest.mark.parametrize("amount", ["₹20", "₹ 20", "Rs. 20", "20", "■20.00"])
def test_the_rupee_sign_can_be_lost_or_garbled(amount):
    rows = phonepe.read(f"Nov 30, 2026 Paid to Tea DEBIT {amount}").rows
    assert [(r.description, r.amount) for r in rows] == [("Tea", 20.0)]


def test_a_payment_that_cannot_be_read_is_counted_not_dropped_silently():
    result = phonepe.read("Nov 30, 2026 Paid to Tea DEBIT ₹20\nNov 29, 2026 Paid to Coffee\nTransaction ID T1\n"
                          "Nov 28, 2026 Paid to Milk DEBIT ₹30")
    assert [r.description for r in result.rows] == ["Tea", "Milk"]
    assert result.skipped_rows == 1


def test_other_text_is_not_a_phonepe_statement():
    with pytest.raises(StatementError):
        phonepe.read("Account Statement\n18 Jun 2026 SOMETHING - INR 10.00 INR 20.00")


def test_the_bank_readers_leave_it_to_this_one(monkeypatch):
    for reader in (indian_bank, india_post):
        with pytest.raises(StatementError):
            reader.read(STATEMENT_TEXT)
    monkeypatch.setitem(statements.READERS, "pdf", ("PDF", lambda content: STATEMENT_TEXT, statements.READERS["pdf"][2]))
    assert statements.read_statement("PhonePe_Statement.pdf", b"").kind == "pdf:phonepe"


def test_the_preview_says_why_a_row_is_left_out(session):
    *_, done = (json.loads(line) for line in _stream_preview(phonepe.read(STATEMENT_TEXT), session))
    assert [r["leave_out"] for r in done["rows"]] == ["", "", "", "UPI Lite top-up", ""]


def test_a_pdf_with_a_password_says_so(monkeypatch):
    import pdfplumber

    class PDFPasswordIncorrect(Exception):
        pass

    def refuse(*_args, **_kwargs):
        raise PDFPasswordIncorrect()
    monkeypatch.setattr(pdfplumber, "open", refuse)
    with pytest.raises(StatementError, match="has a password"):
        statements.read_statement("statement.pdf", b"%PDF")


# ---------- the CSV ----------

CSV_TEXT = "\n".join([
    "Transaction Statement for 9000000000",
    "Date,Transaction Details,Type,Amount,Transaction ID,UTR No",
    '"Nov 30, 2026 08:07 am",Paid to SAMPLE TEA STALL,DEBIT,₹20,T1,1',
    '2026-11-29 10:51:00,Received from Test Friend,CREDIT,"₹ 1,250.50",T2,2',
    "28/11/2026,Paid to Zomato,Debit,450,T3,3",
    "not a date,Paid to Someone,DEBIT,99,T4,4",
    "27-Nov-2026,Paid to UPI Lite,DEBIT,500.00,T5,5",
    "",
    "This is a system generated statement.",
])


def test_reads_the_csv_and_takes_debits_as_spending():
    result = statements.read_statement("phonepe.csv", CSV_TEXT.encode())
    assert [(r.date, r.description, r.amount, r.transaction_type, r.leave_out) for r in result.rows] == [
        (date(2026, 11, 30), "Sample Tea Stall", 20.0, "Expense", ""),
        (date(2026, 11, 29), "From Test Friend", 1250.5, "Income", ""),
        (date(2026, 11, 28), "Zomato", 450.0, "Expense", ""),
        (date(2026, 11, 27), "UPI Lite", 500.0, "Expense", "UPI Lite top-up"),
    ]
    assert result.skipped_rows == 1  # the unreadable date, without losing the rows after it
    assert result.kind == "pdf:phonepe"


def test_a_failed_payment_in_the_csv_is_not_added():
    text = "Date,Transaction Details,Type,Amount,Status,UTR\n30/11/2026,Paid to Tea,DEBIT,20,FAILED,1\n30/11/2026,Paid to Tea,DEBIT,20,SUCCESS,2"
    result = phonepe.read_csv(text)
    assert (len(result.rows), result.skipped_rows) == (1, 1)


def test_a_bank_csv_still_goes_to_the_generic_reader():
    result = statements.read_statement("bank.csv", b"Date,Narration,Debit,Credit\n30/11/2026,SHOP,20.00,\n")
    assert result.kind.startswith("csv:")
    assert result.rows[0].transaction_type == "Expense"


@pytest.mark.parametrize("said, simple", [
    ("Paid to SAMPLE TEA STALL", "Sample Tea Stall"),
    ("Received from TEST FRIEND", "From Test Friend"),
    ("Paid to Sample Foods Private Limited", "Sample Foods"),
    ("Paid to sample store pvt. ltd.", "Sample Store"),
    ("Mobile recharged 9000000000", "Mobile recharge"),  # no phone number kept
    ("DTH Recharged 1234567", "DTH recharge"),
    ("Bill paid - Electricity", "Electricity bill"),
    ("Paid to UPI Lite", "UPI Lite"),
    ("Paid to McSample Cafe", "McSample Cafe"),  # mixed case is left as it is
])
def test_descriptions_read_like_quick_add(said, simple):
    assert phonepe.simple(said) == simple


# ---------- one statement row, one entry already in the app ----------

def _typed(session, amount, day, kind=None):
    from app.models import TransactionType
    from app.repositories.accounts import AccountRepository
    from app.repositories.categories import CategoryRepository
    from app.repositories.transactions import TransactionRepository
    t = TransactionRepository(session).create(
        date=day, description="typed in Quick add", amount=amount, transaction_type=kind or TransactionType.expense,
        category=CategoryRepository(session).add("Food"), account=AccountRepository(session).ensure_default())
    session.commit()
    return t.transaction_id


def _preview(session, text):
    *_, done = (json.loads(line) for line in _stream_preview(phonepe.read_csv(text), session))
    return [(r["description"], r["is_duplicate"], r["duplicate_of"], r["leave_out"]) for r in done["rows"]]


HEAD = "Date,Transaction Details,Type,Amount,UTR No\n"


def test_two_payments_with_one_typed_in_leave_the_other_to_add(session):
    """Both ₹20 rows matched the one typed in, so the second was never added."""
    typed = _typed(session, 20, date(2026, 11, 30))
    rows = _preview(session, HEAD + "30/11/2026,Paid to Tea,DEBIT,20,1\n30/11/2026,Paid to Tea,DEBIT,20,2\n")
    assert [(r[1], r[2]) for r in rows] == [(True, typed), (False, None)]


def test_a_payment_typed_in_a_day_or_two_off_is_still_found(session):
    """Only the same day counted: typed on Saturday, booked on Monday, added twice."""
    typed = _typed(session, 450, date(2026, 11, 28))
    assert _preview(session, HEAD + "30/11/2026,Paid to Zomato,DEBIT,450,1\n")[0][1:3] == (True, typed)
    assert _preview(session, HEAD + "05/12/2026,Paid to Zomato,DEBIT,450,1\n")[0][1] is False  # a week off: another one


def test_each_row_keeps_the_entry_of_its_own_day(session):
    first, second = _typed(session, 50, date(2026, 11, 1)), _typed(session, 50, date(2026, 11, 3))
    rows = _preview(session, HEAD + "02/11/2026,Paid to Milk,DEBIT,50,1\n03/11/2026,Paid to Milk,DEBIT,50,2\n")
    assert [r[2] for r in rows] == [first, second]  # the 3rd's own entry isn't taken by the 2nd's nearby one


def test_a_bank_statements_upi_lite_top_up_is_left_out_too(session):
    """Bank -> UPI Lite, then the payments: counting the top-up as well counts that money twice."""
    from app.imports import statements
    text = "Date,Narration,Debit,Credit\n30/11/2026,UPI/DR/123456/UPI LITE/HDFC,500.00,\n30/11/2026,SHOP,20.00,\n"
    *_, done = (json.loads(line) for line in _stream_preview(statements.read_statement("bank.csv", text.encode()), session))
    assert [r["leave_out"] for r in done["rows"]] == ["UPI Lite top-up", ""]
