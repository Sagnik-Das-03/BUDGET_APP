"""scripts/check_pr_description.py: a pull request says what changed and how
it was tested, and the template's placeholders are filled in."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_pr_description", ROOT / "scripts" / "check_pr_description.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

GOOD = """## What changed
- Refunds lower spending instead of counting as income.

## How it was tested
- Full backend suite, 648 passed, plus two new tests.

🤖 Generated with Claude Code
"""


def test_a_filled_in_description_passes():
    assert check.problems(GOOD) == []
    assert check.problems(GOOD.replace("\n", "\r\n")) == []


def test_a_missing_or_empty_section_fails():
    assert check.problems("") == ['The description has no "## What changed" section.',
                                  'The description has no "## How it was tested" section.']
    assert check.problems("## What changed\nRefunds lower spending now, not income.\n\n## How it was tested\n\n") == [
        '"## How it was tested" is empty: say it in a sentence or a few bullets.']


def test_the_untouched_template_fails():
    template = (ROOT / ".github" / "pull_request_template.md").read_text(encoding="utf-8")
    assert check.problems(template)
