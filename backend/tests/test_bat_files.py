"""In a .bat file, `echo a > b` writes "a" to a file named b instead of
printing it. A `>` meant as text in a message must be written `^>`."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ECHO = re.compile(r"^\s*@?\(?\s*echo[\s.]", re.I)
# A bare > (or >>) followed by a word: a file name, not nul or a %VARIABLE%/"quoted" path.
BARE_REDIRECT = re.compile(r"(?<![\^>])>>?\s*(?!nul\b)[A-Za-z]", re.I)


def bat_files():
    return [p for p in ROOT.rglob("*.bat")
            if not {"node_modules", ".venv", "build", ".gradle"} & set(p.parts)]


def test_messages_never_redirect_to_a_file_by_mistake():
    found = [f"{p.relative_to(ROOT)}:{n}: {line.strip()}"
             for p in bat_files()
             for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1)
             if ECHO.match(line) and BARE_REDIRECT.search(line)]
    assert bat_files() and not found, "\n".join(found)


def test_the_check_catches_a_bare_greater_than():
    assert BARE_REDIRECT.search("echo use tools.bat > Start with Windows.")
    assert not BARE_REDIRECT.search("echo use tools.bat ^> Start with Windows.")
    assert not BARE_REDIRECT.search('echo done >> "%LOG%"')
    assert not BARE_REDIRECT.search("echo done >nul")
