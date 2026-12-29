"""The general PDF reader (imports/statements/general_pdf.py) and Excel files
(excel.py), tried on made-up statements in the shapes banks use: separate
Withdrawal and Deposit columns, one Amount column with Dr/Cr, newest first,
no balance, descriptions wrapped onto a second line, a second page. All the
data is made up; each PDF is a real file read the way an upload is."""
import io
import zipfile
from datetime import date

import pytest

from app.imports.statements import StatementError, read_statement
from tests.pdf_maker import make_pdf

DIGIT = 4.45  # Helvetica at 8 points: a digit's width, to right-align numbers


def table(headings: list[tuple[float, str]], rows: list[list[tuple[int, str]]], top: float = 760,
          above: list[str] = (), step: float = 13) -> list[tuple[float, float, str]]:
    """One page: a title, `headings` at their x, then each row's cells. A
    cell is (heading index, text); numbers end where their heading ends."""
    page = [(40, 800 - 14 * i, line) for i, line in enumerate(["Statement of account (made up)", *above])]
    page += [(x, top, text) for x, text in headings]
    for n, row in enumerate(rows, 1):
        for column, text in row:
            x, heading = headings[column]
            if column >= 0 and any(ch.isdigit() for ch in text) and "." in text and column > 1:
                x = x + DIGIT * len(heading) - DIGIT * len(text)
            page.append((x if column >= 0 else headings[1][0], top - n * step, text))
    return page


def read(pages) -> list[tuple]:
    result = read_statement("statement.pdf", make_pdf(pages))
    return [(r.date, r.description, r.amount, r.transaction_type) for r in result.rows]


TWO_COLUMNS = [(40, "Date"), (100, "Narration"), (300, "Withdrawal"), (370, "Deposit"), (450, "Balance")]


def test_separate_withdrawal_and_deposit_columns_with_a_wrapped_description():
    page = table(TWO_COLUMNS, [
        [(0, "01/12/26"), (1, "UPI/ZOMATO/88123"), (2, "450.00"), (4, "9,550.00")],
        [(-1, "FOOD ORDER")],  # the description's second line
        [(0, "02/12/26"), (1, "SALARY DECEMBER"), (3, "90,000.00"), (4, "99,550.00")],
        [(0, "05/12/26"), (1, "RENT TO LANDLORD"), (2, "22,000.00"), (4, "77,550.00")],
    ], above=["Opening Balance  10,000.00"])
    assert read([page]) == [
        (date(2026, 12, 1), "UPI/ZOMATO/88123 FOOD ORDER", 450.0, "Expense"),
        (date(2026, 12, 2), "SALARY DECEMBER", 90000.0, "Income"),
        (date(2026, 12, 5), "RENT TO LANDLORD", 22000.0, "Expense"),
    ]


def test_one_amount_column_with_dr_and_cr_and_a_value_date():
    headings = [(40, "Txn Date"), (100, "Value Date"), (160, "Description"), (360, "Amount"), (450, "Balance")]
    page = table(headings, [
        [(0, "1 Dec 2026"), (1, "1 Dec 2026"), (2, "NEFT FROM EMPLOYER"), (3, "50,000.00 Cr"), (4, "60,000.00 Cr")],
        [(0, "3 Dec 2026"), (1, "3 Dec 2026"), (2, "ELECTRICITY BILL"), (3, "2,345.50 Dr"), (4, "57,654.50 Cr")],
    ])
    assert read([page]) == [
        (date(2026, 12, 1), "NEFT FROM EMPLOYER", 50000.0, "Income"),
        (date(2026, 12, 3), "ELECTRICITY BILL", 2345.5, "Expense"),
    ]


def test_an_amount_with_no_side_is_told_by_the_balance():
    headings = [(40, "Date"), (100, "Particulars"), (360, "Amount"), (450, "Balance")]
    page = table(headings, [
        [(0, "2026-12-01"), (1, "OPENING DEPOSIT"), (2, "5,000.00"), (3, "15,000.00")],
        [(0, "2026-12-04"), (1, "GROCERIES"), (2, "1,200.00"), (3, "13,800.00")],
        [(0, "2026-12-09"), (1, "REFUND"), (2, "300.00"), (3, "14,100.00")],
    ], above=["Balance brought forward  10,000.00"])
    assert [(d, t) for d, _, _, t in read([page])] == [
        (date(2026, 12, 1), "Income"), (date(2026, 12, 4), "Expense"), (date(2026, 12, 9), "Income")]


def test_newest_first_is_read_in_its_own_order():
    page = table(TWO_COLUMNS, [
        [(0, "05/12/2026"), (1, "RENT"), (2, "22,000.00"), (4, "77,550.00")],
        [(0, "02/12/2026"), (1, "SALARY"), (3, "90,000.00"), (4, "99,550.00")],
        [(0, "01/12/2026"), (1, "TEA"), (2, "450.00"), (4, "9,550.00")],
    ])
    assert [(d.day, t) for d, _, _, t in read([page])] == [(5, "Expense"), (2, "Income"), (1, "Expense")]


