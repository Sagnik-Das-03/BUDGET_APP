"""Click-through tests: the real app in a browser, as a person uses it.

A throwaway copy of the app (scripts/screenshots.py, throwaway): its own
temporary folder and port, no Google settings, made-up data in the demo
account only, gone afterwards. Needs the built website (frontend: npm run
build) and Chrome. Run: python -m pytest e2e (CI: the e2e job)."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import screenshots as shots  # noqa: E402


@pytest.fixture(scope="session")
def app():
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        pytest.fail("Build the website first: cd frontend, npm run build")
    with shots.throwaway(Path(sys.executable)) as (api, password, admin_password):
        yield {"api": api, "password": password, "admin_password": admin_password}


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        yield b
        b.close()


class Page:
    """A logged-in tab of the demo account's Household profile. Any error in
    the page fails the test."""

    def __init__(self, browser, app, logged_in=True):
        self.app, self.base = app, app["api"].base
        self.context = browser.new_context(viewport=shots.DESKTOP)
        self.errors = []
        if logged_in:
            self.context.request.post(f"{self.base}/api/account/login",
                                      data={"username": shots.ACCOUNT, "password": app["password"]})
            self.context.request.post(f"{self.base}/api/users/{shots.PROFILE}/activate", data={})
            self.context.add_init_script("sessionStorage.setItem('budget_tracker.loginGatePassed', '1');"
                                         "localStorage.setItem('shared:numbers.shown', 'true')")
        self.page = self.context.new_page()
        self.page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.page.on("console", lambda m: m.type == "error" and self.errors.append(m.text))

    def open(self, address: str):
        self.page.goto(self.base + address, wait_until="networkidle")
        return self.page


@pytest.fixture()
def tab(browser, app):
    t = Page(browser, app)
    yield t
    t.context.close()
    app["api"].check()  # still the throwaway copy, demo only
    assert not t.errors, t.errors


@pytest.fixture()
def new_tab(browser, app):
    """Not logged in."""
    t = Page(browser, app, logged_in=False)
    yield t
    t.context.close()
