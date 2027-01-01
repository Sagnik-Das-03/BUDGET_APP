"""Money moved between two profiles of one account (app/money/transfers.py):
in no total, only ever marked on purpose, and undone completely."""
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.core import db
from app.dashboard import calculations as calc
from app.dashboard import recurring
from app.models import Category, SyncStatus, Transaction, TransactionType
from app.money import currency, transfers
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.security.user_registry import registry
from app.sync import profiles as profile_sync
from app.sync.reports import regenerate_config_tab
from tests.fakes import FakeGoogleSheetsService
from tests.test_share_on_wifi import PHONE, Device

TODAY = date(2026, 12, 20)
OUT, IN = TransactionType.expense, TransactionType.income


@pytest.fixture
def two(tmp_path, monkeypatch):
    """Asha with two profiles, Ravi with one, in a registry and databases of their own."""
    monkeypatch.setattr(registry, "path", tmp_path / "registry.yaml")
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    synced = []
    monkeypatch.setattr(profile_sync, "sync_soon", lambda names=(): synced.append(sorted(names)))
    registry.ensure_admin_exists()
    for account, names in (("Asha", ("Asha-HDFC", "Asha-SBI")), ("Ravi", ("Ravi",))):
        registry.add_account(account, f"{account}-pw")
        for name in names:
            db.create_empty_db(f"{name}.db")
            with db.session_for(f"{name}.db") as s:
                CategoryRepository(s).ensure_defaults()
                AccountRepository(s).ensure_default()
                s.commit()
            registry.add_user(name, f"{name}.db")
            registry.set_tenant_account(name, account)
    registry.set_active("Asha-HDFC")  # open on this computer
    yield synced
    with db._other_lock:
        for engine in db._other_engines.values():
            engine.dispose()
        db._other_engines.clear()


def two_path(monkeypatch):
    return db._db_path_for("x").parent


def add(profile, description, amount, kind=OUT, category="Shopping", day=TODAY):
    with db.session_for(f"{profile}.db") as s:
        t = TransactionRepository(s).create(date=day, description=description, amount=amount, transaction_type=kind,
                                            category=CategoryRepository(s).add(category), account=AccountRepository(s).resolve(None))
        s.commit()
        return t.transaction_id


def rows(profile, deleted=False):
    with db.session_for(f"{profile}.db") as s:
        found = s.scalars(select(Transaction).where(Transaction.deleted_at.is_not(None) if deleted else Transaction.deleted_at.is_(None)))
        return {t.description: (t.category.name, t.amount, t.transaction_type) for t in found}


def run(profile, fn, *args, **kwargs):
    with db.session_for(f"{profile}.db") as s:
        return fn(s, profile, *args, **kwargs)


def test_a_transfer_is_in_no_total(session):
    cats = CategoryRepository(session)
    transfer = cats.transfer_category()
    assert transfer.name == "Transfer" and transfer.group_id is None and not transfer.counts_as_expense
    acct = AccountRepository(session).resolve(None)
    repo = TransactionRepository(session)
    for month in (9, 10, 11, 12):  # a transfer in every month would look like a salary
        repo.create(date=date(2026, month, 1), description="From HDFC", amount=5000, transaction_type=IN, category=transfer, account=acct)
        repo.create(date=date(2026, month, 2), description="To HDFC", amount=700, transaction_type=OUT, category=transfer, account=acct)
    repo.create(date=TODAY, description="Salary", amount=1000, transaction_type=IN, category=cats.add("Income"), account=acct)
    repo.create(date=TODAY, description="Lunch", amount=200, transaction_type=OUT, category=cats.add("Food-Order"), account=acct)
    session.commit()

    t = calc.totals(session)
    assert (t["income"], t["expenses"]) == (1000, 200)
    assert (t["moved_in"], t["moved_out"]) == (20000, 2800)  # on a line of their own
    assert t["net"] == 1000 - 200 + 20000 - 2800  # but what was kept counts them
    assert calc.moved(session, date(2026, 12, 1), date(2026, 12, 31)) == {"moved_in": 5000, "moved_out": 700}
    assert all(g["total"] == 0 for g in t["groups"] if not g["counts_as_expense"])
    assert "Transfer" not in {c["category"] for c in calc.by_category(session) + calc.by_category(session, transaction_type="Income")}
    assert sum(m["income"] for m in calc.monthly_trend(session)) == 1000
    assert all(e.category != "Transfer" for e in recurring.load(session, today=TODAY))
    assert not [s for s in repo.missing_recurring_income("2027-01") if s["amount"] == 5000]
    # Only ever marked on purpose: not offered for a new row, nor remembered for one.
    assert "Transfer" not in {c.name for c in cats.choosable()}
    assert repo.category_for_description("From HDFC") is None and repo.remembered_category("To HDFC", "Expense") is None


