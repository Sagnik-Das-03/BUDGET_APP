"""The phone's "Due now": repeating payments that are due, one tap to queue."""
from datetime import date

import pytest

from app.core import db
from app.dashboard import recurring
from app.models import TransactionType
from app.phone_link import entry, queue
from app.phone_link.store import JsonFile
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.security.user_registry import UserRegistry

TODAY = date(2026, 12, 5)


@pytest.fixture
def phone(tmp_path, monkeypatch):
    reg = UserRegistry(tmp_path / "registry.yaml")
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    monkeypatch.setattr(entry, "registry", reg)
    monkeypatch.setattr(queue, "_file", JsonFile(tmp_path / "queue.json", {"items": []}))
    monkeypatch.setattr(queue, "_skipped", JsonFile(tmp_path / "skipped.json", {}))
    for account in ("Asha", "Ravi"):
        reg.add_account(account, "pw")
    for name, account in (("Asha-HDFC", "Asha"), ("Ravi", "Ravi")):
        db.create_empty_db(f"{name}.db")
        with db.session_for(f"{name}.db") as s:
            CategoryRepository(s).ensure_defaults()
            AccountRepository(s).ensure_default()
            s.commit()
        reg.add_user(name, f"{name}.db")
        reg.set_tenant_account(name, account)
    # Asha: rent and salary on the 1st, SIP on the 2nd (paid this month), a gym bill on the 10th.
    add("Asha-HDFC", [("Rent", "Rent", 15000, 1), ("Salary", "Salary", 85000, 1), ("SIP", "SIP", 5000, 2),
                      ("Gym", "Health", 1200, 10)], months=("2026-08", "2026-09", "2026-10", "2026-11"))
    add("Asha-HDFC", [("SIP", "SIP", 5000, 2)], months=("2026-12",))
    add("Ravi", [("Rent", "Rent", 9000, 1)], months=("2026-08", "2026-09", "2026-10", "2026-11"))
    return reg


def add(profile, rows, months):
    with db.session_for(f"{profile}.db") as s:
        repo, categories, accounts = TransactionRepository(s), CategoryRepository(s), AccountRepository(s)
        for month in months:
            for description, category, amount, day in rows:
                income = category == "Salary"
                cat = categories.add(category)
                cat.is_income = income
                repo.create(date=date(int(month[:4]), int(month[5:]), day), description=description, amount=amount,
                            transaction_type=TransactionType.income if income else TransactionType.expense,
                            category=cat, account=accounts.resolve(None))
        s.commit()


def shown(account="Asha", today=TODAY):
    return {d["description"]: d for d in entry.due(account, today)}


def test_only_what_is_due_and_not_paid(phone):
    due = shown()
    assert set(due) == {"Rent", "Salary"}  # SIP is paid, the gym isn't due before the 10th
    assert due["Rent"]["amount"] == 15000 and due["Rent"]["category"] == "Rent" and due["Rent"]["transaction_type"] == "Expense"
    assert due["Salary"]["transaction_type"] == "Income" and due["Rent"]["profile"] == "Asha-HDFC"
    assert set(shown("Ravi")) == {"Rent"} and shown("Ravi")["Rent"]["amount"] == 9000  # each account its own
    assert "Gym" in shown(today=date(2026, 12, 10))


def test_one_tap_queues_it_and_it_leaves_the_list(phone):
    rent = shown()["Rent"]
    entry.answer_due("Asha", "Asha-HDFC", rent["key"], True, TODAY)
    (item,) = queue.items_for("Asha")
    assert item["profile"] == "Asha-HDFC" and item["state"] == "waiting"
    assert {k: item["transaction"][k] for k in ("date", "description", "amount", "category", "transaction_type")} == {
        "date": "2026-12-05", "description": "Rent", "amount": 15000, "category": "Rent", "transaction_type": "Expense"}
    assert set(shown()) == {"Salary"}
    with pytest.raises(LookupError):
        entry.answer_due("Asha", "Asha-HDFC", rent["key"], True, TODAY)  # not twice
    # Declined on the desktop: it's due again.
    queue._file.write({"items": [{**item, "state": "declined", "answered_at": 1e12}]})
    assert "Rent" in shown()


def test_not_this_month(phone):
    salary = shown()["Salary"]
    entry.answer_due("Asha", "Asha-HDFC", salary["key"], False, TODAY)
    assert set(shown()) == {"Rent"} and not queue.items_for("Asha")
    assert not queue.skipped("Asha", "2027-01")  # only this month
    assert set(shown("Ravi")) == {"Rent"}  # another account's answer is its own


def test_only_its_own_and_only_what_is_there(phone):
    rent = shown()["Rent"]
    with pytest.raises(LookupError):
        entry.answer_due("Ravi", "Asha-HDFC", rent["key"], True, TODAY)  # not Ravi's profile
    with pytest.raises(LookupError):
        entry.answer_due("Asha", "Asha-HDFC", "made|up", True, TODAY)
    with db.session_for("Asha-HDFC.db") as s:  # "this doesn't repeat" on the Recurring page
        recurring.set_ignored(s, [rent["key"]])
        s.commit()
    assert "Rent" not in shown()
