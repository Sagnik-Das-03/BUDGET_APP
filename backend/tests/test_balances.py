"""What an account holds, worked out from a balance typed in."""
from datetime import date, datetime, timedelta

import pytest

from app.imports.export_import import export_tenant_data, import_tenant_data
from app.models import BalanceCheck, Transaction, TransactionType
from app.money import balances
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

TODAY = date(2026, 12, 23)


def add(session, day, amount, kind=TransactionType.expense, category="Food-Order", account=None):
    TransactionRepository(session).create(
        date=day, description=category, amount=amount, transaction_type=kind,
        category=CategoryRepository(session).add(category), account=AccountRepository(session).resolve(account))
    session.commit()


def primary(session):
    return AccountRepository(session).resolve(None)


def test_no_balance_until_one_is_typed_in(session):
    add(session, date(2026, 12, 1), 500)
    assert balances.overview(session, TODAY) == {"accounts": [], "total": None, "series": []}
    assert balances.total_now(session) is None


def test_forwards_and_backwards_from_a_check(session):
    add(session, date(2026, 11, 1), 50000, TransactionType.income, "Income")
    add(session, date(2026, 11, 20), 2000)
    add(session, date(2026, 12, 5), 3000)
    add(session, date(2026, 12, 10), 5000, category="SIP")  # money that left the account: counts
    name = primary(session).name
    out = balances.record(session, name, date(2026, 12, 1), 60000)  # end of 1 Dec
    session.commit()
    assert out["expected"] is None and out["off"] is None  # nothing to compare yet
    acct = primary(session).id
    assert balances.balance_on(session, acct, TODAY) == 52000
    assert balances.balance_on(session, acct, date(2026, 11, 25)) == 60000  # nothing between
    assert balances.balance_on(session, acct, date(2026, 10, 31)) == 12000  # before the income and the 2,000
    view = balances.overview(session, TODAY)
    assert view["total"] == 52000 and view["accounts"][0]["checked"] == {"date": "2026-12-01", "balance": 60000}
    assert [p["month"] for p in view["series"][0]["points"]] == ["2026-11", "2026-12"]  # from its first row


def test_a_new_check_says_how_far_off_the_app_was(session):
    name = primary(session).name
    balances.record(session, name, date(2026, 12, 1), 10000)
    add(session, date(2026, 12, 5), 1000)
    out = balances.record(session, name, date(2026, 12, 20), 8500)  # 500 not recorded
    session.commit()
    assert (out["expected"], out["off"], out["since"]) == (9000, -500, "2026-12-01")
    assert balances.balance_on(session, primary(session).id, TODAY) == 8500  # the newer check wins
    again = balances.record(session, name, date(2026, 12, 20), 8600)  # the same day: replaced
    assert again["expected"] == 9000 and len(balances._checks(session, primary(session).id)) == 2


def test_accounts_add_up_and_clear_stops_tracking(session):
    AccountRepository(session).resolve("Credit card")
    session.commit()
    balances.record(session, primary(session).name, date(2026, 12, 1), 20000)
    balances.record(session, "Credit card", date(2026, 12, 1), -4000)  # owed
    add(session, date(2026, 12, 3), 1500, account="Credit card")
    session.commit()
    view = balances.overview(session, TODAY)
    assert {a["account"]: a["balance"] for a in view["accounts"]} == {"Credit card": -5500, primary(session).name: 20000}
    assert view["total"] == 14500
    assert balances.clear(session, "Credit card") == 1
    assert balances.overview(session, TODAY)["total"] == 20000


def test_unknown_account_or_a_future_day_is_refused(session):
    with pytest.raises(balances.BalanceError):
        balances.record(session, "Nope", date(2026, 12, 1), 1)
    with pytest.raises(balances.BalanceError):
        balances.record(session, primary(session).name, date(2999, 1, 1), 1)


def test_a_row_of_the_same_day_counts_by_when_it_was_added(session):
    name = primary(session).name
    add(session, TODAY, 300)  # breakfast, added before the balance: the bank already has it
    balances.record(session, name, TODAY, 10000)
    session.commit()
    hours_ago = lambda n: datetime.utcnow() - timedelta(hours=n)  # noqa: E731
    session.query(Transaction).one().created_at = hours_ago(2)  # breakfast, two hours ago
    session.query(BalanceCheck).one().created_at = hours_ago(1)  # the balance, an hour ago
    session.commit()
    add(session, TODAY, 500)  # dinner, added afterwards: still comes off
    acct = primary(session).id
    assert balances.balance_on(session, acct, TODAY) == 9500
    assert balances.balance_on(session, acct, TODAY - timedelta(days=1)) == 10300  # before the breakfast


def test_balances_travel_in_the_backup_file(session):
    name = primary(session).name
    add(session, date(2026, 12, 5), 1000)
    balances.record(session, name, date(2026, 12, 1), 20000)
    session.commit()
    data = export_tenant_data(session, "test")
    assert data["balances"] == [{"account": name, "date": "2026-12-01", "balance": 20000}]
    balances.clear(session, name)
    session.commit()
    assert import_tenant_data(session, data)["balances"] == 1
    assert balances.overview(session, TODAY)["total"] == 19000

