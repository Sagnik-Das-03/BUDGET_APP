"""Checks the built website in a browser, served the way GitHub Pages serves it
(under /budget-tracker/, with 404.html for an address it has no file for).
.github/workflows/pages.yml runs it after each build: a failure stops the publish.

    py -3.13 scripts/check_site.py site-out

Checks the landing page, the demo's pages, what can be changed in the demo
(add, edit, delete, undo, the Trash, search) and that the rest says it's a demo.
Each page is also checked for accessibility problems (axe-core, from the
frontend's dev packages), in light and dark mode, and the keyboard's way past
the menu. The guides open from the landing page and pass the same checks.
"""
import functools
import http.server
import os
import re
import sys
import threading
from pathlib import Path

BASE_PATH = "/budget-tracker"
AXE = Path(__file__).resolve().parents[1] / "frontend" / "node_modules" / "axe-core" / "axe.min.js"
# Every page the demo has, checked for accessibility problems.
A11Y_PAGES = ["", "transactions", "recurring", "compare", "account", "trash", "settings", "settings?tab=budgets"]
# The guides (scripts/site_guides.py): their index and the longest ones, with tables and code.
GUIDE_PAGES = ["guides/", "guides/install.html", "guides/phone.html", "guides/design.html"]


class PagesLike(http.server.SimpleHTTPRequestHandler):
    """The folder at /budget-tracker/; anything missing gets 404.html, as Pages does."""

    def log_message(self, *args):
        pass

    def send_head(self):
        path = self.path.split("?")[0]
        if not path.startswith(BASE_PATH):
            self.send_error(404)
            return None
        root = Path(os.path.abspath(self.directory))
        # Only files under the site folder: normpath, then startswith on its
        # own, the check CodeQL recognises. "" (the site's own address) is its
        # index page.
        name = os.path.normpath(os.path.join(root, path[len(BASE_PATH):].lstrip("/") or "index.html"))
        if not name.startswith(str(root) + os.sep):
            self.send_error(404)
            return None
        file = Path(name)
        if file.is_dir():
            file = file / "index.html"
        if not file.is_file():
            body = (root / "404.html").read_bytes()
            self.send_response(404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return None
        self.path = "/" + file.relative_to(root).as_posix()
        return super().send_head()


def serve(folder: Path) -> tuple[http.server.ThreadingHTTPServer, str]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(PagesLike, directory=str(folder)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}{BASE_PATH}/"


class Checks:
    def __init__(self):
        self.failed: list[str] = []

    def that(self, ok: bool, what: str) -> None:
        print(f"{'ok  ' if ok else 'FAIL'} {what}")
        if not ok:
            self.failed.append(what)


def accessibility(page) -> list[str]:
    page.add_script_tag(path=str(AXE))
    found = page.evaluate("axe.run(document, {resultTypes: ['violations']}).then(r => r.violations)")
    return [f"{v['id']} ({v['impact']}): {', '.join(str(n['target'][0]) for n in v['nodes'][:3])}" for v in found]


def run(folder: Path) -> list[str]:
    from playwright.sync_api import sync_playwright  # only needed here

    server, site = serve(folder)
    demo = site + "demo/"
    check = Checks()
    errors: list[str] = []
    outside: list[str] = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page(viewport={"width": 1400, "height": 900})
            page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))
            page.on("request", lambda r: r.url.startswith(("http", "ws")) and not r.url.startswith(site.split(BASE_PATH)[0])
                    and outside.append(r.url))
            rows = page.locator("tbody tr:not([data-day-heading])")  # transactions, not the day headings

            def settle(ms: int = 1200):
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(ms)

            # The landing page and its way into the demo.
            page.goto(site)
            settle(300)
            check.that(page.get_by_role("heading", name="Your money, on your own computer").count() == 1, "landing page shows")
            # Each picture fetched by its address: most load only once scrolled into view.
            broken = page.evaluate("""() => Promise.all([...document.images].map(i => fetch(i.src)
                .then(r => r.ok && (r.headers.get('content-type') || '').startsWith('image/') ? null : i.src)))
                .then(all => all.filter(Boolean))""")
            check.that(not broken, f"landing page pictures load {broken or ''}")
            video = page.evaluate("fetch(document.querySelector('#tour video').src).then(r => [r.status, r.headers.get('content-type')])")
            check.that(video == [200, "video/webm"], f"the tour video is there (scripts/record_video.py) {video}")
            apk = page.locator("#apk").get_attribute("href") or ""
            check.that(apk.endswith(".apk"), f"the Android button downloads the APK itself ({apk})")
            page.get_by_role("link", name="Try the demo").click()
            settle(2000)

            # The Dashboard, with amounts shown, and its periods.
            check.that(page.url == demo, "Try the demo opens the demo")
            check.that(page.get_by_text("Left this month, after savings").count() > 0, "Dashboard shows")
            check.that("₹" in page.locator("main").inner_text() and "••••" not in page.locator("main").inner_text(),
                       "amounts are shown, not hidden")
            for period in ("This year", "All time"):
                page.get_by_role("radio", name=period, exact=True).first.click()
                settle(800)

            # Each page opens by its own address (Pages answers with 404.html, the app).
            for address, text in [("transactions", "Transactions"), ("recurring", "Recurring"), ("account", "All profiles"),
                                  ("trash", "Trash"), ("settings?tab=budgets", "Settings")]:
                page.goto(demo + address)
                settle(1000)
                check.that(page.url.startswith(demo + address.split("?")[0]) and page.get_by_text(text).count() > 0,
                           f"/{address} opens")

            # Transactions: add one.
            page.goto(demo + "transactions")
            settle()
            before = rows.count()
            page.get_by_role("button", name="Add", exact=True).first.click()
            check.that(page.get_by_text("what you add or change is kept only until you reload").count() == 1,
                       "the Add form says changes are lost on reload")
            page.get_by_placeholder("Description").first.fill("Tea stall near office")
            page.get_by_placeholder("Amount").first.fill("40")
            page.get_by_text("Category…").first.click()
            page.get_by_role("option").nth(1).click()  # the first is the empty choice
            page.get_by_role("button", name="Save 1 transaction").click()
            settle()
            check.that(rows.count() == before + 1 and "Tea stall near office" in rows.first.inner_text(), "adding a transaction")

            # Edit it.
            rows.first.locator("button:has(svg.lucide-pencil)").click()
            rows.first.locator("input[type=number]").fill("45")
            rows.first.get_by_role("button", name="Save").click()
            settle()
            check.that("₹45" in rows.first.inner_text(), "editing a transaction")

            # Search finds it, then the search is cleared.
            search = page.get_by_placeholder("Search", exact=False).first
            search.fill("tea stall")
            settle()
            check.that(rows.count() == 1 and "Tea stall" in rows.first.inner_text(), "searching")
            search.fill("")
            settle()

            # Delete it, undo, delete again: it's in the Trash.
            rows.first.get_by_role("button", name=re.compile("^More for")).click()
            page.get_by_role("menuitem", name="Delete").click()
            settle()
            check.that("Tea stall" not in rows.first.inner_text(), "deleting a transaction")
            page.get_by_role("button", name="Undo").first.click()
            settle()
            check.that("Tea stall" in rows.first.inner_text(), "undoing the delete")
            rows.first.get_by_role("button", name=re.compile("^More for")).click()
            page.get_by_role("menuitem", name="Delete").click()
            settle(600)
            page.get_by_role("link", name="Trash").first.click()
            settle()
            check.that(rows.filter(has_text="Tea stall near office").count() == 1, "the Trash holds it")  # not the Undo note's text

            # Anything else says it's a demo; a reload forgets the changes.
            answer = page.evaluate("fetch('/api/budgets', {method: 'POST', body: '{}'}).then(async r => [r.status, (await r.json()).detail])")
            check.that(answer[0] == 403 and "demo" in answer[1], "other changes say it's a demo")
            page.goto(demo + "transactions")
            settle()
            check.that(rows.filter(has_text="Tea stall near office").count() == 0, "a reload forgets the changes")

            # Accessibility: each page, light and dark, and the keyboard's first Tab.
            for scheme in ("light", "dark"):
                page.emulate_media(color_scheme=scheme)
                for address in [site] + [site + g for g in GUIDE_PAGES] + [demo + a for a in A11Y_PAGES]:
                    page.goto(address)
                    settle(800)
                    problems = accessibility(page)
                    check.that(not problems, f"no accessibility problems on /{address[len(site):]} ({scheme}) {problems[:3] or ''}")
            page.emulate_media(color_scheme="light")
            page.goto(demo + "transactions")
            settle(800)
            page.keyboard.press("Tab")
            first = page.evaluate("document.activeElement.textContent.trim()")
            page.keyboard.press("Enter")
            check.that(first == "Skip to content" and page.evaluate("document.activeElement.id") == "main",
                       f"the first Tab offers Skip to content, which moves to the page ({first!r})")

            # The guides, from the landing page's menu.
            page.goto(site)
            # Each click waits for the next page's address: settle() alone can
            # see the page before, while the next one is still on its way.
            page.get_by_role("navigation").get_by_role("link", name="Guides").click()
            page.wait_for_url("**/guides/")
            settle(300)
            check.that(page.get_by_role("heading", name="Guides", exact=True).count() == 1, "the guides open from the landing page")
            page.get_by_role("link", name="Install on Windows").click()
            page.wait_for_url("**/guides/install.html")
            settle(300)
            check.that(page.get_by_role("heading", name="Installing Budget Tracker").count() == 1, "a guide opens")

            # The code explorer.
            page.goto(site + "code/")
            settle(800)
            check.that(page.title() != "" and page.locator("body").inner_text().strip() != "", "the code explorer opens")
            browser.close()
    finally:
        server.shutdown()

    check.that(not errors, f"no errors in the pages {errors[:3] or ''}")
    # The code explorer loads its fonts from Google, as it does in the app; nothing else leaves the site.
    leaving = [u for u in outside if not u.startswith(("https://fonts.googleapis.com/", "https://fonts.gstatic.com/"))]
    check.that(not leaving, f"nothing is fetched from other sites {leaving[:3] or ''}")
    return check.failed


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    failed = run(Path(sys.argv[1]).resolve())
    print(f"\n{len(failed)} check(s) failed" if failed else "\nAll checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
