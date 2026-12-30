"""Bills due soon, for the phone's morning reminder (app/dashboard/upcoming.py)."""
import json
from datetime import date

from app.core import db
from app.dashboard import upcoming
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

TODAY = date(2026, 12, 3)


def add(session, day, amount, description, category="RENT", kind=TransactionType.expense):
    TransactionRepository(session).create(
        date=day, description=description, amount=amount, transaction_type=kind,
        category=CategoryRepository(session).add(category), account=AccountRepository(session).resolve(None))


def monthly(session, description, amount, day, months=range(7, 12), category="RENT", kind=TransactionType.expense):
    for month in months:
        add(session, date(2026, month, day), amount, description, category, kind)


def test_bills_due_in_the_week_and_late_ones_not_far_ones(session):
    monthly(session, "Flat rent", 15000, 5)      # in two days
    monthly(session, "Streaming", 649, 1)        # its day passed, not paid yet
    monthly(session, "Gym", 1200, 20)            # more than a week away
    session.flush()
    assert upcoming.bills_due(session, TODAY) == [
        {"name": "Streaming", "amount": 649, "due": "2026-12-01", "late": True},
        {"name": "Flat rent", "amount": 15000, "due": "2026-12-05", "late": False},
    ]


def test_savings_and_income_are_not_reminded(session):
    monthly(session, "Index fund", 5000, 5, category="SIP")
    monthly(session, "Salary", 90000, 4, category="Income", kind=TransactionType.income)
    session.flush()
    assert upcoming.bills_due(session, TODAY) == []


def test_once_paid_the_next_one_counts_when_it_is_close(session):
    monthly(session, "Flat rent", 15000, 3, months=range(7, 13))  # December's paid on the 3rd
    session.flush()
    assert upcoming.bills_due(session, date(2026, 12, 29)) == [
        {"name": "Flat rent", "amount": 15000, "due": "2027-01-03", "late": False}]
    assert upcoming.bills_due(session, date(2026, 12, 10)) == []


def test_a_yearly_bill_close_to_its_date(session):
    for year in (2024, 2025):
        add(session, date(year, 12, 8), 24000, "Car insurance", "Insurance")
    session.flush()
    assert upcoming.bills_due(session, TODAY) == [{"name": "Car insurance", "amount": 24000, "due": "2026-12-08", "late": False}]


def test_the_phones_file_has_every_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    for name in ("Asha-HDFC", "Asha-SBI"):
        db.create_empty_db(f"{name}.db")
        with db.session_for(f"{name}.db") as s:
            CategoryRepository(s).ensure_defaults()
            AccountRepository(s).ensure_default()
            if name == "Asha-SBI":
                monthly(s, "Flat rent", 15000, 5)
            s.commit()
    out = tmp_path / "state" / "bills_due.json"
    upcoming.write_for_phone(out, [("Asha-HDFC", "Asha-HDFC.db"), ("Asha-SBI", "Asha-SBI.db"), ("Gone", "missing.db")], TODAY)
    assert json.loads(out.read_text()) == {"written": "2026-12-03", "items": [
        {"profile": "Asha-SBI", "symbol": "₹", "grouping": "en-IN", "name": "Flat rent", "amount": 15000, "due": "2026-12-05", "late": False}]}
