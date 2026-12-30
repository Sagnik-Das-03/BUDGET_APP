"""The website's guides: the setup and how-to pages in docs/, turned into web
pages each time the site is built (scripts/build_site.py). They are the docs
themselves, not copies, so a pull request that changes a guide changes the
website too once it is merged (.github/workflows/pages.yml).

Links between guides stay on the website; links to anything else in the repo
open it on GitHub.
"""
import html
import posixpath
import re
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/Sagnik-Das-03/budget-tracker"
# (page name, source, title, what it helps with), in the order to read them.
GUIDES = [
    ("install", "docs/install.md", "Install on Windows", "Download, first steps, updating, and where your data is."),
    ("google-sheets", "backend/docs/service_account_setup.md", "Connect Google Sheets",
     "Optional: mirror each profile to a Google Sheet of your own, with a key or by signing in with Google."),
    ("phone", "docs/phone.md", "The phone app", "Install it on Android, link it to the desktop, and add on the go."),
    ("command-line", "docs/cli.md", "Command line, backups and tools", "Everything the menus do, from a terminal, and backups."),
    ("formulas", "docs/formulas.md", "How the numbers are worked out", "Every figure on the Dashboard, from the code."),
    ("design", "docs/design.md", "Design notes and limits", "How sync, profiles, transfers and conflicts work, and what the app can't do."),
]
PAGES = {source: name for name, source, _, _ in GUIDES}


def slug(text: str, separator: str = "-") -> str:
    """A heading's anchor as GitHub makes it, so links like
    design.md#category-groups--custom-kpis land on the same heading here."""
    text = re.sub(r"<[^>]+>", "", text).strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", separator)


def link(href: str, source: str) -> str:
    """Where a link in `source` points on the website."""
    if re.match(r"^[a-z]+:|^#", href):
        return href
    path, _, anchor = href.partition("#")
    target = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    tail = f"#{anchor}" if anchor else ""
    if target in PAGES:
        return f"{PAGES[target]}.html{tail}"
    if (ROOT / target).is_dir():
        return f"{REPO}/tree/master/{target}{tail}"
    raw = target.endswith((".png", ".jpg", ".gif", ".svg"))
    return f"{REPO}/blob/master/{target}{'?raw=true' if raw else ''}{tail}"


def body(source: str) -> str:
    text = (ROOT / source).read_text(encoding="utf-8")
    out = markdown.markdown(text, extensions=["tables", "fenced_code", "toc"],
                            extension_configs={"toc": {"slugify": slug}})
    return re.sub(r'(href|src)="([^"]+)"', lambda m: f'{m.group(1)}="{html.escape(link(html.unescape(m.group(2)), source))}"', out)


def _page(template: str, title: str, main: str) -> str:
    # The template's own links, one folder down from the landing page; the
    # guide's links are already right from guides/, so it goes in after.
    page = re.sub(r'(href|src)="(?![a-z]+:|#|\.\./)([^"]*)"', r'\1="../\2"', template)
    page = page.replace('href=".././"', 'href="../"')
    page = re.sub(r"<title>[^<]*</title>", f"<title>{html.escape(title)} · Budget Tracker</title>", page)
    page = re.sub(r'<main class="doc">[\s\S]*?</main>', lambda _: f'<main class="doc">\n{main}\n  </main>', page)
    return page.replace('<nav aria-label="Site"><a href="../">Home</a>',
                        '<nav aria-label="Site"><a href="../">Home</a><a href="./">Guides</a>')


STYLE = """<style>
  main.doc table { border-collapse:collapse; width:100%; margin:14px 0; font-size:14px; display:block; overflow-x:auto }
  main.doc th, main.doc td { border:1px solid var(--line); padding:6px 9px; text-align:left; vertical-align:top }
  main.doc pre { background:var(--soft); padding:12px 14px; border-radius:8px; overflow-x:auto; font-size:13px }
  main.doc pre code { background:none; padding:0 }
  main.doc h3 { font-size:17px; margin:24px 0 6px }
  main.doc img { max-width:100%; height:auto; border-radius:8px; border:1px solid var(--line) }
  .guides { list-style:none; padding:0 }
  .guides li { border:1px solid var(--line); border-radius:12px; padding:14px 18px; margin:12px 0; background:var(--card) }
  .guides b { font-size:17px }
  .from { margin-top:36px; font-size:14px; color:var(--muted) }
</style>
</head>"""


def build(out: Path) -> list[Path]:
    """Writes out/guides/: an index and one page per guide; the pages written."""
    template = (ROOT / "site" / "privacy.html").read_text(encoding="utf-8").replace("</head>", STYLE, 1)
    folder = out / "guides"
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    items = "\n".join(f'    <li><a href="{name}.html"><b>{html.escape(title)}</b></a><br><span class="small">{html.escape(what)}</span></li>'
                      for name, _, title, what in GUIDES)
    index = (f"<h1>Guides</h1>\n<p>How to set up and use Budget Tracker, step by step. These are the project's own docs,"
             f" rebuilt with the website whenever they change.</p>\n<ol class=\"guides\">\n{items}\n</ol>")
    (folder / "index.html").write_text(_page(template, "Guides", index), encoding="utf-8")
    written.append(folder / "index.html")
    for name, source, title, _ in GUIDES:
        main = body(source) + (f'\n<p class="from">This page is <a href="{REPO}/blob/master/{source}">{source}</a>'
                               ' in the code; a change there shows here once it is merged.</p>')
        (folder / f"{name}.html").write_text(_page(template, title, main), encoding="utf-8")
        written.append(folder / f"{name}.html")
    return written
