"""All profiles keeps each profile's figures until its file changes
(app/core/profile_cache.py): never a stale number, never a second look at
a profile that hasn't changed."""
from datetime import date, timedelta

import pytest

from app.api import account_view
from app.core import db, profile_cache
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository


def add(name, amount, description="Tea", day=None):
    with db.session_for(f"{name}.db") as s:
        TransactionRepository(s).create(date=day or date.today(), description=description, amount=amount,
                                        transaction_type=TransactionType.expense,
                                        category=CategoryRepository(s).get_by_name("Shopping"), account=AccountRepository(s).default())
        s.commit()


@pytest.fixture()
def account(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    users = []
    for name in ("Asha-HDFC", "Asha-SBI"):
        db.create_empty_db(f"{name}.db")
        with db.session_for(f"{name}.db") as s:
            CategoryRepository(s).ensure_defaults()
            AccountRepository(s).ensure_default()
            s.commit()
        users.append({"username": name, "db_file": f"{name}.db", "tags": [], "color": None})
        add(name, 100)
    monkeypatch.setattr(account_view, "_own", lambda account: users)
    opened = []
    real = account_view.session_for

    def counted(db_file):
        opened.append(db_file)
        return real(db_file)
    monkeypatch.setattr(account_view, "session_for", counted)
    return users, opened


def spent(view, name):
    return next(p["expenses"] for p in view["profiles"] if p["name"] == name)


def test_a_second_look_opens_nothing_and_a_change_shows_at_once(account):
    users, opened = account
    first = account_view.account_view("this_month", account="Asha")
    assert spent(first, "Asha-HDFC") == 100 and len(opened) == 4  # each profile: its figures, then its net worth by month
    opened.clear()
    assert account_view.account_view("this_month", account="Asha") == first and opened == []

    add("Asha-SBI", 50)  # a sync, the phone link or this app: any write
    again = account_view.account_view("this_month", account="Asha")
    assert spent(again, "Asha-SBI") == 150 and spent(again, "Asha-HDFC") == 100
    assert opened == ["Asha-SBI.db", "Asha-SBI.db"]  # only the profile that changed


def test_each_range_is_kept_apart_and_a_name_is_always_read_fresh(account):
    users, opened = account
    add("Asha-HDFC", 900, day=date.today() - timedelta(days=400))
    assert spent(account_view.account_view("this_month", account="Asha"), "Asha-HDFC") == 100
    assert spent(account_view.account_view("all_time", account="Asha"), "Asha-HDFC") == 1000
    users[0]["color"] = "#112233"  # kept in the profile list, not the file
    assert account_view.account_view("this_month", account="Asha")["profiles"][0]["color"] == "#112233"


def test_a_new_day_works_it_out_again(account, monkeypatch):
    users, opened = account
    account_view.account_view("this_month", account="Asha")
    opened.clear()

    class Tomorrow(date):
        @classmethod
        def today(cls):
            return date.today() + timedelta(days=1)
    monkeypatch.setattr(profile_cache, "date", Tomorrow)
    account_view.account_view("this_month", account="Asha")
    assert len(opened) == 4


def test_what_changed_while_it_was_worked_out_isnt_kept(account):
    calls = []

    def work_out():
        calls.append(1)
        if len(calls) == 1:
            add("Asha-HDFC", 5)  # written to in the meantime
        return len(calls)
    assert profile_cache.kept("Asha-HDFC.db", ("x",), work_out) == 1
    assert profile_cache.kept("Asha-HDFC.db", ("x",), work_out) == 2  # not the first answer
    assert profile_cache.kept("Asha-HDFC.db", ("x",), work_out) == 2  # now kept


def test_a_caller_changing_an_answer_changes_nothing_kept(account):
    first = profile_cache.kept("Asha-HDFC.db", ("y",), lambda: {"rows": [1]})
    first["rows"].append(2)
    assert profile_cache.kept("Asha-HDFC.db", ("y",), lambda: {"rows": ["never"]}) == {"rows": [1]}


def test_the_needs_attention_list_is_kept_too_and_follows_a_change(account, monkeypatch):
    users, opened = account
    monkeypatch.setattr(account_view.profiles, "status", lambda own: [])
    from app.phone_link import desktop
    monkeypatch.setattr(desktop, "waiting_count", lambda account: 0)
    before = account_view.attention(account="Asha")
    opened.clear()
    assert account_view.attention(account="Asha") == before and opened == []
    add("Asha-HDFC", 1, day=date.today() - timedelta(days=1))
    account_view.attention(account="Asha")
    assert opened == ["Asha-HDFC.db"]
