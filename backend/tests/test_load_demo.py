"""scripts/load_demo.py: no holes, nothing twice, and only the demo account."""
from datetime import date, timedelta

import pytest
from sqlalchemy import select

import app.core.db as db
import scripts.load_demo as load_demo
from app.imports.demo_data import seed_demo_data
from app.models import Transaction
from app.repositories.transactions import TransactionRepository

TODAY = date(2026, 12, 19)


def rows(session):
    return list(session.scalars(select(Transaction).order_by(Transaction.date)))


@pytest.fixture
def stopped_in_september(session):
    seed_demo_data(session, today=date(2026, 9, 24))
    like = rows(session)[0]
    TransactionRepository(session).create(date=date(2026, 12, 18), description="Test", amount=5, transaction_type="Expense",
                                          category=like.category, account=like.account)
    return session


def test_fills_the_hole_and_the_days_since(stopped_in_september):
    s = stopped_in_september
    before = {t.transaction_id: (t.date, t.description, t.amount) for t in rows(s)}
    load_demo.fill(s, "demo", TODAY)
    after = rows(s)
    assert {t.transaction_id: (t.date, t.description, t.amount) for t in after if t.transaction_id in before} == before
    days = sorted({t.date for t in after})
    assert max(b - a for a, b in zip(days, days[1:])) <= timedelta(days=load_demo.HOLE_DAYS) and days[-1] <= TODAY
    for month in (9, 10, 11, 12):
        this = [t for t in after if (t.date.year, t.date.month) == (2026, month)]
        assert [t.amount for t in this if t.description == "Monthly Salary"] == [90000]
        assert [t.description for t in this if t.description.startswith("Rent")] == [f"Rent (03/{month:02d})"]
    counts = [sum((t.date.year, t.date.month) == (2026, m) for t in after) for m in (8, 10, 11)]
    assert max(counts) < 2 * min(counts)


def test_again_adds_nothing_and_deleted_days_stay_gone(stopped_in_september):
    s = stopped_in_september
    load_demo.fill(s, "demo", TODAY)
    for t in rows(s):
        if date(2026, 10, 5) <= t.date <= date(2026, 10, 25):
            TransactionRepository(s).soft_delete(t.transaction_id)
    count = len(rows(s))
    load_demo.fill(s, "demo", TODAY)
    load_demo.fill(s, "demo", TODAY)
    assert len(rows(s)) == count


def test_only_the_demo_account(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_db_path_for", lambda f: tmp_path / f)
    for f in ("a.db", "b.db"):
        db.create_empty_db(f)
    users = {"demo": [{"username": "demo", "db_file": "a.db"}], "real": [{"username": "real", "db_file": "b.db"}]}
    monkeypatch.setattr(load_demo.registry, "tenants_for_account", lambda name: users[name])

    def count(f):
        with db.session_for(f) as s:
            return len(rows(s))

    assert load_demo.run(dry_run=True, today=TODAY)["demo"][0][2] > 300 and count("a.db") == 0
    load_demo.run(today=TODAY)
    assert count("a.db") > 300 and count("b.db") == 0