def test_a_profile_that_lives_on_money_moved_in_shows_what_it_kept(session):
    """No income of its own, only money moved in from another profile: net
    savings and the rate are of what came in, not minus the spending and 0%."""
    cats = CategoryRepository(session)
    acct = AccountRepository(session).resolve(None)
    repo = TransactionRepository(session)
    repo.create(date=date(2026, 11, 1), description="From HDFC", amount=20000, transaction_type=IN, category=cats.transfer_category(), account=acct)
    repo.create(date=date(2026, 11, 5), description="Rent", amount=15000, transaction_type=OUT, category=cats.add("Rent"), account=acct)
    repo.create(date=date(2026, 12, 1), description="To HDFC", amount=1000, transaction_type=OUT, category=cats.transfer_category(), account=acct)
    session.commit()

    nov = calc.totals(session, date(2026, 11, 1), date(2026, 11, 30))
    assert (nov["income"], nov["moved_in"], nov["net"], nov["savings_rate"]) == (0, 20000, 5000, 0.25)
    dec = calc.totals(session, date(2026, 12, 1), date(2026, 12, 31))
    assert (dec["net"], dec["savings_rate"]) == (-1000, 0.0)  # nothing came in: no rate to give
    months = {m["period_key"]: m for m in calc.monthly_breakdown(session)}
    assert (months["2026-11"]["net"], months["2026-11"]["savings_rate"], months["2026-11"]["moved_in"]) == (5000, 0.25, 20000)
    assert (months["2026-12"]["net"], months["2026-12"]["moved_out"]) == (-1000, 1000)  # a month with only a move in it
    assert calc.kept(0, 0, 0, 0) == {"net": 0, "savings_rate": 0.0}


def test_the_category_is_built_in(session):
    cats = CategoryRepository(session)
    transfer = cats.transfer_category()
    assert cats.set_group(transfer.id, "savings") is transfer and transfer.group_id is None
    cats.set_counts_as_expense(transfer.id, True)
    assert not transfer.counts_as_expense
    # What the phone does with the Config tab: a plain category named Transfer, then the flag.
    phone = Category(name="Moved", color_hex="#000000")
    session.add(phone)
    session.flush()
    cats.set_counts_as_expense(phone.id, False)
    cats.mark_transfer(phone)
    assert phone.is_transfer and phone.group_id is None and not phone.counts_as_expense

    sheets = FakeGoogleSheetsService()
    regenerate_config_tab(session, sheets, "sheet")
    config = sheets.get_rows("sheet", "Config")
    header = next(r for r in config if r and r[0] == "Category")
    assert header[5] == "Transfer"
    assert next(r for r in config if r and r[0] == "Transfer")[5] == "True"
    assert next(r for r in config if r and r[0] == "Shopping")[5] == "False"


def test_a_category_already_named_transfer_becomes_it(tmp_path):
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    engine = create_engine("sqlite:///:memory:")
    db.Base.metadata.create_all(bind=engine)
    s = sessionmaker(bind=engine)()
    s.add(Category(name="Transfer", color_hex="#123456"))
    s.flush()
    CategoryRepository(s).ensure_defaults()
    assert [c.name for c in s.scalars(select(Category).where(Category.is_transfer.is_(True)))] == ["Transfer"]
    assert s.scalar(select(Category).where(Category.name == "Transfer")).color_hex == "#123456"
    s.close()


