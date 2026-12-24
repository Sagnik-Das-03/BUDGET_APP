"""Settings > Most used pages: counted per page, in a file of its own."""
import pytest
from fastapi import HTTPException

from app.api import usage


@pytest.fixture()
def counted(tmp_path, monkeypatch):
    monkeypatch.setattr(usage, "PATH", tmp_path / "data" / "page_visits.json")


def test_pages_are_counted_most_used_first(counted):
    for path in ("/", "/transactions", "/", "/settings", "/"):
        usage.visited(usage.PageIn(path=path))
    pages = usage.most_used()
    assert [(p["path"], p["count"]) for p in pages] == [("/", 3), ("/settings", 1), ("/transactions", 1)]
    assert pages[0]["last"] >= pages[0]["first"]

    usage.reset()
    assert usage.most_used() == []


def test_only_the_apps_own_pages_are_kept(counted, monkeypatch):
    for bad in ("/api/transactions", "https://x.example/", "/../etc", "/" + "a" * 40, "settings"):
        with pytest.raises(HTTPException):
            usage.visited(usage.PageIn(path=bad))
    monkeypatch.setattr(usage, "MAX_PAGES", 2)
    usage.visited(usage.PageIn(path="/"))
    usage.visited(usage.PageIn(path="/trash"))
    with pytest.raises(HTTPException):
        usage.visited(usage.PageIn(path="/compare"))
    usage.visited(usage.PageIn(path="/trash"))  # one already counted still is
    assert len(usage.most_used()) == 2


def test_a_damaged_file_starts_again(counted):
    usage.PATH.parent.mkdir(parents=True)
    usage.PATH.write_text("not json")
    assert usage.most_used() == []
    usage.visited(usage.PageIn(path="/"))
    assert usage.most_used()[0]["count"] == 1
