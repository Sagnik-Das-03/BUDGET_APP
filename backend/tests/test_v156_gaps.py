"""Gaps found after v1.56: a bad amount in the Sheet, yearly bills in the
forecast, a "--" date in a CSV, and a category with as many refunds as buys."""
from datetime import date, timedelta

from app.dashboard import calculations as calc, forecast, recurring
from app.imports.statements import read_statement
from app.models import SyncStatus, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.sheets import mapping
from app.sync.engine import pull, push

SHEET = "fake-id"


def test_fixing_a_row_the_sheet_could_not_read_rewrites_it_instead_of_adding_one(session, sheets):
    cat, acct = CategoryRepository(session).get_by_name("Shopping"), AccountRepository(session).get_or_create("Primary")
    txn = TransactionRepository(session).create(date=date(2026, 9, 5), description="Groceries", amount=500.0,
                                                transaction_type=TransactionType.expense, category=cat, account=acct)
    session.commit()
    sheets.ensure_sheet(SHEET, "Transactions")
    bad = mapping.to_row(transaction_id=txn.transaction_id, date=txn.date, description="Groceries", category="Shopping",
                         account="Primary", amount=500.0, transaction_type="Expense", period_key="2026-09", notes=None, deleted=False)
    bad[mapping.HEADERS.index("Amount")] = "five hundred"
    sheets.overwrite(SHEET, "Transactions", [mapping.HEADERS, bad])

    txn.amount = 550.0  # corrected in the app, waiting to be sent
    txn.sync_status = SyncStatus.pending
    session.commit()

    result = pull(session, sheets, SHEET, sheets.get_rows(SHEET, "Transactions"))
    session.commit()
    push(session, sheets, SHEET, result["id_to_row_number"])

    rows = [r for r in sheets.get_rows(SHEET, "Transactions")[1:] if r and r[0] == txn.transaction_id]
    assert len(rows) == 1 and float(rows[0][mapping.HEADERS.index("Amount")]) == 550.0


def _bill(i, d, amount, description):
    return recurring.Entry(i, d, d.strftime("%Y-%m"), amount, "bill", "Insurance", description, recurring._base(description))


def test_a_yearly_bill_due_this_month_is_in_the_forecast():
    today = date(2026, 12, 10)
    entries = [_bill(1, date(2024, 12, 28), 18000.0, "Health insurance"), _bill(2, date(2025, 12, 28), 18000.0, "Health insurance")]
    # Everyday spending so there is history to forecast from.
    for n, place in enumerate(["Cafe", "Bakery", "Diner"], start=10):
        m = date(2026, 12 - (n - 9), 5)
        entries.append(recurring.Entry(n, m, m.strftime("%Y-%m"), 300.0, "bill", "Food", place, recurring._base(place)))
    entries.sort(key=lambda e: e.date)
    p = forecast.project(entries, today)
    assert [s.name for s in p["due"]] == ["Health insurance"]
    assert p["bills"] == 18000.0
    assert p["everyday"].get("Insurance") is None  # last year's payment isn't everyday spending


def test_a_placeholder_date_skips_that_row_and_says_so():
    csv = (b"Date,Description,Debit,Credit\n"
           b"01/09/2026,First,100,\n"
           b"--,No date,50,\n"
           b"02/09/2026,Second,200,\n"
           b"03/09/2026,Third,300,\n")
    result = read_statement("statement.csv", csv)
    assert [r.description for r in result.rows] == ["First", "Second", "Third"]
    assert result.skipped_rows == 1


def test_as_many_refunds_as_purchases_still_counts_as_refunds(session):
    cat, acct = CategoryRepository(session).get_by_name("Shopping"), AccountRepository(session).get_or_create("Primary")
    repo, first = TransactionRepository(session), date.today().replace(day=1)
    repo.create(date=first, description="Shoes", amount=2000.0, transaction_type=TransactionType.expense, category=cat, account=acct)
    repo.create(date=first, description="Shoes returned", amount=2000.0, transaction_type=TransactionType.income, category=cat, account=acct)
    session.commit()
    assert cat.id in calc.refund_categories(session, {cat.id: cat})
