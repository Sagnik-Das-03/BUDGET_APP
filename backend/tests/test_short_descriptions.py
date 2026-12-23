"""Bank narrations shortened for lists (app/core/descriptions.py). Every
name, id and number here is made up."""
import pytest

from app.core.descriptions import short


@pytest.mark.parametrize("description,kind,expected", [
    # Indian Bank: IFSC first, the name second.
    ("SBIN0001234/RAVI KUMAR/XXXXXX1234/ravi.k@oksbi/UPI/612345678901/Payment from Ravi /UPI : CR", "Income", "UPI from Ravi Kumar"),
    ("YESB0YBLUPI/paytm shop /XX/paytm-123@ptys /UPI/612345678901/Payment /UPI : DR", "Expense", "UPI to Paytm Shop"),
    # Indian Bank's other form, and SBI's: the name after the reference.
    ("UPI/CR/111111/TEST USER /SBIN00000/test@upi/UPI/0000", "Income", "UPI from Test User"),
    ("WDL TFR UPI/DR/612345678901/ASHA RAO 23 Dec 2026 TRANSFER", "Expense", "UPI to Asha Rao"),
    ("DEP TFR UPI/CR/612345678901/Asha Rao/SBIN/asha9@oksbi/UPI", "Income", "UPI from Asha Rao"),
    # HDFC.
    ("UPI-ZOMATO LTD-zomato@hdfcbank-HDFC0000001-612345678901-ORDER", "Expense", "UPI to Zomato Ltd"),
    ("TRAN DATE -(MMDD) 0604 TRAN TIME -(HHMMSS)101010/SELF-CASH/ATM WDL IDIB000X001 ATM", "Expense", "ATM cash withdrawal"),
    ("CREDIT INTEREST", "Income", "Interest"),
    ("Credit Interest", "Income", "Interest"),
    # Nothing to shorten: shown as it is.
    ("Groceries (12/03/2026)", "Expense", ""),
    ("UPI/DR/612345678901/9876543210/YBL/x@ybl", "Expense", ""),  # no name, only a number
    ("Rent", "Expense", ""),
])
def test_short(description, kind, expected):
    assert short(description, kind) == expected


def test_transactions_carry_it_and_keep_the_full_text(session):
    from datetime import date

    from app.models import TransactionType
    from app.repositories.accounts import AccountRepository
    from app.repositories.categories import CategoryRepository
    from app.repositories.transactions import TransactionRepository
    from app.api.transactions import _to_out

    CategoryRepository(session).ensure_defaults()
    full = "SBIN0001234/RAVI KUMAR/XX1234/ravi@oksbi/UPI/612345678901/Payment /UPI : CR"
    t = TransactionRepository(session).create(
        date=date(2026, 6, 1), description=full, amount=100, transaction_type=TransactionType.income,
        category=CategoryRepository(session).add("Income"), account=AccountRepository(session).ensure_default())
    out = _to_out(t)
    assert (out.description, out.short_description) == (full, "UPI from Ravi Kumar")


def test_the_import_preview_shows_it_too(session):
    import json

    from app.api.imports import _stream_preview
    from app.imports.statements import read_statement
    from app.repositories.categories import CategoryRepository
    from tests.test_indian_bank_import import TXT_STATEMENT

    CategoryRepository(session).ensure_defaults()
    *_, done = (json.loads(line) for line in _stream_preview(read_statement("s.txt", TXT_STATEMENT), session))
    assert [r["short_description"] for r in done["rows"]] == ["UPI from Testuser", "", "Interest"]
