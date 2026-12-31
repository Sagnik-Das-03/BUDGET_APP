import pkgutil
import re
from pathlib import Path

import pytest

from app.core.features import Feature, app_routes, check_routes, disabled_feature_for, parse
from app.main import app

TEXT = pkgutil.get_data("app.core", "features.yaml").decode("utf-8")
PATHS = [path for path, _ in app_routes(app.routes)]
TYPES = Path(__file__).resolve().parents[2] / "frontend/src/lib/types/account.ts"


def test_the_shipped_file_is_valid_for_both():
    desktop, phone = parse(TEXT, "desktop", False), parse(TEXT, "android", True)
    assert [n for n, f in desktop.items() if not f.on] == ["phone_queue"]
    assert not any(phone[n].on for n in ("import", "ai", "docs", "admin"))
    assert phone["phone_queue"].on and not phone["phone_inbox"].on


def test_the_demo_shows_and_changes_what_its_column_says():
    demo = parse(TEXT, "demo", False)
    assert demo["transactions"].on and demo["transactions"].edit and demo["trash"].edit
    assert demo["recurring"].on and not demo["recurring"].edit  # to look at only
    assert not any(demo[n].on for n in ("import", "ai", "admin", "phone_inbox", "account_settings"))
    assert not any(f.edit for f in parse(TEXT, "desktop", False).values())  # edit means something in the demo only


def test_a_read_only_host_never_gets_a_writing_feature():
    everything_on = TEXT.replace("android: false", "android: true")
    phone = parse(everything_on, "android", True)
    assert not phone["import"].on and not phone["conflicts"].on and phone["ai"].on


@pytest.mark.parametrize("broken", [
    "", "just text", "a: true",
    "a: { desktop: true }",
    "a: { desktop: true, android: true }",  # no demo
    "a: { desktop: true, android: yse }",
    "a: { desktop: true, android: true, demo: false, route: [/api/a] }",
    "a: { desktop: true, android: true, demo: false, routes: /api/a }",
    "a: { desktop: true, android: true, demo: false, routes: [api/a] }",
    "a: { desktop: true, android: true, demo: false, needs_writing: maybe }",
    "a: { desktop: true, android: true, demo: maybe }",
])
def test_a_typo_is_reported(broken):
    with pytest.raises(ValueError, match="features.yaml"):
        parse(broken, "desktop", False)


def test_an_unknown_platform_is_reported():
    with pytest.raises(ValueError, match="no platform"):
        parse(TEXT, "ios", False)


@pytest.mark.parametrize("typo", [
    "/api/import", "/api/transactions/trsh", "/api/users/admin/activat", "/api/llm/nothing", "/nothing",
])
def test_a_route_that_does_not_exist_is_reported(typo):
    with pytest.raises(ValueError, match="isn't a route"):
        check_routes(PATHS, {"x": Feature(True, (typo,))})


def test_every_shipped_route_exists():
    check_routes(PATHS, parse(TEXT, "android", True))


@pytest.mark.skipif(not TYPES.is_file(), reason="no frontend in this checkout")
def test_the_website_knows_the_same_names():
    declared = re.search(r"export type Feature =([^;]+);", TYPES.read_text(encoding="utf-8")).group(1)
    assert set(re.findall(r"'(\w+)'", declared)) == set(parse(TEXT, "desktop", False))


def test_switched_off_urls_are_found():
    off = {n: f._replace(on=n not in ("ai", "docs")) for n, f in parse(TEXT, "desktop", False).items()}
    assert disabled_feature_for("/api/llm/ask", off) == "ai"
    assert disabled_feature_for("/docs/index.html", off) == "docs"
    assert disabled_feature_for("/api/transactions", off) is None
    assert disabled_feature_for("/docsomething", off) is None
