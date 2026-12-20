"""A profile's currency: what reads it, and that no amount ever changes."""
from datetime import date

import pytest
from fastapi import HTTPException

from app.core import db
from app.money import currency
from app.api import appearance, llm
from app.llm import quick_add
from app.repositories.accounts import AccountRepository
from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
from app.repositories.categories import CategoryRepository
from app.repositories.savings_goal import SavingsGoalRepository
from app.sync import engine, reports
from app.security.user_registry import UserRegistry


@pytest.mark.parametrize("written", [
    "2,000.50", "₹2,000.50", "Rs. 2,000.50", "INR 2000.50", "$2,000.50", "A$2,000.50", "CN¥2,000.50", "AED 2,000.50", "chf 2000.50",
])
def test_every_currency_is_read_back(written):
    assert currency.parse_amount(written) == 2000.5


def test_what_is_not_an_amount_is_refused():
    assert [currency.parse_amount(v) for v in ("", "$", "abc", "XYZ 5")] == [None] * 4


@pytest.mark.parametrize("text, amount, description", [
    ("Zomato 250 today", 250, "Zomato"), ("lunch $12.50", 12.5, "lunch"), ("taxi AED 400 yesterday", 400, "taxi"),
    ("coffee rs. 180", 180, "coffee"), ("cars 900 on 12th", 900, "cars"),
])
def test_quick_add_understands_them(text, amount, description):
    rest, found = quick_add.read_amount(quick_add.read_day(text, date(2026, 12, 19))[0])
    assert (found, quick_add._tidy(rest)) == (amount, description)


@pytest.fixture()
def reg(tmp_path, monkeypatch):
    reg = UserRegistry(tmp_path / "registry.yaml")
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    monkeypatch.setattr(currency, "registry", reg)
    for account in ("Asha", "Ravi"):
        reg.add_account(account, "pw")
    for name, account in (("Asha-HDFC", "Asha"), ("Asha-SBI", "Asha"), ("Ravi", "Ravi"), ("Solo", None)):
        db.create_empty_db(f"{name}.db")
        with db.session_for(f"{name}.db") as s:
            AppSettingRepository(s).set(SPREADSHEET_ID_KEY, f"sheet-{name}")
            s.commit()
        reg.add_user(name, f"{name}.db")
        if account:
            reg.set_tenant_account(name, account)
    return reg


def codes(reg) -> dict:
    out = {}
    for u in reg.list_users():
        with db.session_for(u["db_file"]) as s:
            out[u["username"]] = currency.get(s).code
    return out


def choose(reg, active, code):
    reg.set_active(active)
    with db.session_for(reg.get_db_file(active)) as s:
        return appearance.set_currency(appearance.CurrencyIn(code=code), s)


def test_a_choice_is_for_one_profile(reg):
    assert set(codes(reg).values()) == {"INR"}
    shown = choose(reg, "Asha-HDFC", "USD")
    assert (shown["code"], shown["symbol"], shown["grouping"]) == ("USD", "$", "en-US")
    assert codes(reg) == {"Asha-HDFC": "USD", "Asha-SBI": "INR", "Ravi": "INR", "Solo": "INR"}


def test_a_new_profile_starts_with_what_the_others_use(reg):
    assert currency.for_new_profile("Nobody").code == "INR"
    choose(reg, "Asha-HDFC", "USD")
    assert currency.for_new_profile("Asha").code == "INR"  # they disagree
    choose(reg, "Asha-SBI", "USD")
    assert currency.for_new_profile("Asha").code == "USD"


def test_an_unknown_currency_changes_nothing(reg):
    with pytest.raises(HTTPException) as refused:
        choose(reg, "Asha-HDFC", "XYZ")
    assert refused.value.status_code == 400
    assert codes(reg)["Asha-HDFC"] == "INR"


def test_the_sheet_shows_it_and_keeps_the_numbers(session, sheets, monkeypatch):
    written = []
    monkeypatch.setattr(sheets, "batch_format", lambda spreadsheet_id, requests: written.extend(requests))
    SavingsGoalRepository(session).set_goal(2000.0, None)

    def patterns():
        written.clear()
        reports.regenerate_config_tab(session, sheets, "s")
        return {r["repeatCell"]["cell"]["userEnteredFormat"]["numberFormat"]["pattern"]
                for r in written if "numberFormat" in r.get("repeatCell", {}).get("cell", {}).get("userEnteredFormat", {})}

    assert patterns() == {"₹#,##0.00"}
    currency.set_in(session, "AUD")
    assert patterns() == {'"A$"#,##0.00'}
    rows = sheets.values["Config"]
    assert ["Currency", "AUD"] in rows and ["", 2000.0] in rows


def test_a_tab_is_rewritten_when_only_the_currency_changed(session, sheets, monkeypatch):
    tabs = reports._ReportTabs(sheets, "currency-test", session)
    monkeypatch.setattr(sheets, "clear_and_write", lambda *a: writes.append(a[1]))
    writes = []
    for _ in range(2):
        reports.regenerate_yearly_summary(session, tabs, "currency-test")
    assert writes == ["Yearly Summary"]
    currency.set_in(session, "USD")
    reports.regenerate_yearly_summary(session, tabs, "currency-test")
    assert writes == ["Yearly Summary"] * 2


@pytest.fixture()
def rewrites(reg, sheets, monkeypatch):
    """Syncs Asha-HDFC, each time from its database alone as after a restart;
    returns how many times the report tabs were written so far."""
    rounds = []
    during = []

    def regenerate(*args, **kwargs):
        rounds.append(1)
        return during.pop()() if during else {}

    monkeypatch.setattr(engine.reports_mod, "regenerate_all", regenerate)

    def sync(meanwhile=None):
        if meanwhile:
            during.append(meanwhile)
        with db.session_for("Asha-HDFC.db") as s:
            CategoryRepository(s).ensure_defaults()
            AccountRepository(s).ensure_default()
            engine.run_sync_cycle(s, sheets, "sheet-Asha-HDFC")
        return len(rounds)

    return sync


def test_a_change_rewrites_the_tabs_once(reg, rewrites):
    assert [rewrites(), rewrites()] == [1, 1]
    choose(reg, "Asha-HDFC", "USD")
    assert [rewrites(), rewrites()] == [2, 2]


def test_a_change_during_a_sync_is_not_lost(reg, rewrites):
    def chosen_meanwhile():
        choose(reg, "Asha-HDFC", "USD")
        return {}

    assert [rewrites(chosen_meanwhile), rewrites(), rewrites()] == [1, 2, 2]


def test_tabs_cut_off_by_closing_the_app_are_finished_next_time(reg, rewrites):
    def closed():
        raise KeyboardInterrupt

    rewrites()
    choose(reg, "Asha-HDFC", "USD")
    with pytest.raises(KeyboardInterrupt):
        rewrites(closed)
    choose(reg, "Asha-HDFC", "INR")  # back to what the tabs said before the cut
    assert [rewrites(), rewrites()] == [3, 3]
