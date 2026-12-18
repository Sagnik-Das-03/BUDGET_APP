import pkgutil

import pytest

from app.features import disabled_feature_for, parse

TEXT = pkgutil.get_data("app", "features.yaml").decode("utf-8")


def test_the_shipped_file_is_valid_for_both():
    desktop, phone = parse(TEXT, "desktop", False), parse(TEXT, "android", True)
    assert all(desktop.values())
    assert not phone["import"] and not phone["ai"] and phone["docs"]


def test_a_read_only_host_never_gets_a_writing_feature():
    everything_on = TEXT.replace("android: false", "android: true")
    phone = parse(everything_on, "android", True)
    assert not phone["import"] and not phone["conflicts"] and phone["ai"]


@pytest.mark.parametrize("broken", [TEXT.replace("compare:", "compar:"), TEXT.replace("desktop: true", "desktop: yse"), ""])
def test_a_typo_is_reported(broken):
    with pytest.raises(ValueError, match="features.yaml"):
        parse(broken, "desktop", False)


def test_switched_off_urls_are_found():
    features = {**parse(TEXT, "desktop", False), "ai": False, "docs": False}
    assert disabled_feature_for("/api/llm/ask", features) == "ai"
    assert disabled_feature_for("/docs/index.html", features) == "docs"
    assert disabled_feature_for("/api/transactions", features) is None
    assert disabled_feature_for("/docsomething", features) is None
