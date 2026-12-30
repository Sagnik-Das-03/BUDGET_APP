"""docs/api.md and docs/settings.md follow the code (scripts/reference_doc.py)."""
import pytest

from scripts import reference_doc


def test_the_reference_docs_follow_the_code():
    changed = reference_doc.write()
    if changed:
        pytest.fail(f"{', '.join(changed)} were out of date, and are now written again: commit them.")


def test_every_endpoint_and_setting_is_listed():
    from app.core.config import Settings
    api, settings = reference_doc.render_api(), reference_doc.render_settings()
    assert "| POST | `/api/account/login` |" in api and "`/health`" in api
    fields = Settings.model_fields if hasattr(Settings, "model_fields") else Settings.__fields__
    for name in fields:
        assert f"| `{name.upper()}` |" in settings, name


# Endpoints with no docstring when this was written: the doc names them by
# their function's name. New ones must say what they do; lower this as old
# ones get a docstring, never raise it.
UNDESCRIBED_AT_MOST = 161


def test_new_endpoints_say_what_they_do():
    bare = sorted(f"{p} ({r.endpoint.__module__}.{r.endpoint.__name__})"
                  for p, r in reference_doc.endpoints() if not (r.endpoint.__doc__ or "").strip())
    assert len(bare) <= UNDESCRIBED_AT_MOST, (
        f"{len(bare) - UNDESCRIBED_AT_MOST} more endpoint(s) without a docstring than before. "
        "Give each new endpoint a docstring that says what it does (it is shown in docs/api.md). " + ", ".join(bare))