def test_mark_and_undo(two):
    out = add("Asha-HDFC", "To SBI", 10000, OUT, "Shopping", TODAY)
    add("Asha-HDFC", "Lunch", 10000, IN, "Income", TODAY)  # same amount, but in the same profile
    into = add("Asha-SBI", "From HDFC", 10000, IN, "Income", TODAY + timedelta(days=1))
    add("Asha-SBI", "Too late", 10000, IN, "Income", TODAY + timedelta(days=3))
    add("Ravi", "Ravi's", 10000, IN, "Income", TODAY)

    found = run("Asha-HDFC", transfers.candidates, out)
    assert [p["profile"] for p in found["profiles"]] == ["Asha-SBI"]  # never another account
    assert [m["description"] for m in found["profiles"][0]["matches"]] == ["From HDFC"]

    with pytest.raises(transfers.TransferError) as e:
        run("Asha-HDFC", transfers.mark, out, "Ravi", "anything")
    assert e.value.status == 404
    run("Asha-HDFC", transfers.mark, out, "Asha-SBI", into)
    assert rows("Asha-HDFC")["To SBI"][0] == rows("Asha-SBI")["From HDFC"][0] == "Transfer"
    assert two[-1] == ["Asha-SBI"]  # the other profile syncs; this one does by itself
    with db.session_for("Asha-HDFC.db") as s:
        assert calc.totals(s)["expenses"] == 0
        assert transfers.linked_profiles(s, [out]) == {out: "Asha-SBI"}
    with pytest.raises(transfers.TransferError) as e:
        run("Asha-HDFC", transfers.mark, out, "Asha-SBI", into)
    assert e.value.status == 409

    undo = run("Asha-SBI", transfers.unmark, into)  # from either side
    assert undo == {"other_profile": "Asha-HDFC", "other_transaction_id": out, "made": False}
    assert rows("Asha-HDFC")["To SBI"][0] == "Shopping" and rows("Asha-SBI")["From HDFC"][0] == "Income"
    with db.session_for("Asha-HDFC.db") as s:
        assert transfers.linked_profiles(s, [out]) == {}
    # Undo: the same two rows pair up again.
    run("Asha-SBI", transfers.mark, into, undo["other_profile"], undo["other_transaction_id"])
    assert rows("Asha-HDFC")["To SBI"][0] == rows("Asha-SBI")["From HDFC"][0] == "Transfer"


def test_the_missing_side_is_made_and_undone(two):
    out = add("Asha-HDFC", "To SBI", 2500, OUT, "Other")
    run("Asha-HDFC", transfers.mark, out, "Asha-SBI", create=True)
    made = rows("Asha-SBI")["Transfer from Asha-HDFC"]
    assert made == ("Transfer", 2500, IN)
    assert run("Asha-HDFC", transfers.unmark, out)["made"] is True
    assert "Transfer from Asha-HDFC" not in rows("Asha-SBI")
    assert "Transfer from Asha-HDFC" in rows("Asha-SBI", deleted=True)  # in the Trash, not gone
    assert rows("Asha-HDFC")["To SBI"][0] == "Other"
    # Undo: a side the pairing had added is added afresh.
    run("Asha-HDFC", transfers.mark, out, "Asha-SBI", create=True)
    assert rows("Asha-SBI")["Transfer from Asha-HDFC"] == ("Transfer", 2500, IN)


def test_deleting_one_side_puts_the_other_back(two):
    out = add("Asha-HDFC", "To SBI", 300)
    into = add("Asha-SBI", "From HDFC", 300, IN, "Income")
    run("Asha-HDFC", transfers.mark, out, "Asha-SBI", into)
    with db.session_for("Asha-HDFC.db") as s:
        transfers.before_delete(s, "Asha-HDFC", [out])
        TransactionRepository(s).soft_delete(out)
        s.commit()
    assert rows("Asha-SBI")["From HDFC"][0] == "Income"
    assert rows("Asha-HDFC", deleted=True)["To SBI"][0] == "Shopping"  # restored from the Trash as it was


def test_suggestions_and_no(two):
    add("Asha-HDFC", "To SBI", 4000, OUT, "Other", TODAY - timedelta(days=5))
    late = add("Asha-SBI", "From HDFC late", 4000, IN, "Income", TODAY - timedelta(days=3))
    soon = add("Asha-SBI", "From HDFC", 4000, IN, "Income", TODAY - timedelta(days=4))
    add("Asha-HDFC", "Old", 999, OUT, "Other", TODAY - timedelta(days=60))
    add("Asha-SBI", "Old in", 999, IN, "Income", TODAY - timedelta(days=60))
    add("Ravi", "Ravi's", 4000, IN, "Income", TODAY - timedelta(days=5))

    found = run("Asha-HDFC", transfers.suggestions, TODAY)
    assert [(s["transaction"]["description"], s["other_profile"], s["other"]["description"]) for s in found] == [
        ("To SBI", "Asha-SBI", "From HDFC")]  # the closest day; nothing older, nothing of Ravi's
    mine = found[0]["transaction"]["transaction_id"]
    run("Asha-HDFC", transfers.dismiss, mine, "Asha-SBI", soon)
    found = run("Asha-HDFC", transfers.suggestions, TODAY)
    assert [s["other"]["transaction_id"] for s in found] == [late]
    run("Asha-HDFC", transfers.dismiss, mine, "Asha-SBI", late)
    assert run("Asha-HDFC", transfers.suggestions, TODAY) == []
    assert run("Asha-SBI", transfers.suggestions, TODAY) == []  # a no counts from both sides


