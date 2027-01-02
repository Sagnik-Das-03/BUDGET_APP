"""What each AI feature tells its model, one Markdown file each in this folder,
to read and change apart from the code.

A file is sent as written, less a leading <!-- comment --> that says where it
is used. ${name} marks a value put in when it's asked (string.Template): one
left out is an error, never a blank."""
import re
from functools import lru_cache
from pathlib import Path
from string import Template

HERE = Path(__file__).resolve().parent
_NOTE = re.compile(r"\A\s*<!--.*?-->\s*", re.DOTALL)


@lru_cache(maxsize=None)
def _template(name: str) -> Template:
    return Template(_NOTE.sub("", (HERE / f"{name}.md").read_text(encoding="utf-8")).strip())


def prompt(file: str, /, **values: object) -> str:
    return _template(file).substitute({k: str(v) for k, v in values.items()})
