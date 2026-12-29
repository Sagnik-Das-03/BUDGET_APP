"""scripts/screenshots.py may only ever look at a throwaway copy with the
demo account: these are the guards that stop it otherwise."""
import importlib.util
import socket
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("screenshots", ROOT / "scripts" / "screenshots.py")
shots = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shots)


def test_the_real_data_folder_is_refused():
    for home in (ROOT / "backend", ROOT / "backend" / "data", ROOT):
        with pytest.raises(shots.Refused):
            shots.check_home(home)


def test_the_installed_apps_data_folder_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(shots, "INSTALLED_HOME", tmp_path / "BudgetTracker")
    for home in (tmp_path / "BudgetTracker", tmp_path / "BudgetTracker" / "data"):
        with pytest.raises(shots.Refused, match="real app"):
            shots.check_home(home)


def test_a_folder_outside_temp_is_refused(tmp_path):
    with pytest.raises(shots.Refused):
        shots.check_home(Path.home() / "budget-screenshots-test")


def test_a_temp_folder_that_already_holds_files_is_refused():
    with tempfile.TemporaryDirectory() as d:
        (Path(d) / "users_registry.yaml").write_text("users: []\n")
        with pytest.raises(shots.Refused):
            shots.check_home(Path(d))


def test_a_new_empty_temp_folder_is_allowed():
    with tempfile.TemporaryDirectory() as d:
        shots.check_home(Path(d))


def test_the_real_apps_port_is_refused():
    with pytest.raises(shots.Refused):
        shots.check_port(8000)


def test_a_port_something_else_answers_on_is_refused():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        with pytest.raises(shots.Refused):
            shots.check_port(s.getsockname()[1])


def test_google_settings_and_the_real_home_never_reach_the_copy(monkeypatch, tmp_path):
    monkeypatch.setenv("GOOGLE_SHEET_ID", "x")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", "x")
    monkeypatch.setenv("BUDGET_TRACKER_HOME", "real")
    env = shots.clean_env(tmp_path, 8765)
    assert not [k for k in env if k.upper().startswith("GOOGLE")]
    assert env["BUDGET_TRACKER_HOME"] == str(tmp_path) and env["APP_PORT"] == "8765"


def test_only_the_demo_account_logged_in_as_demo_is_shown():
    shots.check_only_demo(["demo"], "demo")
    for accounts, me in ((["demo", "someone"], "demo"), (["demo"], None), (["demo"], "admin"), ([], "demo")):
        with pytest.raises(shots.Refused):
            shots.check_only_demo(accounts, me)


def test_only_demo_and_its_two_profiles_may_be_open():
    shots.check_only_demo(["demo"], "demo", "Household")
    shots.check_only_demo(["demo"], "demo", "admin")
    for profile in ("Personal", None):
        with pytest.raises(shots.Refused):
            shots.check_only_demo(["demo"], "demo", profile)


def test_a_change_shows_on_the_pages_it_touches():
    assert shots.pages_for(["frontend/src/pages/Admin.tsx"]) == ["admin"]
    assert shots.pages_for(["frontend/src/pages/Dashboard.tsx", "frontend/src/pages/Training.tsx"]) == ["dashboard", "training"]
    assert shots.pages_for(["frontend/src/pages/Login.tsx"]) == []  # no picture of it
    assert shots.pages_for(["backend/app/main.py", "docs/install.md"]) == []


def test_a_component_shows_on_the_pages_that_use_it(tmp_path):
    pages = tmp_path / "frontend/src/pages"
    pages.mkdir(parents=True)
    for _, _, f in shots.PAGES.values():
        (pages / f).write_text("import x from '../lib/api';\n", encoding="utf-8")
    (pages / "Admin.tsx").write_text("import { BackupCard } from '../components/BackupCard';\n", encoding="utf-8")
    assert shots.pages_for(["frontend/src/components/BackupCard.tsx"], tmp_path) == ["admin"]
    # Used by no page directly (inside another component): every page, never fewer.
    assert shots.pages_for(["frontend/src/components/Nobody.tsx"], tmp_path) == list(shots.PAGES)


def test_shared_code_and_the_script_itself_show_on_every_page():
    for path in ("frontend/src/lib/api.ts", "frontend/src/index.css", "frontend/package.json",
                 "frontend/src/components/ui/button.tsx", "scripts/screenshots.py",
                 ".github/workflows/pr-screenshots.yml"):
        assert shots.pages_for([path]) == list(shots.PAGES), path


