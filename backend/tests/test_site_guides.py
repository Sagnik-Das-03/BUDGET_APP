"""The website's guides (scripts/site_guides.py) are the docs themselves,
turned into pages when the site is built: every link in them must work."""
import importlib.util
import re
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("site_guides", ROOT / "scripts" / "site_guides.py")
site_guides = importlib.util.module_from_spec(spec)
sys.modules["site_guides"] = site_guides
spec.loader.exec_module(site_guides)
REPO = site_guides.REPO
ADDED = {"favicon.svg": ROOT / "frontend" / "public" / "favicon.svg"}  # put in the site by build_site.py


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("site")
    site_guides.build(out)
    return out / "guides"


def _links(page: Path) -> list[str]:
    return re.findall(r'(?:href|src)="([^"]+)"', page.read_text(encoding="utf-8"))


def _ids(page: Path) -> set[str]:
    return set(re.findall(r'\bid="([^"]+)"', page.read_text(encoding="utf-8")))


def test_every_guide_is_built(built):
    assert {p.name for p in built.iterdir()} == {"index.html", *(f"{name}.html" for name, *_ in site_guides.GUIDES)}


def test_every_link_lands_somewhere(built):
    broken = []
    for page in built.iterdir():
        for href in _links(page):
            target, _, anchor = href.partition("#")
            if href.startswith(f"{REPO}/blob/master/") or href.startswith(f"{REPO}/tree/master/"):
                path = urlparse(href).path.split("/master/", 1)[1]
                if not (ROOT / path).exists():
                    broken.append(f"{page.name}: {href}")
            elif target and not re.match(r"^[a-z]+:", href):
                # Resolved from the page's own folder, as a browser does: a
                # guide is in guides/, the rest of the site (site/) one up.
                where = (built / target).resolve()
                if where == built.resolve() or where.is_relative_to(built.resolve()):
                    where = where / "index.html" if where == built.resolve() else where
                else:
                    rel = where.relative_to(built.parent.resolve()).as_posix()
                    where = ADDED.get(rel, ROOT / "site" / rel)
                    where = where / "index.html" if where.is_dir() else where
                if not where.is_file():
                    broken.append(f"{page.name}: {href}")
                elif anchor and anchor not in _ids(where):
                    broken.append(f"{page.name}: {href} (no such heading)")
            elif href.startswith("#") and anchor not in _ids(page):
                broken.append(f"{page.name}: {href} (no such heading)")
    assert not broken, broken


def test_a_link_between_guides_stays_on_the_website():
    assert site_guides.link("../backend/docs/service_account_setup.md", "docs/install.md") == "google-sheets.html"
    assert site_guides.link("design.md#account-balances", "docs/phone.md") == "design.html#account-balances"
    assert site_guides.link("../README.md#install-it", "docs/cli.md") == f"{REPO}/blob/master/README.md#install-it"
    assert site_guides.link("https://example.invalid/x", "docs/cli.md") == "https://example.invalid/x"


def test_anchors_are_made_like_githubs():
    assert site_guides.slug("Category groups & custom KPIs") == "category-groups--custom-kpis"
    assert site_guides.slug("All profiles: needs attention") == "all-profiles-needs-attention"
