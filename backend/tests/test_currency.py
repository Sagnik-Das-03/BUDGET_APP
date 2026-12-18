"""A profile's currency: what reads it, and that no amount ever changes."""
import pytest
from fastapi import HTTPException

from app import currency, db
from app.api import appearance, llm
from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
from app.repositories.savings_goal import SavingsGoalRepository
from app.sync import engine, reports
from app.user_registry import UserRegistry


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
    assert llm._extract_quick_add_amount(text) == amount
    assert llm._extract_quick_add_description(text) == description


@pytest.fixture()
def reg(tmp_path, monkeypatch):
    reg = UserRegistry(tmp_path / "registry.yaml")
    monkeypatch.setattr(db, "_db_path_for", lambda name: tmp_path / name)
    monkeypatch.setattr(engine, "_reports_due", set())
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
    # Its Sheet gets rewritten though no transaction changed.
    assert engine._reports_due == {"sheet-Asha-HDFC"}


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
    assert codes(reg)["Asha-HDFC"] == "INR" and not engine._reports_due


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
    tabs = reports._ReportTabs(sheets, "currency-test")
    monkeypatch.setattr(sheets, "clear_and_write", lambda *a: writes.append(a[1]))
    writes = []
    for _ in range(2):
        reports.regenerate_yearly_summary(session, tabs, "currency-test")
    assert writes == ["Yearly Summary"]
    currency.set_in(session, "USD")
    reports.regenerate_yearly_summary(session, tabs, "currency-test")
    assert writes == ["Yearly Summary"] * 2
