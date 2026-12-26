import pytest

from app.imports.statements import StatementError, read_statement


def parse_csv(content: bytes):
    return read_statement("statement.csv", content)

# Mirrors the real-world shape this parser was built against: an SBI email
# statement with an 18-row account/branch preamble before the real header,
# multi-line quoted "Details" cells, separate Debit/Credit columns, and a
# "Statement Summary" + disclaimer footer after the transactions.
SBI_STYLE_CSV = (
    '"Mr. TEST USER\n'
    'test@example.com","Some Bank",,,,\n'
    'Date of Statement  :  01-01-2026,Branch Code  :  1234,,,,\n'
    '"Clear Balance  :  1,000.00CR",Branch Name  :  TEST BRANCH,,,,\n'
    'Statement From  :  01-04-2025  to  31-03-2026,,,,,\n'
    'Date,Details,Ref No/Cheque No,Debit,Credit,Balance\n'
    '02/04/2025," DEP TFR   UPI/CR/12345/SOMEONE/SBIN/someone\n'
    ' 19/me   0097735162098 AT TEST BRANCH",,,6000.00,8546.26\n'
    '02/04/2025," WDL TFR   UPI/DR/67890/ZOMATO L/ICIC/zomato\n'
    ' /Paym   0097693162093 AT TEST BRANCH",,164.45,,4935.81\n'
    '06/04/2025," WDL TFR   UPI/DR/11111/UPILITE   \n'
    ' 0095809162097 AT TEST BRANCH",,1000.00,,3935.81\n'
    ',,,,,\n'
    'Statement Summary : 01-04-2025  To  31-03-2026,,,,,\n'
    'Brought Forward,Dr Count,Cr Count,Total Debits,Total Credits,Closing Balance\n'
    '"0.00CR",2,1,"1,164.45","6,000.00","4,835.55CR",,,,,\n'
    ',,,,,\n'
    '"Please do not share your ATM, PIN, OTP with anyone.",,,,,\n'
).encode("utf-8")


def test_parses_all_transaction_rows_and_stops_at_footer():
    result = parse_csv(SBI_STYLE_CSV)
    assert len(result.rows) == 3
    assert result.skipped_rows == 0


def test_handles_multiline_quoted_description():
    result = parse_csv(SBI_STYLE_CSV)
    zomato = next(r for r in result.rows if "ZOMATO" in r.description.upper())
    assert "\n" not in zomato.description
    assert "ZOMATO" in zomato.description


def test_debit_credit_columns_map_to_expense_income():
    result = parse_csv(SBI_STYLE_CSV)
    income = [r for r in result.rows if r.transaction_type == "Income"]
    expense = [r for r in result.rows if r.transaction_type == "Expense"]
    assert len(income) == 1
    assert income[0].amount == 6000.00
    assert len(expense) == 2


def test_income_rows_always_categorized_as_income():
    result = parse_csv(SBI_STYLE_CSV)
    income = [r for r in result.rows if r.transaction_type == "Income"][0]
    assert income.category_guess == ""  # filled from the flagged income category by app/api/imports.py


def test_category_guessing_matches_known_merchants():
    result = parse_csv(SBI_STYLE_CSV)
    zomato = next(r for r in result.rows if "ZOMATO" in r.description.upper())
    upilite = next(r for r in result.rows if "UPILITE" in r.description.upper())
    assert zomato.category_guess == "Food-Order"
    assert upilite.category_guess == "Savings"


def test_dates_parsed_as_dd_mm_yyyy():
    result = parse_csv(SBI_STYLE_CSV)
    assert result.rows[0].date.isoformat() == "2025-04-02"


def test_raises_when_no_header_found():
    with pytest.raises(StatementError):
        parse_csv(b"just,some,random,text\nwith,no,transaction,columns\n")


def test_amount_only_csv_uses_sign_for_type():
    csv_bytes = (
        "Date,Description,Amount\n"
        "01/05/2025,Salary,50000\n"
        "02/05/2025,Groceries,-1200.50\n"
    ).encode("utf-8")
    result = parse_csv(csv_bytes)
    assert len(result.rows) == 2
    salary, groceries = result.rows
    assert salary.transaction_type == "Income" and salary.amount == 50000
    assert groceries.transaction_type == "Expense" and groceries.amount == 1200.50


def test_zero_or_dash_in_the_unused_column_is_not_an_amount():
    """HDFC-style files write 0.00 (or -) where SBI leaves the cell blank:
    the salary below used to be read as a 0.00 withdrawal and dropped."""
    result = parse_csv(b"Date,Narration,Withdrawal Amt,Deposit Amt\n"
                       b"01/04/2026,SALARY ACME,0.00,\"50,000.00\"\n"
                       b"02/04/2026,ZOMATO,450.00,0.00\n"
                       b"03/04/2026,REFUND,-,120.00\n")
    assert [(r.description, r.amount, r.transaction_type) for r in result.rows] == [
        ("SALARY ACME", 50000.0, "Income"), ("ZOMATO", 450.0, "Expense"), ("REFUND", 120.0, "Income")]
    assert result.skipped_rows == 0


def test_one_date_order_for_the_whole_file():
    """Row by row, 12/05 read as 12 May but 12/25 as 25 December. A file
    with any month/day date is read month/day throughout."""
    us = parse_csv(b"Date,Description,Amount\n12/05/2026,A,-1\n12/25/2026,B,-2\n")
    assert [str(r.date) for r in us.rows] == ["2026-12-05", "2026-12-25"]
    india = parse_csv(b"Date,Description,Amount\n12/05/2026,A,-1\n25/12/2026,B,-2\n")
    assert [str(r.date) for r in india.rows] == ["2026-05-12", "2026-12-25"]


def test_amount_with_a_dr_cr_column():
    result = parse_csv(b"Txn Date,Narration,Amount (INR),Dr/Cr\n"
                       b"05 Jan 2026,UPI-ZOMATO,\"1,200.50\",DR\n"
                       b"06 Jan 2026,NEFT SALARY,50000,CR\n")
    assert [(r.date.isoformat(), r.amount, r.transaction_type) for r in result.rows] == [
        ("2026-01-05", 1200.5, "Expense"), ("2026-01-06", 50000.0, "Income")]


def test_dr_cr_written_after_the_amount_and_brackets_for_minus():
    result = parse_csv(b"Date,Description,Amount\n"
                       b"05-Jan-26,Shop,\"Rs. 300.00 Dr\"\n"
                       b"06-Jan-26,Refund,450.00 Cr\n"
                       b"07-Jan-26,Fee,(20.00)\n")
    assert [(r.amount, r.transaction_type) for r in result.rows] == [
        (300.0, "Expense"), (450.0, "Income"), (20.0, "Expense")]


def test_a_row_without_a_date_mid_table_does_not_end_the_import():
    result = parse_csv(b"Date,Description,Debit,Credit\n"
                       b"2026-01-05 10:15:00,First,100,\n"
                       b",continued from the line above,,\n"
                       b"2026-01-06,Second,200,\n"
                       b"Statement Summary,,,\n"
                       b"2026-02-01,Not a transaction,1,\n")
    assert [r.description for r in result.rows] == ["First", "Second"]
