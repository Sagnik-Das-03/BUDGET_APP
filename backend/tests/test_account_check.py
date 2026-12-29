"""All profiles' "needs attention": repeating payments due soon or late,
budgets used up or nearly, and a profile with nothing new lately."""
from datetime import date

from app.dashboard import account_check
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

TODAY = date(2026, 12, 3)


def add(session, day, amount, description, category="Other", kind=TransactionType.expense):
    TransactionRepository(session).create(
        date=day, description=description, amount=amount, transaction_type=kind,
        category=CategoryRepository(session).add(category), account=AccountRepository(session).resolve(None))


def monthly(session, description, amount, day, months=range(7, 12)):
    for month in months:
        add(session, date(2026, month, day), amount, description, "RENT")


def test_due_soon_and_late_payments_are_listed_and_far_ones_are_not(session):
    monthly(session, "Flat rent", 15000, 5)     # due on the 5th: in two days
    monthly(session, "Streaming", 649, 1)       # the 1st has passed, not paid yet: late
    monthly(session, "Gym", 1200, 28)           # weeks away
    session.flush()
    found = {r["name"]: r for r in account_check.repeating(session, TODAY)}
    assert found["Flat rent"] == {"name": "Flat rent", "amount": 15000, "due": "2026-12-05", "late": False}
    assert found["Streaming"]["late"] is True
    assert "Gym" not in found
    assert [r["name"] for r in account_check.repeating(session, TODAY)] == ["Streaming", "Flat rent"]  # soonest first


def test_a_paid_one_isnt_listed(session):
    monthly(session, "Flat rent", 15000, 5)
    add(session, date(2026, 12, 2), 15000, "Flat rent", "RENT")  # December's paid already, early
    session.flush()
    assert account_check.repeating(session, date(2026, 12, 3)) == []


def test_budgets_used_up_or_nearly(session):
    repo, categories = BudgetRepository(session), CategoryRepository(session)
    repo.set_goal(categories.add("Food-Order"), 1000, None)
    repo.set_goal(categories.add("Transport"), 500, None)
    repo.set_goal(categories.add("Shopping"), 5000, None)
    add(session, date(2026, 12, 1), 950, "Lunch", "Food-Order")   # 95%: nearly
    add(session, date(2026, 12, 2), 600, "Cab", "Transport")      # over
    add(session, date(2026, 12, 2), 100, "Socks", "Shopping")     # fine
    session.flush()
    assert {(b["category"], b["over"]) for b in account_check.budgets(session, TODAY)} == {("Food-Order", False), ("Transport", True)}


def test_a_profile_with_nothing_new_lately_stands_out(session):
    assert account_check.for_profile(session, TODAY)["stale"] is True  # nothing at all
    add(session, date(2026, 11, 20), 10, "Tea")
    session.flush()
    found = account_check.for_profile(session, TODAY)
    assert (found["last_transaction"], found["stale"]) == ("2026-11-20", True)  # 13 days
    add(session, date(2026, 11, 30), 10, "Tea")
    session.flush()
    assert account_check.for_profile(session, TODAY)["stale"] is False


def test_the_page_gets_each_profile_with_its_sync_and_the_phone_entries(tmp_path, monkeypatch):
    from app.api import account_view
    from app.core import db
    from app.phone_link import desktop
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    users = []
    for name in ("Asha-HDFC", "Asha-SBI"):
        db.create_empty_db(f"{name}.db")
        with db.session_for(f"{name}.db") as s:
            CategoryRepository(s).ensure_defaults()
            AccountRepository(s).ensure_default()
            if name == "Asha-HDFC":
                add(s, date.today(), 10, "Tea")
            s.commit()
        users.append({"username": name, "db_file": f"{name}.db"})
    monkeypatch.setattr(account_view, "_own", lambda account: users)
    monkeypatch.setattr(account_view.profiles, "status", lambda own: [
        {"name": "Asha-HDFC", "waiting": 2, "state": "idle", "error": "", "synced_at": "2026-12-29T10:00:00+00:00"},
        {"name": "Asha-SBI", "waiting": 0, "state": "error", "error": "Google said no", "synced_at": None}])
    monkeypatch.setattr(desktop, "waiting_count", lambda account: 3)
    found = account_view.attention(account="Asha")
    assert found["phone_waiting"] == 3 and found["stale_days"] == account_check.STALE_DAYS
    hdfc, sbi = found["profiles"]
    assert (hdfc["name"], hdfc["waiting"], hdfc["stale"], hdfc["sync_state"]) == ("Asha-HDFC", 2, False, "idle")
    assert (sbi["stale"], sbi["last_transaction"], sbi["sync_error"]) == (True, None, "Google said no")
