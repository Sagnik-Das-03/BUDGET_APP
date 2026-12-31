"""The database adds the Dashboard's figures up. Here they are added up by hand
instead, from the transactions one by one."""
import random
from datetime import date

import pytest

from app.dashboard import calculations as calc, insights
from app.dashboard import days, recurring
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository

YEAR = (date(2025, 1, 1), date(2025, 12, 31))


@pytest.fixture()
def rows(session):
    """Three years of it, with a deleted one that must never count."""
    r, repo = random.Random(7), TransactionRepository(session)
    categories, account = CategoryRepository(session), AccountRepository(session).get_or_create("Primary")
    names = ["Food-Order", "RENT", "Shopping", "SIP", "Savings", "Transport"]
    out = []
    for i in range(600):
        income = i % 25 == 0
        name = "Income" if income else r.choice(names)
        out.append(repo.create(
            date=date(r.randint(2023, 2025), r.randint(1, 12), r.randint(1, 28)), description=f"Row {i}", amount=r.randint(100, 999999) / 100,
            transaction_type=TransactionType.income if income else TransactionType.expense, category=categories.get_by_name(name), account=account))
    repo.soft_delete(out.pop().transaction_id)
    session.commit()
    return out


def within(rows, span):
    return [t for t in rows if span[0] <= t.date <= span[1]]


def spending(rows):
    return [t for t in rows if t.transaction_type == TransactionType.expense and t.category.counts_as_expense]


@pytest.mark.parametrize("span", [(None, None), YEAR])
def test_totals_and_categories(session, rows, span):
    rows = within(rows, span) if span[0] else rows
    t = calc.totals(session, *span)
    assert t["income"] == pytest.approx(sum(x.amount for x in rows if x.transaction_type == TransactionType.income))
    assert t["expenses"] == pytest.approx(sum(x.amount for x in spending(rows)))
    for c in calc.by_category(session, *span):
        assert c["total"] == pytest.approx(sum(x.amount for x in rows if x.category.name == c["category"]))


def test_each_month_week_and_year(session, rows):
    for m in calc.monthly_breakdown(session):
        inside = [t for t in rows if t.date.strftime("%Y-%m") == m["period_key"]]
        assert m["expenses"] == pytest.approx(sum(t.amount for t in spending(inside)))
        assert m["sip"] == pytest.approx(sum(t.amount for t in inside if t.category.name == "SIP"))
    for w in calc.weekly_trend(session, limit=None):
        assert w["expenses"] == pytest.approx(sum(t.amount for t in spending(rows) if "{}-W{:02d}".format(*t.date.isocalendar()) == w["week_key"]))
    assert [y["year"] for y in calc.yearly_trend(session)] == ["2023", "2024", "2025"]


def test_highlights_and_concentration(session, rows):
    inside = within(rows, YEAR)
    assert calc.highlights(session, *YEAR)["transaction_count"] == len(inside)
    c = insights.spend_concentration(session, *YEAR)
    amounts = sorted((t.amount for t in spending(inside)), reverse=True)
    assert (c["top_sum"], c["transaction_count"]) == (pytest.approx(sum(amounts[:3])), len(amounts))


def test_only_the_largest_of_each_category(session, rows):
    everything, short = calc.category_drilldown(session), calc.category_drilldown(session, top=4)
    for a, b in zip(everything, short, strict=True):
        assert a["count"] == b["count"] == len(a["children"]) > len(b["children"])
        assert b["children"] == a["children"][:4] and a["value"] == b["value"] == pytest.approx(sum(c["value"] for c in a["children"]))


def test_bills_look_back_no_further_than_they_need(session):
    category, account = CategoryRepository(session).get_by_name("RENT"), AccountRepository(session).get_or_create("Primary")
    for year in range(2020, 2027):
        for month in range(1, 13):
            TransactionRepository(session).create(date=date(year, month, 3), description="Rent", amount=900, category=category, account=account,
                                                  transaction_type=TransactionType.expense)
    session.commit()
    today = date(2026, 12, 10)
    assert len(recurring.load(session, today=today)) == 7
    old = days.by_day(session, 2021, today=today)
    assert (len(old["days"]), sum(d["bills"] for d in old["days"]), old["first"]) == (13, 13 * 900, date(2020, 1, 3))
