"""What each AI feature tells its model lives in app/llm/prompts/*.md: every
file is used, every one the code asks for exists, each says where it is used
(a comment that is never sent), and both apps ship them."""
import re
from pathlib import Path

import pytest

from app.llm import prompts
from app.llm.prompts import prompt as written

APP = Path(__file__).resolve().parents[1] / "app"
ASKED = {m for f in APP.rglob("*.py") for m in re.findall(r'written\("(\w+)"', f.read_text(encoding="utf-8"))}
FILES = {p.stem for p in prompts.HERE.glob("*.md")}


def test_every_file_is_used_and_every_one_asked_for_exists():
    assert ASKED == FILES


@pytest.mark.parametrize("name", sorted(FILES))
def test_each_says_where_it_is_used_and_that_is_never_sent(name):
    raw = (prompts.HERE / f"{name}.md").read_text(encoding="utf-8")
    assert raw.lstrip().startswith("<!--") and "app/" in raw.split("-->")[0]
    values = {v: "X" for v in re.findall(r"\$\{(\w+)\}", raw)}
    sent = written(name, **values)
    assert "<!--" not in sent and "${" not in sent and sent == sent.strip()


def test_a_value_left_out_is_an_error_not_a_blank():
    with pytest.raises(KeyError):
        written("ask_answer")
    assert written("ask_answer", name="Demo").startswith("The user's name is Demo.")


def test_the_setup_and_the_phone_take_them():
    from tests.test_installed import installer_build
    files = installer_build().app_files()
    assert {f"backend/app/llm/prompts/{n}.md" for n in FILES} <= set(files)
    gradle = (APP.parents[1] / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    assert '"**/*.md"' not in gradle  # the phone copies all of backend/app but what it leaves out