def test_another_currency_is_paired_by_hand_only(two):
    with db.session_for("Asha-SBI.db") as s:
        currency.set_in(s, "USD")
        s.commit()
    out = add("Asha-HDFC", "To the US account", 8300)
    into = add("Asha-SBI", "From India", 100, IN, "Income")
    assert run("Asha-HDFC", transfers.suggestions, TODAY) == []
    found = run("Asha-HDFC", transfers.candidates, out)["profiles"][0]
    assert not found["same_currency"] and [m["transaction_id"] for m in found["matches"]] == [into]
    with pytest.raises(transfers.TransferError) as e:
        run("Asha-HDFC", transfers.mark, out, "Asha-SBI", create=True)
    assert e.value.status == 400
    run("Asha-HDFC", transfers.mark, out, "Asha-SBI", into)
    assert rows("Asha-SBI")["From India"][0] == "Transfer"


def test_a_renamed_profile_keeps_its_transfers(two):
    out = add("Asha-HDFC", "To SBI", 50)
    into = add("Asha-SBI", "From HDFC", 50, IN, "Income")
    run("Asha-HDFC", transfers.mark, out, "Asha-SBI", into)
    registry.rename_user("Asha-SBI", "Asha-Savings")
    transfers.profile_renamed("Asha-SBI", "Asha-Savings")
    with db.session_for("Asha-HDFC.db") as s:
        assert transfers.linked_profiles(s, [out]) == {out: "Asha-Savings"}
    run("Asha-HDFC", transfers.unmark, out)
    assert rows("Asha-SBI")["From HDFC"][0] == "Income"  # the file keeps its name


def test_through_the_app(two, monkeypatch):
    from app import main
    monkeypatch.setattr(main.settings, "share_on_wifi", True)
    from app.security import account_session, one_login
    from collections import defaultdict
    monkeypatch.setattr(one_login, "_wrong_device", defaultdict(list))  # not another test's wrong tries
    monkeypatch.setattr(one_login, "_wrong_name", defaultdict(list))
    monkeypatch.setattr(account_session, "_SECRET_PATH", two_path(monkeypatch) / "secret")
    monkeypatch.setattr(account_session, "_secret", None)
    out = add("Asha-HDFC", "To SBI", 700, day=date.today())  # in "this month", whenever the tests run
    into = add("Asha-SBI", "From HDFC", 700, IN, "Income", day=date.today())
    # Another device, so every request uses Asha-HDFC's own (test) database. A
    # request as this computer would read the install's open profile instead.
    here = Device(PHONE)
    assert here.login("Asha", "Asha-pw") == 200 and here.open("Asha-HDFC") == 200
    status, found = here.call("GET", f"/api/transfers/candidates/{out}")
    assert status == 200 and found["profiles"][0]["matches"][0]["transaction_id"] == into
    assert here.call("POST", "/api/transfers", {"transaction_id": out, "other_profile": "Asha-SBI"})[0] == 400
    assert here.call("POST", "/api/transfers", {"transaction_id": out, "other_profile": "Asha-SBI",
                                                "other_transaction_id": into})[0] == 200
    listed = {t["description"]: t for t in here.call("GET", "/api/transactions")[1]}
    assert listed["To SBI"]["category"] == "Transfer" and listed["To SBI"]["transfer_profile"] == "Asha-SBI"
    edit = {k: listed["To SBI"][k] for k in ("date", "description", "amount", "transaction_type", "category", "account")}
    assert here.call("PUT", f"/api/transactions/{out}", {**edit, "category": "Shopping"})[0] == 409
    assert here.call("PUT", f"/api/transactions/{out}", {**edit, "description": "To savings"})[0] == 200
    cats = {c["name"]: c for c in here.call("GET", "/api/categories")[1]}
    assert cats["Transfer"]["is_transfer"]
    assert here.call("PUT", f"/api/categories/{cats['Transfer']['id']}", {"name": "Moved", "color_hex": "#000000"})[0] == 400
    assert here.call("DELETE", f"/api/categories/{cats['Transfer']['id']}")[0] == 400
    flows = here.call("GET", "/api/account_view")[1]["transfers"]
    assert [(f["from"], f["to"], f["total"], f["count"]) for f in flows] == [("Asha-HDFC", "Asha-SBI", 700, 1)]
    assert here.call("DELETE", f"/api/transfers/{out}")[0] == 200
    assert here.call("GET", "/api/account_view")[1]["transfers"] == []
    assert here.call("DELETE", f"/api/transfers/{out}")[0] == 404
    assert rows("Asha-SBI")["From HDFC"][0] == "Income"


