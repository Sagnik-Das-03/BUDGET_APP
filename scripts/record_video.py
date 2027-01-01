"""Records a short tour of the website's demo as a video, into the built site
(site-out/demo.webm), for the landing page. Made from the demo itself: the
recorded made-up data, never a real account. .github/workflows/pages.yml runs
it after each build, so the video always shows the app being published.

    py -3.13 scripts/record_video.py site-out

The browser shows a dot where the mouse is, since recordings leave it out.
"""
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_site import serve  # noqa: E402  (served the way GitHub Pages serves it)

SIZE = {"width": 1400, "height": 875}  # as check_site.py: narrower, the demo's note covers Undo
VIDEO = {"width": 1280, "height": 800}  # the file, scaled down
NAME = "demo.webm"
# A dot that follows the mouse, and grows for a moment on a click.
CURSOR = """
addEventListener('DOMContentLoaded', () => {
  const dot = document.createElement('div');
  dot.style.cssText = 'position:fixed;z-index:2147483647;width:18px;height:18px;margin:-9px 0 0 -9px;border-radius:50%;'
    + 'background:rgba(37,99,235,.45);border:2px solid rgba(37,99,235,.9);pointer-events:none;transition:transform .15s;left:-50px;top:-50px';
  document.body.appendChild(dot);
  addEventListener('mousemove', (e) => { dot.style.left = e.clientX + 'px'; dot.style.top = e.clientY + 'px'; }, true);
  addEventListener('mousedown', () => { dot.style.transform = 'scale(1.6)'; }, true);
  addEventListener('mouseup', () => { dot.style.transform = ''; }, true);
});
"""


def tour(page, demo: str) -> None:
    def pause(ms: int = 1500):
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(ms)

    def go(locator, ms: int = 1500):
        box = locator.bounding_box()
        if box:  # glide there, so the dot is seen moving
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, steps=25)
        locator.click()
        pause(ms)

    def scroll(pixels: int, ms: int = 1200):
        for _ in range(10):
            page.mouse.wheel(0, pixels / 10)
            page.wait_for_timeout(60)
        pause(ms)

    page.goto(demo)
    pause(2500)
    page.mouse.move(700, 440, steps=10)
    scroll(700, 1800)
    scroll(-700, 800)
    go(page.get_by_role("radio", name="This year", exact=True).first, 2000)
    go(page.get_by_role("radio", name="This month", exact=True).first, 1200)

    # Add a transaction, find it, delete it and bring it back.
    go(page.get_by_role("link", name="Transactions").first, 2000)
    go(page.get_by_role("button", name="Add", exact=True).first, 800)
    page.get_by_placeholder("Description").first.type("Tea stall near office", delay=60)
    page.get_by_placeholder("Amount").first.type("40", delay=120)
    go(page.get_by_text("Category…").first, 600)
    go(page.get_by_role("option").nth(1), 600)
    go(page.get_by_role("button", name="Save 1 transaction"), 2000)
    search = page.get_by_placeholder("Search", exact=False).first
    go(search, 300)
    search.type("tea", delay=150)
    pause(2000)
    rows = page.locator("tbody tr:not([data-day-heading])")  # transactions, not the day headings
    go(rows.first.get_by_role("button", name=re.compile("^More for")), 600)
    go(page.get_by_role("menuitem", name="Delete"), 1500)
    go(page.get_by_role("button", name="Undo").first, 2000)
    search.fill("")
    pause(800)

    for name, ms in (("Recurring", 3000), ("All profiles", 3000), ("Dashboard", 2000)):
        go(page.get_by_role("link", name=name).first, ms)


def record(site_folder: Path) -> Path:
    from playwright.sync_api import sync_playwright  # only needed here

    server, site = serve(site_folder)
    out = site_folder / NAME
    try:
        with tempfile.TemporaryDirectory() as folder, sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(viewport=SIZE, record_video_dir=folder, record_video_size=VIDEO)
            context.add_init_script(CURSOR)
            page = context.new_page()
            tour(page, site + "demo/")
            video = page.video.path()
            context.close()  # the video is written out on close
            browser.close()
            shutil.copy2(video, out)
    finally:
        server.shutdown()
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    out = record(Path(sys.argv[1]).resolve())
    print(f"Recorded {out} ({out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
