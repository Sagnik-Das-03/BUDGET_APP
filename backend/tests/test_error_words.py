"""What the screen is told when something fails: our own sentences, never the
exception's text (CodeQL: information exposure through an exception)."""
import time

import httplib2
from googleapiclient.errors import HttpError

from app.core import errors
from app.core.errors import ShownError, describe
from app.dashboard import kpi_formula
from app.repositories import transactions
from app.llm import search


def _http(status, content=b"{}"):
    return HttpError(httplib2.Response({"status": status}), content, uri="https://sheets.example/secret-id")


def test_google_errors_get_our_words():
    assert describe(_http(403)) == errors.GOOGLE[403]
    assert describe(_http(404)) == errors.GOOGLE[404]
    assert describe(_http(429)) == errors.GOOGLE[429]
    assert describe(_http(403, b'{"reason": "rateLimitExceeded"}')) == errors.GOOGLE[429]
    assert describe(_http(503)) == errors.GOOGLE_DOWN.format(status=503)
    assert "secret-id" not in describe(_http(418))


def test_rate_limit_still_recognised():
    from app.sync import scheduler
    assert scheduler._is_rate_limited(describe(_http(429)))


def test_internals_stay_out():
    assert describe(FileNotFoundError("C:/Users/someone/keys/x.enc")) == errors.SOMETHING
    assert describe(ConnectionResetError("reset")) == errors.OFFLINE
    assert describe(TimeoutError()) == errors.OFFLINE


def test_our_own_words_are_kept():
    assert describe(ShownError("The tab 2025 is missing rows.")) == "The tab 2025 is missing rows."
    from app.sync.scheduler import SheetTaken
    assert describe(SheetTaken("Another profile uses this Sheet.")) == "Another profile uses this Sheet."
    value, why = kpi_formula.evaluate("1 +", {})
    assert value is None and why


def test_long_input_stays_fast():
    text = ">" + " " * 20000 + "x"
    started = time.perf_counter()
    transactions._SEARCH_TERM.findall(text)
    transactions._AMOUNT.match(text)
    search._AND.split(" " * 20000 + "x")
    assert time.perf_counter() - started < 0.5