def test_what_the_descriptions_say_comes_first(two):
    add("Asha-HDFC", "Dinner", 5000, OUT, "Food-Order", TODAY)  # same amount and day, nothing more
    add("Asha-SBI", "Refund", 5000, IN, "Income", TODAY)
    add("Asha-HDFC", "NEFT/882731/to sbi", 5000, OUT, "Other", TODAY - timedelta(days=1))
    add("Asha-SBI", "Credit", 5000, IN, "Income", TODAY)
    found = run("Asha-HDFC", transfers.suggestions, TODAY)
    assert [(s["transaction"]["description"], s["other"]["description"], s["why"]) for s in found] == [
        ("NEFT/882731/to sbi", "Refund", ["mentions Asha-SBI", 'says "NEFT"']),  # "asha" is in both names: no hint
        ("Dinner", "Credit", []),
    ]
    one = found[0]["transaction"]["transaction_id"]
    assert run("Asha-HDFC", transfers.candidates, one)["profiles"][0]["matches"][0]["why"] == ["mentions Asha-SBI", 'says "NEFT"']


def test_a_pair_said_yes_to_comes_first_next_time(two):
    out = add("Asha-HDFC", "Monthly move 0425", 2000, OUT, "Other", TODAY - timedelta(days=30))
    into = add("Asha-SBI", "Credit ref 77", 2000, IN, "Income", TODAY - timedelta(days=30))
    run("Asha-HDFC", transfers.mark, out, "Asha-SBI", into)
    add("Asha-HDFC", "Monthly move 0525", 2000, OUT, "Other", TODAY - timedelta(days=2))
    add("Asha-SBI", "Gift", 2000, IN, "Income", TODAY - timedelta(days=2))  # closer, but never said yes to
    add("Asha-SBI", "Credit ref 91", 2000, IN, "Income", TODAY)
    found = run("Asha-HDFC", transfers.suggestions, TODAY)
    assert [(s["other"]["description"], s["why"]) for s in found] == [("Credit ref 91", ["you said yes to this pair before"])]


def test_flows_count_each_transfer_once(two):
    for day, amount in ((1, 100), (5, 200)):
        out = add("Asha-HDFC", f"To SBI {day}", amount, OUT, "Other", TODAY - timedelta(days=day))
        run("Asha-HDFC", transfers.mark, out, "Asha-SBI", create=True)
    back = add("Asha-SBI", "Back to HDFC", 50, OUT, "Other", TODAY)
    run("Asha-SBI", transfers.mark, back, "Asha-HDFC", create=True)
    with db.session_for("Asha-HDFC.db") as s:
        assert [(f["to"], f["total"], f["count"], [i["description"] for i in f["items"]]) for f in transfers.flows(s, "Asha-HDFC")] == [
            ("Asha-SBI", 300, 2, ["To SBI 1", "To SBI 5"])]  # its money in from SBI is SBI's flow
        assert transfers.flows(s, "Asha-HDFC")[0]["months"] == {"2026-12": 300}  # the Monthly view
        assert [f["total"] for f in transfers.flows(s, "Asha-HDFC", TODAY - timedelta(days=2), TODAY)] == [100]
    with db.session_for("Asha-SBI.db") as s:
        assert [(f["to"], f["total"]) for f in transfers.flows(s, "Asha-SBI")] == [("Asha-HDFC", 50)]


def test_a_short_dashboard_tab_has_room_for_its_charts(session):
    """Transfers left a profile with one month of income and spending, so its
    Dashboard tab came out shorter than where the budget chart sits."""
    from app.repositories.budgets import BudgetRepository
    from app.sync.reports import regenerate_dashboard
    cats = CategoryRepository(session)
    TransactionRepository(session).create(date=date.today(), description="Misc", amount=5000, transaction_type=OUT,
                                          category=cats.add("Other"), account=AccountRepository(session).resolve(None))
    BudgetRepository(session).set_goal(cats.add("Other"), 4000)
    session.commit()
    sheets = FakeGoogleSheetsService()
    regenerate_dashboard(session, sheets, "sheet")  # raised like Google before
    assert sheets.row_counts[sheets.sheets["Dashboard"]] >= 49 + 18


