"""Months before the current one are merged into one tab per year."""
from datetime import date

import pytest

from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.sync import periods, reports
from app.sync.engine import run_sync_cycle


@pytest.fixture()
def book(session, sheets, monkeypatch):
    """Two years of rent and salary, synced while every month still had its own tab."""
    class Book:
        def separate_from(self, month):
            monkeypatch.setattr(periods, "first_separate_month", lambda: month)

        def add(self, year, month, description="Rent", amount=900.0):
            income = description == "Salary"
            TransactionRepository(session).create(
                date=date(year, month, 3), description=description, amount=amount,
                transaction_type=TransactionType.income if income else TransactionType.expense,
                category=CategoryRepository(session).get_by_name("Income" if income else "RENT"),
                account=AccountRepository(session).get_or_create("Primary"))
            session.commit()

        def sync(self):
            """The report tabs it wrote."""
            real, seen = sheets.clear_and_write, []
            sheets.clear_and_write = lambda sid, tab, rows: (seen.append(tab), real(sid, tab, rows))
            try:
                self.summary = run_sync_cycle(session, sheets, "s")
            finally:
                sheets.clear_and_write = real
            return [t for t in seen if t != "Transactions"]

        def dated(self):
            return [t for t in sheets.sheets if t[:2] == "20"]

    b = Book()
    b.separate_from("2000-01")
    for year in (2025, 2026):
        for month in range(1, 13):
            b.add(year, month)
            b.add(year, month, "Salary", 3000.0)
    b.sync()
    assert len(b.dated()) == 24
    return b


def test_only_the_current_month_is_separate(monkeypatch):
    class Today(date):
        @classmethod
        def today(cls):
            return cls(2027, 1, 5)
    monkeypatch.setattr(periods, "date_type", Today)
    assert periods.first_separate_month() == "2027-01"


def test_older_months_become_one_tab_per_year(book, sheets):
    book.separate_from("2026-10")
    book.sync()
    assert not book.summary["errors"]
    assert book.dated() == ["2026-12", "2026-11", "2026-10", "2026", "2025"]
    whole, part = sheets.values["2025"], sheets.values["2026"]
    assert (whole[0], part[0]) == (["2025"], ["2026, January to September"])
    assert ["January", 3000.0, 900.0, 0.0, 0.0, 2100.0, 0.7] in whole
    assert ["Total", 36000.0, 10800.0, 0.0, 0.0, 25200.0, 0.7] in whole
    assert ["RENT", *[900.0] * 9, 8100.0] in part
    assert len([r for r in whole if r[1:2] == ["Rent"]]) == 12 and len([r for r in part if r[1:2] == ["Rent"]]) == 9


def test_a_new_year_completes_the_last_one(book, sheets):
    book.separate_from("2026-12")
    book.sync()
    assert book.dated() == ["2026-12", "2026", "2025"]
    book.add(2027, 1)
    book.separate_from("2027-01")
    book.sync()
    assert not book.summary["errors"] and book.dated() == ["2027-01", "2026", "2025"]
    assert sheets.values["2026"][0] == ["2026"]


def test_the_next_month_moves_one_more(book):
    book.separate_from("2026-10")
    book.sync()
    book.separate_from("2026-11")
    assert book.sync() == ["2026"]
    assert book.dated() == ["2026-12", "2026-11", "2026", "2025"]


def test_only_the_year_of_an_old_change_is_written_again(book):
    book.separate_from("2026-10")
    book.sync()
    book.add(2025, 4, "Deposit", 50.0)
    assert {"2025"} == {t for t in book.sync() if t[:2] == "20"}
    assert book.sync() == []


def test_what_is_written_is_known_after_a_restart(book, session):
    """Nothing is kept in memory, so a second cycle is as good as a restart."""
    assert not hasattr(reports, "_written")
    book.add(2026, 12, "Tea", 5.0)
    assert {t for t in book.sync() if t[:2] == "20"} == {"2026-12"}


def test_months_stay_when_the_year_was_not_written_completely(book, sheets, monkeypatch):
    book.separate_from("2026-10")
    real = sheets.clear_and_write
    monkeypatch.setattr(sheets, "clear_and_write", lambda sid, tab, rows: real(sid, tab, rows[:9] if tab == "2025" else rows))
    book.sync()
    assert "2025 is missing rows" in book.summary["errors"][0]
    assert {f"2025-{m:02d}" for m in range(1, 13)} <= set(book.dated())
    monkeypatch.setattr(sheets, "clear_and_write", real)
    book.sync()
    assert not book.summary["errors"] and book.dated() == ["2026-12", "2026-11", "2026-10", "2026", "2025"]


def test_someones_own_tabs_are_left_alone(book, sheets):
    sheets.create_sheet("s", "2025")
    sheets.values["2025"] = [["Holiday plans"], ["Goa"]]
    sheets.values["2026-04"] = [["My notes"], ["keep"]]
    book.separate_from("2026-10")
    book.sync()
    assert not book.summary["errors"] and book.summary["reports"]["years_not_merged"] == ["2025"]
    assert sheets.values["2025"] == [["Holiday plans"], ["Goa"]]
    assert sheets.values["2026-04"] == [["My notes"], ["keep"]]
    assert {f"2025-{m:02d}" for m in range(1, 13)} <= set(book.dated())
    assert "2026" in book.dated() and "2026-05" not in book.dated()


def test_a_tab_has_no_more_cells_than_it_needs(book, sheets, monkeypatch):
    sizes, real = {}, sheets.batch_format

    def batch(sid, requests):
        for r in requests:
            grid = r.get("updateSheetProperties", {}).get("properties", {}).get("gridProperties", {})
            if "rowCount" in grid:
                sizes[r["updateSheetProperties"]["properties"]["sheetId"]] = (grid["rowCount"], grid["columnCount"])
        real(sid, requests)
    monkeypatch.setattr(sheets, "batch_format", batch)
    book.separate_from("2026-10")
    book.sync()
    assert sizes[sheets.sheets["2025"]] == (len(sheets.values["2025"]) + 5, 16)
