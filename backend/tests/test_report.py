"""Report a problem (app/core/report.py): an issue's text, with every name,
email, long number and id taken out, for the person to send themselves."""
from datetime import date
from urllib.parse import parse_qs, urlparse

import pytest

from app.core import keeper, report, timings
from app.security.user_registry import UserRegistry


@pytest.fixture()
def reg(tmp_path, monkeypatch):
    r = UserRegistry(tmp_path / "registry.yaml")
    r.add_account("Asha", "pw")
    r.add_user("Asha-HDFC", "Asha-HDFC.db")
    monkeypatch.setattr("app.security.user_registry.registry", r)
    monkeypatch.setattr(keeper, "LOGS", tmp_path / "logs")
    return r


def test_names_emails_numbers_and_ids_are_hidden(reg, tmp_path):
    timings.record("sync", "Asha-HDFC", 900, error="SheetsError: 1oAbCdEfGhIjKlMnOpQrStUvWxYz012345 refused asha@example.com")
    keeper.write("app", "INFO started\nTraceback (most recent call last):\n  File \"C:\\Users\\asha\\x.py\"\n"
                        "ValueError: account 123456789012 of Asha\n")
    out = report.prepare("v1.71+3-g0123456789abcdef01234567")
    body = out["body"]
    assert "Asha" not in body and "asha" not in body and "1oAbCd" not in body and "123456789012" not in body
    assert "example.com" not in body
    assert "sync · [hidden]: 1 of 1 failed; last: SheetsError: [hidden] refused [hidden]" in body
    assert "ValueError: account [hidden] of [hidden]" in body  # the log's last error, hidden too
    assert "Version: v1.71+3-g0123456789abcdef01234567 · " in body  # the version stays whole
    assert parse_qs(urlparse(out["url"]).query)["body"] == [body]
    assert out["url"].startswith(report.repo() + "/issues/new?") and report.repo().startswith("https://github.com/")


def test_nothing_failed_and_no_log_still_makes_a_report(reg):
    body = report.prepare("<script>").get("body")
    assert "- none" in body and "app log" not in body and "<script>" not in body


def test_a_text_too_long_for_an_address_is_copied_instead(reg, monkeypatch):
    monkeypatch.setattr(report, "MAX_URL", 50)
    out = report.prepare()
    assert out["url"] == "" and out["body"]


def test_only_yesterdays_log_is_read_back_a_day(reg):
    keeper.write("app", "Traceback (most recent call last):\nOSError: gone\n")
    assert report._last_error_in_log(date.today())[-1] == "OSError: gone"
    assert report._last_error_in_log(date(2000, 1, 1)) == []