def test_all_profiles_counts_money_moved_in_and_out(two):
    """As "Left" on the Dashboard: never income or spending, but kept or gone."""
    from app.api.account_view import account_view
    day = date.today()
    add("Asha-HDFC", "Salary", 10000, IN, "Income", day)
    add("Asha-HDFC", "Shoes", 2000, OUT, "Shopping", day)
    out = add("Asha-HDFC", "To SBI", 3000, OUT, "Other", day)
    into = add("Asha-SBI", "From HDFC", 3000, IN, "Income", day)
    add("Asha-SBI", "Groceries", 1000, OUT, "Shopping", day)
    run("Asha-HDFC", transfers.mark, out, "Asha-SBI", into)

    registry.set_tags("Asha-SBI", ["Savings"])
    view = account_view(range="all_time", account="Asha")
    cards = {p["name"]: p for p in view["profiles"]}
    assert (cards["Asha-SBI"]["tags"], cards["Asha-HDFC"]["tags"]) == (["Savings"], [])
    figures = lambda p: (p["income"], p["expenses"], p["moved_in"], p["moved_out"], p["net"], p["savings_rate"])
    assert figures(cards["Asha-HDFC"]) == (10000, 2000, 0, 3000, 5000, 0.5)
    assert figures(cards["Asha-SBI"]) == (0, 1000, 3000, 0, 2000, 0.6667)  # no income, still a share saved
    month = view["trend"]["months"].index(f"{day.year:04d}-{day.month:02d}")
    series = {s["profile"]: s for s in view["trend"]["series"]}
    assert (series["Asha-HDFC"]["net"][month], series["Asha-HDFC"]["savings_rate"][month]) == (5000, 0.5)
    assert (series["Asha-SBI"]["net"][month], series["Asha-SBI"]["savings_rate"][month]) == (2000, 0.6667)


def test_a_profile_keeps_the_colour_picked_in_settings(two, monkeypatch):
    from fastapi import HTTPException

    from app.api.account_login import _account_out
    from app.api.account_view import ColorIn, account_view, set_color
    colors = lambda: {p["name"]: p["color"] for p in account_view(range="all_time", account="Asha")["profiles"]}
    assert colors() == {"Asha-HDFC": None, "Asha-SBI": None}  # automatic
    registry.set_color("Asha-SBI", None)
    assert set_color(ColorIn(profile="Asha-HDFC", color="#12ab9f"), account="Asha")["color"] == "#12AB9F"
    assert colors() == {"Asha-HDFC": "#12AB9F", "Asha-SBI": None}
    assert {t.username: t.color for t in _account_out("Asha").tenants}["Asha-HDFC"] == "#12AB9F"  # Settings reads it

    set_color(ColorIn(profile="Asha-HDFC", color=None), account="Asha")
    assert colors()["Asha-HDFC"] is None
    with pytest.raises(HTTPException):  # another account's profile
        set_color(ColorIn(profile="Ravi", color="#000000"), account="Asha")
    with pytest.raises(Exception):  # not a colour
        ColorIn(profile="Asha-SBI", color="red")


def test_an_imported_old_statement_gets_its_transfers_suggested(two):
    """Suggestions only looked at the last weeks: a statement of last year
    imported today had none. Among the rows just imported, every date counts."""
    old = TODAY - timedelta(days=300)
    imported = [add("Asha-HDFC", f"NEFT to SBI {i}", 1000 + i, OUT, "Shopping", old + timedelta(days=i * 20)) for i in range(12)]
    for i in range(12):
        add("Asha-SBI", f"From HDFC {i}", 1000 + i, IN, "Income", old + timedelta(days=i * 20 + 1))
    add("Asha-HDFC", "Not imported now", 5000, OUT, "Shopping", old)
    add("Asha-SBI", "Its match", 5000, IN, "Income", old)

    assert run("Asha-HDFC", transfers.suggestions, TODAY) == []  # too old for the usual list
    found = run("Asha-HDFC", transfers.suggestions, among=imported)
    assert len(found) == 12  # all of them, not the usual first ten
    assert {s["transaction"]["transaction_id"] for s in found} == set(imported)
    assert all(s["other_profile"] == "Asha-SBI" for s in found)

    pair = next(s["other"]["transaction_id"] for s in found if s["transaction"]["transaction_id"] == imported[0])
    run("Asha-HDFC", transfers.mark, imported[0], "Asha-SBI", pair)
    assert len(run("Asha-HDFC", transfers.suggestions, among=imported)) == 11  # a transfer already isn't asked again


