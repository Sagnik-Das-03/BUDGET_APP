"""Net worth: bank balances, plus what was put into investments, less what's owed."""
from datetime import date, timedelta

import pytest

from app.models import TransactionType
from app.money import balances, networth
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

TODAY = date(2026, 12, 23)


def add(session, day, amount, kind=TransactionType.expense, category="Food-Order"):
    TransactionRepository(session).create(
        date=day, description=category, amount=amount, transaction_type=kind,
        category=CategoryRepository(session).add(category), account=AccountRepository(session).resolve(None))
    session.commit()


def bank(session, day, amount):
    balances.record(session, AccountRepository(session).resolve(None).name, day, amount)
    session.commit()


def test_no_net_worth_without_a_tracked_bank_account(session):
    add(session, date(2026, 12, 5), 5000, category="SIP")
    networth.save(session, "Car loan", date(2026, 12, 1), 100000, None)
    session.commit()
    assert networth.worth_on(session, TODAY) is None  # it records only part of its money


def test_bank_plus_what_was_put_in_less_what_is_owed(session):
    add(session, date(2026, 11, 1), 50000, TransactionType.income, "Income")
    add(session, date(2026, 12, 10), 5000, category="SIP")  # left the bank, still yours
    bank(session, date(2026, 12, 1), 60000)
    networth.save(session, "Credit card", date(2026, 12, 15), 8000, None)
    session.commit()
    worth = networth.worth_on(session, TODAY)
    assert worth == {"total": 55000 + 5000 - 8000, "bank": 55000, "invested": 5000, "owed": 8000}
    # A SIP moves money from the bank into investments: net worth stays the same.
    add(session, date(2026, 12, 20), 2000, category="SIP")
    assert networth.worth_on(session, TODAY)["total"] == worth["total"]


def test_emi_rows_pay_a_loan_down_between_amounts_typed_in(session):
    bank(session, date(2026, 10, 1), 200000)
    networth.save(session, "Home loan", date(2026, 11, 1), 500000, "EMI")
    session.commit()
    add(session, date(2026, 10, 5), 20000, category="EMI")
    add(session, date(2026, 11, 5), 20000, category="EMI")
    add(session, date(2026, 12, 5), 20000, category="EMI")
    debt = session.scalar(networth.select(networth.Debt))
    assert networth.owed_on(session, debt, TODAY) == 460000  # two EMIs after 1 Nov
    assert networth.owed_on(session, debt, date(2026, 10, 31)) == 500000  # nothing paid in between
    assert networth.owed_on(session, debt, date(2026, 10, 1)) == 520000  # the October EMI added back
    networth.save(session, "Home loan", date(2026, 12, 10), 455000, "EMI")  # the lender's figure wins
    session.commit()
    assert networth.owed_on(session, debt, TODAY) == 455000


def test_what_is_owed_never_goes_below_zero(session):
    bank(session, date(2026, 12, 1), 1000)
    networth.save(session, "Card", date(2026, 12, 1), 3000, "Card bill")
    session.commit()
    add(session, date(2026, 12, 10), 5000, category="Card bill")  # paid more than was owed then
    assert networth.debts(session, TODAY)[0]["owed"] == 0


def test_amounts_are_checked_and_a_debt_can_go(session):
    with pytest.raises(networth.DebtError, match="hasn't happened"):
        networth.save(session, "Loan", date.today() + timedelta(days=1), 100, None)
    with pytest.raises(networth.DebtError, match="below zero"):
        networth.save(session, "Loan", date(2026, 12, 1), -1, None)
    networth.save(session, "Loan", date(2026, 12, 1), 100, None)
    session.commit()
    networth.remove(session, "Loan")
    session.commit()
    assert networth.debts(session) == []
    with pytest.raises(networth.DebtError, match="No loan"):
        networth.remove(session, "Loan")


def test_each_month_end_for_the_chart(session):
    add(session, date(2026, 10, 3), 4000, category="SIP")
    bank(session, date(2026, 10, 1), 10000)
    assert networth.on_months(session, ["2026-09", "2026-10", "2026-11", "2026-12", "2027-01"], TODAY) == [
        None,  # before the profile's first row: nothing to say
        10000.0, 10000.0, 10000.0,  # after the SIP: 6,000 in the bank + 4,000 put in
        None]  # a month that hasn't come


def test_debts_travel_with_a_profile_export(session):
    from app.imports.export_import import export_tenant_data, import_tenant_data
    networth.save(session, "Home loan", date(2026, 11, 1), 500000, "EMI")
    networth.save(session, "Home loan", date(2026, 12, 1), 480000, "EMI")
    session.commit()
    data = export_tenant_data(session, "test")
    assert [d["owed"] for d in data["debts"]] == [500000, 480000]
    networth.remove(session, "Home loan")
    session.commit()
    assert import_tenant_data(session, data)["debts"] == 2
    assert networth.debts(session, TODAY)[0] == {"name": "Home loan", "category": "EMI", "owed": 480000,
                                                  "checked": {"date": "2026-12-01", "owed": 480000}}
