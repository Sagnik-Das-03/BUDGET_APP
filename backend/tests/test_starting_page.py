"""Opening the installed app shows a "Starting" page at once, which opens the
app by itself once it answers (app/core/launcher.py)."""
from app.core import launcher


def test_the_shortcut_shows_the_starting_page_at_once_then_starts(tmp_path, monkeypatch):
    opened, order = [], []
    monkeypatch.setattr(launcher.paths, "RUN", tmp_path)
    monkeypatch.setattr(launcher, "healthy", lambda: False)
    monkeypatch.setattr(launcher.keeper, "answering", lambda port: False)
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: opened.append(url) or order.append("page"))
    monkeypatch.setattr(launcher, "start", lambda: order.append("start") or "")
    assert launcher.main("open") == 0
    assert order == ["page", "start"]  # the page first: the click never seems to do nothing
    page = (tmp_path / "starting.html").read_text(encoding="utf-8")
    assert opened[0].startswith("file:") and f'"{launcher.URL}/health"' in page and f'"{launcher.URL}/"' in page


def test_already_running_opens_the_app_itself(monkeypatch):
    opened = []
    monkeypatch.setattr(launcher, "healthy", lambda: True)
    monkeypatch.setattr(launcher.keeper, "answering", lambda port: True)
    monkeypatch.setattr(launcher.webbrowser, "open", opened.append)
    assert launcher.main("open") == 0 and opened == [launcher.URL]


def test_a_start_that_fails_still_says_why(tmp_path, monkeypatch):
    told = []
    monkeypatch.setattr(launcher.paths, "RUN", tmp_path)
    monkeypatch.setattr(launcher, "healthy", lambda: False)
    monkeypatch.setattr(launcher.keeper, "answering", lambda port: False)
    monkeypatch.setattr(launcher.webbrowser, "open", lambda url: None)
    monkeypatch.setattr(launcher, "start", lambda: "Budget Tracker didn't start.")
    monkeypatch.setattr(launcher, "tell", told.append)
    assert launcher.main("open") == 1 and told == ["Budget Tracker didn't start."]


def test_with_windows_no_page_and_no_browser(monkeypatch):
    opened = []
    monkeypatch.setattr(launcher, "healthy", lambda: False)
    monkeypatch.setattr(launcher.webbrowser, "open", opened.append)
    monkeypatch.setattr(launcher, "start", lambda: "")
    assert launcher.main("start") == 0 and not opened


def test_the_page_has_the_apps_own_logo():
    """Built into the page, which shows before the app can serve anything."""
    logo = (launcher.BACKEND.parent / "frontend" / "public" / "favicon.svg").read_text(encoding="utf-8").strip()
    assert launcher.LOGO == logo