def test_money_set_aside_before_it_was_a_transfer_still_counts_as_saved(two):
    """Marking the monthly money sent to another profile a transfer emptied the
    Savings tile: it was Savings before. Spending marked a transfer stays out."""
    saved = add("Asha-HDFC", "To SBI savings", 3000, OUT, "Savings", TODAY)
    spent = add("Asha-HDFC", "To SBI shopping", 400, OUT, "Shopping", TODAY)
    add("Asha-HDFC", "Salary", 10000, IN, "Income", TODAY)

    def left(s):  # what the Dashboard says is left (OverviewCard): each amount taken off once
        t = calc.totals(s)
        return t["income"] - t["expenses"] - sum(g["total"] for g in t["groups"] if not g["counts_as_expense"]) \
            + t["moved_in"] - t["moved_out"]
    with db.session_for("Asha-HDFC.db") as s:
        assert left(s) == 6600
    for out, desc in ((saved, "From HDFC savings"), (spent, "From HDFC shopping")):
        into = add("Asha-SBI", desc, 3000 if out == saved else 400, IN, "Income", TODAY)
        run("Asha-HDFC", transfers.mark, out, "Asha-SBI", into)

    with db.session_for("Asha-HDFC.db") as s:
        t = calc.totals(s)
        assert (t["income"], t["expenses"], t["net"]) == (10000, 0, 9600)  # the 400 moved out left
        # In Savings, so not in Moved out as well: each amount once in what's left.
        assert t["cash_savings"] == 3000 and t["moved_out"] == 400
        assert calc.moved_by_month(s)["2026-12"]["moved_out"] == 400
        assert left(s) == 6600  # marking them transfers moves money between lines, never changes what's left
        assert {c["category"]: c["total"] for c in calc.by_category(s)} == {"Savings": 3000}
        assert [(m["period_key"], m["cash_savings"]) for m in calc.monthly_breakdown(s)] == [("2026-12", 3000)]
    with db.session_for("Asha-SBI.db") as s:  # the side money came in on: income stays out
        assert calc.totals(s)["income"] == 0
    # Undone, it is plain Savings again, counted once.
    run("Asha-HDFC", transfers.unmark, saved)
    with db.session_for("Asha-HDFC.db") as s:
        assert calc.totals(s)["cash_savings"] == 3000


def test_a_renamed_category_keeps_what_its_transfers_count_as(two):
    """Transfers remember the category they came from by name: renaming it
    mustn't move them out of savings, nor bring the old name back on undo."""
    saved = add("Asha-HDFC", "To SBI savings", 3000, OUT, "Savings", TODAY)
    into = add("Asha-SBI", "From HDFC savings", 3000, IN, "Income", TODAY)
    run("Asha-HDFC", transfers.mark, saved, "Asha-SBI", into)
    with db.session_for("Asha-HDFC.db") as s:
        cats = CategoryRepository(s)
        cats.rename(cats.add("Savings").id, "Emergency fund")
        s.commit()
        t = calc.totals(s)
        assert t["cash_savings"] == 3000 and t["moved_out"] == 0
    run("Asha-HDFC", transfers.unmark, saved)
    assert rows("Asha-HDFC")["To SBI savings"][0] == "Emergency fund"
    with db.session_for("Asha-HDFC.db") as s:
        assert s.scalar(select(Category).where(Category.name == "Savings")) is None


def test_a_transfer_that_fails_to_save_leaves_neither_side_marked(two, monkeypatch):
    out = add("Asha-HDFC", "To SBI", 500, OUT, "Shopping", TODAY)
    into = add("Asha-SBI", "From HDFC", 500, IN, "Income", TODAY)
    with db.session_for("Asha-HDFC.db") as s:
        def locked():
            raise RuntimeError("database is locked")
        monkeypatch.setattr(s, "commit", locked)
        with pytest.raises(RuntimeError):
            transfers.mark(s, "Asha-HDFC", out, "Asha-SBI", into)
    assert rows("Asha-HDFC")["To SBI"][0] == "Shopping" and rows("Asha-SBI")["From HDFC"][0] == "Income"
    with db.session_for("Asha-SBI.db") as s:
        assert transfers.linked_profiles(s, [into]) == {}


