"""The app with the keyboard alone, in Chrome: no click anywhere. Logging
in, skipping to the page, moving between pages, adding a transaction with
its category picked from the list, and closing a dialog with Escape, with
focus going back where it was. Every stop on the way shows where focus is.
On the throwaway copy with made-up data in the demo account (conftest.py)."""
import re

from playwright.sync_api import expect

from e2e.conftest import shots

MOST_TABS = 120  # a page with more stops than this before what's wanted is a problem in itself

# What the focused element is called, and whether it can be seen to have focus.
FOCUSED = """() => {
  const el = document.activeElement;
  if (!el || el === document.body) return null;
  const s = getComputedStyle(el);
  const ring = (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || (s.boxShadow && s.boxShadow !== 'none');
  const name = (el.getAttribute('aria-label') || el.innerText || el.value || el.getAttribute('placeholder') || '').trim();
  return {tag: el.tagName, role: el.getAttribute('role') || '', name, ring, visible: !!(el.offsetWidth || el.offsetHeight)};
}"""


def tab_to(page, name, backwards=False):
    """Presses Tab until focus is on what's called `name` (a regex); every
    stop on the way must show its focus. Returns the stops passed."""
    stops = []
    for _ in range(MOST_TABS):
        page.keyboard.press("Shift+Tab" if backwards else "Tab")
        now = page.evaluate(FOCUSED)
        if not now:
            continue
        stops.append(now)
        if now["visible"]:
            assert now["ring"], f"focus can't be seen on {now}"
        if re.search(name, now["name"]):
            return stops
    raise AssertionError(f"{name!r} never got focus; stops: {[s['name'][:30] for s in stops]}")


def test_logging_in_with_the_keyboard(new_tab, app):
    page = new_tab.open("/")
    expect(page).to_have_url(re.compile("/login$"))
    tab_to(page, rf"^{shots.ACCOUNT}$")
    page.keyboard.press("Enter")
    expect(page.get_by_label("Password")).to_be_focused()  # straight to the password
    page.keyboard.type(app["password"])
    page.keyboard.press("Enter")
    expect(page).not_to_have_url(re.compile("/login$"))


def test_skip_to_content_then_move_between_pages(tab):
    page = tab.open("/")
    page.keyboard.press("Tab")
    assert page.evaluate(FOCUSED)["name"] == "Skip to content"
    page.keyboard.press("Enter")
    assert page.evaluate("document.activeElement.id || document.activeElement.tagName") in ("main", "MAIN", "content")
    page.keyboard.press("Shift+Tab")  # back up into the sidebar
    tab_to(page, r"^Transactions$", backwards=True)
    page.keyboard.press("Enter")
    expect(page).to_have_url(re.compile("/transactions$"))
    expect(page.get_by_role("heading", level=1, name="Transactions")).to_be_visible()


def test_a_transaction_added_with_the_keyboard(tab):
    page = tab.open("/transactions")
    tab_to(page, r"^Add$")
    page.keyboard.press("Enter")
    expect(page.get_by_role("textbox", name="Description")).to_be_visible()
    tab_to(page, r"^Description|^e\.g\.|Description")
    page.keyboard.type("Typed-in chai")
    tab_to(page, r"^Amount|^0(\.00)?$")
    page.keyboard.type("37")
    tab_to(page, r"Category|Pick a category|^Select")
    page.keyboard.press("Enter")  # opens the list, focus inside it
    expect(page.get_by_role("option").first).to_be_visible()
    for _ in range(60):  # down the list to it
        if page.evaluate("document.activeElement.innerText.trim()") == "Food-Order":
            break
        page.keyboard.press("ArrowDown")
    page.keyboard.press("Enter")
    expect(page.get_by_role("combobox", name="Category")).to_contain_text("Food-Order")
    tab_to(page, r"^Save 1 Transaction$")
    page.keyboard.press("Enter")

    search = page.get_by_role("searchbox", name="Search transactions")
    search.focus()  # the same as tabbing to it, without counting the rows' buttons
    page.keyboard.type("Typed-in chai")
    row = page.get_by_role("row", name=re.compile("Typed-in chai"))
    expect(row).to_have_count(1)
    expect(row).to_contain_text("₹37")
    expect(row).to_contain_text("Food-Order")


def test_escape_closes_a_dialog_and_focus_goes_back(tab):
    page = tab.open("/transactions")
    tab_to(page, r"^More for ")
    opener = page.evaluate(FOCUSED)["name"]
    page.keyboard.press("Enter")  # the row's menu; Split is its first item
    expect(page.get_by_role("menuitem", name="Split")).to_be_focused()
    page.keyboard.press("Enter")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    assert page.evaluate("!!document.activeElement.closest('[role=dialog]')")  # focus moved into it
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    assert page.evaluate(FOCUSED)["name"] == opener  # back on the button that opened it