def test_no_balance_column_goes_by_the_column_each_amount_is_in():
    headings = [(40, "Date"), (100, "Details"), (330, "Debit"), (420, "Credit")]
    page = table(headings, [
        [(0, "01-12-2026"), (1, "CAB RIDE"), (2, "250.00")],
        [(0, "02-12-2026"), (1, "CASHBACK"), (3, "25.00")],
    ])
    assert [(a, t) for _, _, a, t in read([page])] == [(250.0, "Expense"), (25.0, "Income")]


def test_a_dated_row_it_cant_read_is_counted_as_skipped_not_dropped():
    # The last row, past every balance check: a whole-number amount it doesn't take for money.
    headings = [(40, "Date"), (100, "Details"), (330, "Debit"), (420, "Credit")]
    page = table(headings, [
        [(0, "01-12-2026"), (1, "CAB RIDE"), (2, "250.00")],
        [(0, "02-12-2026"), (1, "SHOP"), (2, "900")],
    ])
    result = read_statement("statement.pdf", make_pdf([page]))
    assert [r.description for r in result.rows] == ["CAB RIDE"] and result.skipped_rows == 1


def test_a_second_page_with_the_headings_again():
    first = table(TWO_COLUMNS, [[(0, "01/12/26"), (1, "TEA"), (2, "50.00"), (4, "950.00")]],
                  above=["Opening Balance  1,000.00"])
    first.append((40, 40, "Page 1 of 2"))
    second = table(TWO_COLUMNS, [[(0, "02/12/26"), (1, "BOOKS"), (2, "150.00"), (4, "800.00")]])
    assert [d for _, d, _, _ in read([first, second])] == ["TEA", "BOOKS"]


def test_a_number_in_the_description_is_text():
    page = table(TWO_COLUMNS, [[(0, "01/12/26"), (1, "REFUND OF 99.00 FEE"), (3, "99.00"), (4, "1,099.00")]],
                 above=["Opening Balance  1,000.00"])
    assert read([page]) == [(date(2026, 12, 1), "REFUND OF 99.00 FEE", 99.0, "Income")]


def test_rows_that_dont_add_up_are_refused_not_guessed():
    page = table(TWO_COLUMNS, [
        [(0, "01/12/26"), (1, "TEA"), (2, "50.00"), (4, "950.00")],
        [(0, "02/12/26"), (1, "BOOKS"), (2, "150.00"), (4, "700.00")],  # should be 800.00
    ], above=["Opening Balance  1,000.00"])
    with pytest.raises(StatementError, match="add up"):
        read([page])


def test_a_page_with_no_table_says_so():
    with pytest.raises(StatementError):
        read([[(40, 800, "Dear customer, your statement is attached.")]])


def test_the_same_layout_is_known_again_and_another_isnt():
    one = table(TWO_COLUMNS, [[(0, "01/12/26"), (1, "TEA"), (2, "50.00"), (4, "950.00")]], above=["Opening Balance  1,000.00"])
    other = table([(40, "Date"), (100, "Details"), (330, "Debit"), (420, "Credit")], [[(0, "01-12-2026"), (1, "CAB"), (2, "250.00")]])
    kind = read_statement("a.pdf", make_pdf([one])).kind
    assert kind == read_statement("b.pdf", make_pdf([one])).kind
    assert kind != read_statement("c.pdf", make_pdf([other])).kind


# ---- Excel ----

def xlsx(rows: list[list]) -> bytes:
    """A minimal .xlsx: one sheet, text as shared strings, numbers as numbers."""
    strings: list[str] = []

    def cell(ref: str, value) -> str:
        if isinstance(value, (int, float)):
            return f'<c r="{ref}"><v>{value}</v></c>'
        strings.append(str(value))
        return f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'
    body = "".join(f'<row r="{n}">' + "".join(cell(f"{chr(65 + i)}{n}", v) for i, v in enumerate(r) if v != "") + "</row>"
                   for n, r in enumerate(rows, 1))
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/workbook.xml", f'<workbook {ns} xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                                      '<sheets><sheet name="Statement" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                                 '<Relationship Id="rId1" Target="worksheets/sheet1.xml" Type="x"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", f"<worksheet {ns}><sheetData>{body}</sheetData></worksheet>")
        z.writestr("xl/sharedStrings.xml", f"<sst {ns}>" + "".join(f"<si><t>{s}</t></si>" for s in strings) + "</sst>")
    return out.getvalue()


def test_an_excel_statement_with_a_preamble_and_excel_dates():
    content = xlsx([
        ["Account statement (made up)"], ["Account", "XXXX1234"], [],
        ["Date", "Narration", "Withdrawal Amt.", "Deposit Amt.", "Closing Balance"],
        [46357, "UPI/ZOMATO", 450, "", 9550],          # 1 December 2026, as Excel keeps it
        ["02/12/2026", "SALARY", "", 90000, 99550],     # or as text
    ])
    rows = read_statement("statement.xlsx", content).rows
    assert [(r.date, r.description, r.amount, r.transaction_type) for r in rows] == [
        (date(2026, 12, 1), "UPI/ZOMATO", 450.0, "Expense"), (date(2026, 12, 2), "SALARY", 90000.0, "Income")]


def test_not_an_excel_file_says_so():
    with pytest.raises(StatementError, match="Excel"):
        read_statement("statement.xlsx", b"not a zip")