def side(profile, transaction_id):
    with db.session_for(f"{profile}.db") as s:
        t = TransactionRepository(s).get_by_transaction_id(transaction_id)
        return t.date, t.amount, t.description, t.category.name, t.sync_status.value


def test_a_new_date_or_amount_follows_to_the_other_side(two, monkeypatch):
    from app.security import account_session, one_login
    from collections import defaultdict
    monkeypatch.setattr(one_login, "_wrong_device", defaultdict(list))
    monkeypatch.setattr(one_login, "_wrong_name", defaultdict(list))
    monkeypatch.setattr(account_session, "_SECRET_PATH", two_path(monkeypatch) / "secret")
    monkeypatch.setattr(account_session, "_secret", None)
    day = date.today() - timedelta(days=10)
    out = add("Asha-HDFC", "NEFT to SBI", 700, day=day)
    into = add("Asha-SBI", "NEFT from HDFC", 700, IN, "Income", day=day + timedelta(days=1))  # booked a day later
    here = Device(PHONE)
    assert here.login("Asha", "Asha-pw") == 200 and here.open("Asha-HDFC") == 200
    assert here.call("POST", "/api/transfers", {"transaction_id": out, "other_profile": "Asha-SBI",
                                                "other_transaction_id": into})[0] == 200
    with db.session_for("Asha-SBI.db") as s:  # as if the SBI side had been synced already
        TransactionRepository(s).get_by_transaction_id(into).sync_status = SyncStatus.synced
        s.commit()
    listed = {t["description"]: t for t in here.call("GET", "/api/transactions")[1]}
    edit = {k: listed["NEFT to SBI"][k] for k in ("date", "description", "amount", "transaction_type", "category", "account")}

    moved = (day + timedelta(days=3)).isoformat()
    status, got = here.call("PUT", f"/api/transactions/{out}", {**edit, "date": moved, "amount": 750, "description": "Rent pot"})
    assert status == 200 and got["transfer_profile"] == "Asha-SBI"
    assert side("Asha-HDFC", out)[:3] == (day + timedelta(days=3), 750, "Rent pot")
    # The SBI side moves by the same 3 days, still a day after, and takes the
    # amount; its own bank's words stay, and it goes to its Sheet again.
    assert side("Asha-SBI", into) == (day + timedelta(days=4), 750, "NEFT from HDFC", "Transfer", "pending")
    assert ["Asha-SBI"] in two

    # A description or notes alone stays on its own side.
    two.clear()
    assert here.call("PUT", f"/api/transactions/{out}", {**edit, "date": moved, "amount": 750, "description": "Rent"})[0] == 200
    assert side("Asha-SBI", into)[:3] == (day + timedelta(days=4), 750, "NEFT from HDFC") and two == []
    # Category and type still need "Not a transfer" first.
    assert here.call("PUT", f"/api/transactions/{out}", {**edit, "date": moved, "amount": 750, "category": "Shopping"})[0] == 409
    assert here.call("PUT", f"/api/transactions/{out}", {**edit, "date": moved, "amount": 750, "transaction_type": "Income"})[0] == 409

    # From the other side it follows back the same way.
    here.open("Asha-SBI")
    listed = {t["description"]: t for t in here.call("GET", "/api/transactions")[1]}
    back = {k: listed["NEFT from HDFC"][k] for k in ("date", "description", "amount", "transaction_type", "category", "account")}
    assert here.call("PUT", f"/api/transactions/{into}", {**back, "amount": 720})[0] == 200
    assert side("Asha-HDFC", out)[:2] == (day + timedelta(days=3), 720)


def test_the_other_side_is_put_back_when_this_side_fails_to_save(two):
    out = add("Asha-HDFC", "To SBI", 500, day=TODAY)
    into = add("Asha-SBI", "From HDFC", 500, IN, "Income", day=TODAY)
    run("Asha-HDFC", transfers.mark, out, "Asha-SBI", into)
    with db.session_for("Asha-HDFC.db") as s:
        link = transfers.link_of(s, out)
        was = transfers.follow("Asha-HDFC", link, 2, 900)
        assert side("Asha-SBI", into)[:2] == (TODAY + timedelta(days=2), 900)
        transfers.put_back("Asha-HDFC", link, was)
    assert side("Asha-SBI", into)[:2] == (TODAY, 500)
    with db.session_for("Asha-HDFC.db") as s:  # nothing to follow: no change, or the other side gone
        assert transfers.follow("Asha-HDFC", transfers.link_of(s, out), 0, None) is None
