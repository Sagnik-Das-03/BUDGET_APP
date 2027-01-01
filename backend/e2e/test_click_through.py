"""The app as a person uses it, in Chrome: every page opens, a transaction
is added, changed and deleted, and logging in works. On a throwaway copy with
made-up data in the demo account only (conftest.py)."""
import re

import pytest
from playwright.sync_api import expect

from e2e.conftest import shots



@pytest.mark.parametrize("name", [n for n in shots.PAGES if shots.PAGES[n][1] == shots.PROFILE])
def test_every_page_opens_without_errors(tab, name):
    page = tab.open(shots.PAGES[name][0])
    expect(page.get_by_role("heading", level=1).first).to_be_visible()
    expect(page.get_by_text("Something went wrong")).to_have_count(0)


def test_the_admin_page_opens_for_the_admin(tab, app):
    reply = tab.context.request.post(f"{tab.base}/api/users/{shots.ADMIN}/activate", data={"password": app["admin_password"]})
    assert reply.ok, reply.text()
    page = tab.open("/admin")
    expect(page.get_by_role("heading", level=1).first).to_be_visible()


def _search(page, text):
    page.get_by_role("searchbox", name="Search transactions").fill(text)
    page.wait_for_load_state("networkidle")


def test_a_transaction_is_added_changed_and_deleted(tab):
    page = tab.open("/transactions")
    page.get_by_role("button", name="Add", exact=True).click()
    page.get_by_role("textbox", name="Description").fill("Clicked-in chai")
    page.get_by_role("spinbutton", name="Amount").fill("42")
    page.get_by_role("combobox", name="Category").click()
    page.get_by_role("option", name="Food-Order").click()
    page.get_by_role("button", name="Save 1 transaction").click()

    _search(page, "Clicked-in chai")
    row = page.get_by_role("row", name=re.compile("Clicked-in chai"))
    expect(row).to_have_count(1)
    expect(row).to_contain_text("₹42")
    expect(row).to_contain_text("Food-Order")

    row.get_by_role("button", name="Edit Clicked-in chai").click()
    page.get_by_role("spinbutton", name="Amount").fill("55")
    page.get_by_role("button", name="Save", exact=True).click()
    expect(page.get_by_role("row", name=re.compile("Clicked-in chai"))).to_contain_text("₹55")

    page.get_by_role("row", name=re.compile("Clicked-in chai")).get_by_role("button", name="More for Clicked-in chai").click()
    page.get_by_role("menuitem", name="Delete").click()
    expect(page.get_by_role("row", name=re.compile("Clicked-in chai"))).to_have_count(0)
    trash = tab.open("/trash")
    expect(trash.get_by_text("Clicked-in chai")).to_be_visible()


def test_search_keeps_only_what_matches(tab):
    page = tab.open("/transactions")
    rows = page.get_by_role("row", name=re.compile(r"^Select (?!all)"))
    expect(rows.filter(has_not_text="Blinkit").first).to_be_visible()  # others, before searching
    _search(page, "Blinkit")
    expect(rows.filter(has_not_text="Blinkit")).to_have_count(0)  # the search waits a moment before it asks
    expect(rows.first).to_contain_text("Blinkit")


def test_logging_in_with_the_password(new_tab, app):
    page = new_tab.open("/")
    expect(page).to_have_url(re.compile("/login$"))
    page.get_by_role("button", name=shots.ACCOUNT, exact=True).click()
    page.get_by_label("Password").fill(app["password"])
    page.keyboard.press("Enter")
    expect(page).not_to_have_url(re.compile("/login$"))
    page.wait_for_load_state("networkidle")
    # Before logging in, the app asks and is told "not logged in" (401/403): expected.
    unexpected = [e for e in new_tab.errors if not re.search(r"status of 40[13]", e)]
    assert not unexpected, unexpected


def test_a_wrong_password_is_refused(new_tab):
    page = new_tab.open("/")
    page.get_by_role("button", name=shots.ACCOUNT, exact=True).click()
    page.get_by_label("Password").fill("not the password")
    page.keyboard.press("Enter")
    expect(page.get_by_role("alert").or_(page.get_by_text(re.compile("wrong|incorrect|didn't match", re.I))).first).to_be_visible()
    expect(page).to_have_url(re.compile("/login$"))