@pytest.fixture()
def draw():
    """Makes a picture in the browser the script works on pictures with:
    white, with these (left, top, right, bottom) boxes filled in."""
    try:
        shots._page().close()
    except Exception as e:  # no Chrome on this computer
        shots.close_browser()
        pytest.skip(f"no browser for pictures: {e}")

    def make(path, width, height, fills=()):
        page = shots._page()
        try:
            data = page.evaluate("""([w, h, fills]) => {
                const c = document.createElement('canvas'); c.width = w; c.height = h;
                const x = c.getContext('2d'); x.fillStyle = 'white'; x.fillRect(0, 0, w, h);
                for (const [l, t, r, b, colour] of fills) { x.fillStyle = colour; x.fillRect(l, t, r - l, b - t); }
                return c.toDataURL('image/png').split(',')[1]; }""", [width, height, [list(f) for f in fills]])
        finally:
            page.close()
        path.write_bytes(__import__("base64").b64decode(data))
    yield make
    shots.close_browser()  # its event loop would stop the next test in this process from running its own


BLUE = "rgb(40,90,200)"


def test_pictures_count_as_different_only_past_a_few_stray_pixels(tmp_path, draw):
    draw(tmp_path / "before.png", 200, 100)
    draw(tmp_path / "same.png", 200, 100)
    draw(tmp_path / "stray.png", 200, 100, [(0, 0, 5, 5, "black")])  # 25 pixels: noise
    draw(tmp_path / "button.png", 200, 100, [(10, 10, 60, 30, BLUE)])  # 1,000 pixels: a real change
    draw(tmp_path / "taller.png", 200, 120)
    assert not shots.compare(tmp_path / "before.png", tmp_path / "same.png")
    assert not shots.compare(tmp_path / "before.png", tmp_path / "stray.png")
    assert shots.compare(tmp_path / "before.png", tmp_path / "button.png")
    assert not shots.compare(tmp_path / "before.png", tmp_path / "taller.png")  # only blank space added
    assert shots.compare(tmp_path / "missing.png", tmp_path / "same.png")


def test_the_comment_shows_before_and_after_only_for_what_changed():
    text = shots.comment(["admin"], ["training"], ["dashboard", "settings"], before_ok=True)
    # Before above after, not side by side.
    assert "Before (master):\n\n![admin before](RAW/before/admin.png)\n\nAfter (this pull request):\n\n![admin after](RAW/admin.png)" in text
    assert "|" not in text
    assert "**training** (new page)" in text and "RAW/before/training" not in text
    assert "Looks the same as on master: dashboard, settings." in text
    assert "RAW/dashboard" not in text
    assert "No page looks different" in shots.comment([], [], ["dashboard"], before_ok=True)
    assert "couldn't be shown" in shots.comment([], ["admin"], [], before_ok=False)


def test_each_changed_area_gets_its_own_box(tmp_path, draw):
    draw(tmp_path / "before.png", 400, 300)
    # A button top left, and one far away.
    draw(tmp_path / "after.png", 400, 300, [(10, 10, 60, 30, BLUE), (300, 250, 380, 290, BLUE)])
    boxes = shots.changed_boxes(tmp_path / "before.png", tmp_path / "after.png")
    assert boxes == [(10, 10, 60, 30), (300, 250, 380, 290)]
    shots.mark(tmp_path / "after.png", boxes)
    assert shots.pixel(tmp_path / "after.png", 4, 4) == shots.MARK  # the box sits just outside the change
    assert shots.pixel(tmp_path / "after.png", 6, 6) == shots.MARK  # 3 pixels wide
    assert shots.pixel(tmp_path / "after.png", 7, 7) == (255, 255, 255)
    assert shots.pixel(tmp_path / "after.png", 200, 150) == (255, 255, 255)  # nothing drawn elsewhere


def test_a_page_that_grew_is_boxed_from_where_it_changed(tmp_path, draw):
    draw(tmp_path / "before.png", 300, 200)
    draw(tmp_path / "after.png", 300, 260, [(20, 210, 280, 250, BLUE)])  # a new card at the bottom
    assert shots.changed_boxes(tmp_path / "before.png", tmp_path / "after.png") == [(20, 210, 280, 250)]


def test_each_picture_says_which_branch_it_is_from(tmp_path, monkeypatch, draw):
    draw(tmp_path / "after.png", 300, 200)
    shots.title(tmp_path / "after.png", "After: feature/x (abc1234)")
    assert shots.size(tmp_path / "after.png") == (300, 240)  # a strip above: the page itself untouched
    assert shots.pixel(tmp_path / "after.png", 299, 239) == (255, 255, 255)
    assert shots.pixel(tmp_path / "after.png", 299, 0) == (32, 33, 36)
    monkeypatch.setenv("GITHUB_HEAD_REF", "feature/x")
    monkeypatch.setenv("GITHUB_BASE_REF", "master")
    monkeypatch.setenv("PR_HEAD_SHA", "abc1234def")
    assert shots.where() == "feature/x (abc1234)"
    assert shots.where("HEAD").startswith("master (")


def test_after_the_pictures_another_event_loop_can_run(tmp_path, draw):
    draw(tmp_path / "a.png", 10, 10)
    shots.size(tmp_path / "a.png")
    shots.close_browser()
    import asyncio
    assert asyncio.run(asyncio.sleep(0, "free")) == "free"
