"""Fails if a pull request's description doesn't say what changed and how it
was tested (CLAUDE.md asks for both). GitHub runs it when a pull request is
opened or its description is edited (.github/workflows/pr-description.yml).

The description needs:
- a "## What changed" section and a "## How it was tested" section, each
  with some words in it, not just the heading;
- no unfilled placeholder ("TODO", "TBD", "<describe ...>").

Usage: python check_pr_description.py   (reads the PR_BODY environment variable)
Standard library only."""
import os
import re
import sys

SECTIONS = ("What changed", "How it was tested")
MIN_WORDS = 5
PLACEHOLDER = re.compile(r"\bTODO\b|\bTBD\b|<describe[^>]*>", re.IGNORECASE)


def _section(body: str, title: str) -> str | None:
    """The text under "## title", up to the next heading of that level or higher."""
    found = re.search(rf"^##\s+{re.escape(title)}\s*$(.*?)(?=^#{{1,2}}\s|\Z)", body, re.IGNORECASE | re.MULTILINE | re.DOTALL)
    return found.group(1) if found else None


def problems(body: str) -> list[str]:
    body = (body or "").replace("\r\n", "\n")
    found = []
    for title in SECTIONS:
        text = _section(body, title)
        if text is None:
            found.append(f'The description has no "## {title}" section.')
        elif len(re.findall(r"\w+", re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL))) < MIN_WORDS:
            found.append(f'"## {title}" is empty: say it in a sentence or a few bullets.')
    if PLACEHOLDER.search(body):
        found.append("The description still has a placeholder (TODO, TBD or <describe ...>).")
    return found


def main() -> int:
    found = problems(os.environ.get("PR_BODY", ""))
    for problem in found:
        print(f"::error::{problem}")
    if not found:
        print("The description says what changed and how it was tested.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
