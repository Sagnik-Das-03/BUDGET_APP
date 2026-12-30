"""Writes docs/api.md (every endpoint) and docs/settings.md (every setting in
.env), taken from the code, so they can't drift from what the app does.

Each endpoint is listed under its file with the first paragraph of its
docstring; each setting with its default and the comment above it in
app/core/config.py. The backend tests (tests/test_reference_doc.py) write
both again and fail when they changed: commit the new files with the change.

    cd backend && python scripts/reference_doc.py
"""
import ast
import inspect
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
API_DOC = ROOT / "docs" / "api.md"
SETTINGS_DOC = ROOT / "docs" / "settings.md"
CONFIG = BACKEND / "app" / "core" / "config.py"
sys.path.insert(0, str(BACKEND))

HEAD = "<!-- Written by backend/scripts/reference_doc.py from the code: don't edit by hand. -->\n\n"


def _first_sentence(doc: str | None) -> str:
    text = " ".join(inspect.cleandoc(doc or "").split("\n\n")[0].split())
    sentence = re.match(r"(.+?[.!?])(\s|$)", text)
    return (sentence.group(1) if sentence else text).replace("|", "\\|")


def described(endpoint) -> str:
    """Its docstring's first sentence, or else its name in words ("restore account")."""
    return _first_sentence(endpoint.__doc__) or endpoint.__name__.replace("_", " ").strip().capitalize()


def endpoints() -> list:
    """(path, route) of every endpoint listed: /api/... and /health."""
    from app.core.features import app_routes
    from app.main import app
    return [(p, r) for p, r in app_routes(app.routes) if getattr(r, "endpoint", None) is not None
            and set(getattr(r, "methods", None) or ()) - {"HEAD", "OPTIONS"} and (p.startswith("/api") or p == "/health")]


def render_api() -> str:
    groups: dict[str, list[tuple[str, str, str]]] = {}
    for path, route in endpoints():
        methods = sorted(m for m in route.methods if m not in ("HEAD", "OPTIONS"))
        endpoint = route.endpoint
        where = endpoint.__module__.replace(".", "/") + ".py"
        groups.setdefault(where, []).append((" ".join(methods), path, described(endpoint)))
    out = [HEAD, "# API\n\n",
           "Every endpoint of the backend, by the file it is in. Most need a login (the\n",
           "`budget_session` cookie); `app/core/features.yaml` turns some off on the phone.\n",
           f"{sum(len(v) for v in groups.values())} endpoints in {len(groups)} files.\n"]
    for where in sorted(groups):
        out.append(f"\n## `backend/{where}`\n\n| Method | Path | What it does |\n|---|---|---|\n")
        for method, path, what in sorted(groups[where], key=lambda r: (r[1], r[0])):
            out.append(f"| {method} | `{path}` | {what} |\n")
    return "".join(out)


def _settings() -> list[tuple[str, str, str, str]]:
    """(name, type, default, comment) for each field of Settings, in order."""
    source = CONFIG.read_text(encoding="utf-8")
    lines = source.splitlines()
    cls = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == "Settings")
    found = []
    for node in cls.body:
        if not (isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name)):
            continue
        comment, i = [], node.lineno - 2
        while i >= 0 and lines[i].strip().startswith("#"):
            comment.insert(0, lines[i].strip().lstrip("#").strip())
            i -= 1
        default = ast.get_source_segment(source, node.value) if node.value is not None else ""
        found.append((node.target.id, ast.get_source_segment(source, node.annotation), default,
                      " ".join(comment).replace("|", "\\|")))
    return found


def render_settings() -> str:
    out = [HEAD, "# Settings\n\n",
           "What `.env` can set, next to `backend/` (or in the data folder of the installed\n",
           "app). Names are matched in any case: `SYNC_INTERVAL_SECONDS=60` sets\n",
           "`sync_interval_seconds`. Leave a line out to keep its default.\n\n",
           "| Setting | Type | Default | What it does |\n|---|---|---|---|\n"]
    for name, kind, default, comment in _settings():
        out.append(f"| `{name.upper()}` | {kind} | `{default}` | {comment} |\n")
    return "".join(out)


def write() -> list[str]:
    """Writes both again; the files that changed."""
    changed = []
    for doc, text in ((API_DOC, render_api()), (SETTINGS_DOC, render_settings())):
        old = doc.read_text(encoding="utf-8") if doc.exists() else ""
        if old.replace("\r\n", "\n") != text:
            doc.write_text(text, encoding="utf-8", newline="\n")
            changed.append(doc.relative_to(ROOT).as_posix())
    return changed


if __name__ == "__main__":
    print("\n".join(f"Wrote {f}" for f in write()) or "Both are up to date.")
