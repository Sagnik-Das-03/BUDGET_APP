from app.imports.statements import india_post

# Mirrors the real-world shape this parser was built against: an India Post
# "My Transactions" statement whose text doesn't extract in visual reading
# order - each row's Dr./Cr. marker, its (sometimes two-line-wrapped)
# remarks, and its "date date amount balance" line interleave, e.g. the
# marker, then "BY CHEQUE", then the date/amount line, then "WITHDRAWAL".
# Account/branch details, dates and amounts below are all made up.
STATEMENT_TEXT = "\n".join([
    "||MY TRANSACTIONS",
    "Search Criteria",
    "Transaction Date From: 01-01-2025",
    "Transactions List - SBCHQ- TESTUSER - 000000000000",
    "Natur",
    "e Of",
    "Transaction Transaction Transactio Account",
    "Value Date Trans Amount",
    "Date Remarks n Type Balance",
    "action",
    "Dr.",
    "BY CHEQUE",
    "14-06-2026 14-06-2026 1,111.00 2,512.45",
    "WITHDRAWAL",
    "Cr.",
    "09-05-2026 09-05-2026 BY CASH DEPOSIT 2,500.00 3,623.45",
    "Cr.",
    "Consolidated",
    "31-03-2026 31-03-2026 123.45 1,123.45",
    "Interest Payment",
])


def _parse():
    return india_post.read(STATEMENT_TEXT)


def test_parses_all_three_transactions():
    result = _parse()
    assert len(result.rows) == 3
    assert result.skipped_rows == 0


def test_dr_cr_map_to_expense_income():
    result = _parse()
    expense = [r for r in result.rows if r.transaction_type == "Expense"]
    income = [r for r in result.rows if r.transaction_type == "Income"]
    assert len(expense) == 1 and expense[0].amount == 1111.00
    assert len(income) == 2


def test_remarks_wrapped_around_the_date_line_are_joined_in_order():
    result = _parse()
    cheque = next(r for r in result.rows if r.amount == 1111.00)
    assert cheque.description == "BY CHEQUE WITHDRAWAL"
    interest = next(r for r in result.rows if r.amount == 123.45)
    assert interest.description == "Consolidated Interest Payment"


def test_inline_remarks_on_the_date_line_itself():
    result = _parse()
    deposit = next(r for r in result.rows if r.amount == 2500.00)
    assert deposit.description == "BY CASH DEPOSIT"


def test_dates_parsed_as_dd_mm_yyyy():
    result = _parse()
    cheque = next(r for r in result.rows if r.amount == 1111.00)
    assert cheque.date.isoformat() == "2026-06-14"


def test_preamble_and_header_lines_are_not_transactions():
    result = _parse()
    joined = " ".join(r.description for r in result.rows).upper()
    assert "SEARCH CRITERIA" not in joined
    assert "ACCOUNT" not in joined
