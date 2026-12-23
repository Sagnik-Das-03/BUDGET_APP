"""Importing a profile's backup (app/imports/export_import.py)."""
from datetime import date

from app.imports.export_import import EXPORT_FORMAT, EXPORT_VERSION, export_tenant_data, import_tenant_data
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository


def _add(session, description, amount, day=date(2026, 12, 1)):
    return TransactionRepository(session).create(
        date=day, description=description, amount=amount, transaction_type=TransactionType.expense,
        category=CategoryRepository(session).add("Food"), account=AccountRepository(session).ensure_default())


def _rows(session):
    return sorted((t.description, t.amount) for t in TransactionRepository(session).filter())


def test_another_profiles_backup_keeps_every_row(session):
    """Each profile numbers its own rows, so profile A's TXN-2026-000001 is
    not this profile's. Before, every such row was skipped as "already there"."""
    backup = {"format": EXPORT_FORMAT, "version": EXPORT_VERSION, "tenant_username": "A", "transactions": [
        {"transaction_id": "TXN-2026-000001", "date": "2026-12-03", "description": "Chai", "amount": 20,
         "transaction_type": "Expense", "category": "Food"},
        {"transaction_id": "TXN-2026-000002", "date": "2026-12-03", "description": "Chai", "amount": 20,
         "transaction_type": "Expense", "category": "Food"},
        {"transaction_id": "TXN-2026-000003", "date": "2026-12-01", "description": "Rent", "amount": 9000,
         "transaction_type": "Expense", "category": "Food"}]}
    _add(session, "Rent", 9000)  # the same row is already here: TXN-2026-000001
    _add(session, "Bus", 30)  # TXN-2026-000002, nothing like A's
    out = import_tenant_data(session, backup, "B")
    assert out["transactions_created"] == 2 and out["transactions_skipped_existing"] == 1
    assert _rows(session) == [("Bus", 30), ("Chai", 20), ("Chai", 20), ("Rent", 9000)]
    # A second import of the same file adds nothing.
    assert import_tenant_data(session, backup, "B")["transactions_created"] == 0
    assert len(_rows(session)) == 4


def test_own_backup_matches_by_id(session):
    _add(session, "Rent", 9000)
    backup = export_tenant_data(session, "B")
    TransactionRepository(session).update("TXN-2026-000001", amount=9500)  # edited since
    out = import_tenant_data(session, backup, "B")
    assert out["transactions_created"] == 0 and _rows(session) == [("Rent", 9500)]


def test_next_id_is_the_years_highest_plus_one(session):
    """One lookup instead of reading every id per new row (a 3,000-row
    import took 13 s and grew with the square of the rows)."""
    repo = TransactionRepository(session)
    assert repo.next_id(2026) == "TXN-2026-000001"
    _add(session, "a", 1)
    _add(session, "b", 1, day=date(2025, 6, 1))
    repo.create(date=date(2026, 1, 1), description="d", amount=1, transaction_type=TransactionType.expense,
                category=CategoryRepository(session).add("Food"), account=AccountRepository(session).ensure_default(),
                transaction_id="TXN-2026-000041")
    assert repo.next_id(2026) == "TXN-2026-000042" and repo.next_id(2025) == "TXN-2025-000002"
