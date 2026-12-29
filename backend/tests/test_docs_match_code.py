"""The docs (README, docs/*.md and the code explorer page) name files,
settings, API endpoints and functions. Each must still exist, so a change
that renames or removes one fails here and fixes its docs in the same pull
request, instead of the docs going stale until someone notices."""
import re
import subprocess
from pathlib import Path

import pytest

from app.core.features import app_routes
from app.main import app

ROOT = Path(__file__).resolve().parents[2]
DOCS = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "backend/docs").glob("*.md")), ROOT / "frontend/public/docs/index.html"]
# Made when the app is installed, built or run, never committed.
# backend/data and backend/models: where the app keeps its data and AI models when
# run from the code folder (app/core/paths.py, config.py).
MADE_LATER = ("backend/.env", "backend/data", "backend/models", "frontend/dist", "installer/out/",
              "docs/versions.json", "docs/repo.json")
CODE_DIRS = ("backend/app", "backend/scripts", "frontend/src", "frontend/vite.config.ts", "android/app/src/main",
             "android/app/build.gradle.kts", "scripts", "installer", ".github", ".env.example", "docker-compose.yml",
             "docker-compose.dev.yml", "Dockerfile", "run.bat")
CODE_SUFFIXES = {".py", ".ts", ".tsx", ".kt", ".kts", ".yml", ".yaml", ".bat", ".ps1", ".iss", ".example", ""}


def _ignored(path: str) -> bool:
    """A path git ignores (backend/.venv, frontend/node_modules, ...): made on
    each computer, there on this one and not on GitHub's."""
    # Asked as a file and as a folder: ".venv/" in a .gitignore only matches a
    # folder, and git can't tell what a path that isn't here would be.
    return any(subprocess.run(["git", "check-ignore", "-q", p], cwd=ROOT).returncode == 0
               for p in (path, path.rstrip("/") + "/"))


def _code() -> str:
    found = []
    for rel in CODE_DIRS:
        place = ROOT / rel
        files = [place] if place.is_file() else [p for p in place.rglob("*") if p.is_file()] if place.exists() else []
        found += [p.read_text(encoding="utf-8", errors="ignore") for p in files
                  if p.suffix in CODE_SUFFIXES and "node_modules" not in p.parts and "build" not in p.parts]
    return "\n".join(found)


CODE = _code()
PLACEHOLDERS = {"THIS_PART"}  # .../spreadsheets/d/THIS_PART/edit
# Not a pattern like backend/tests/test_<figure>.py.
PATH = re.compile(r"(?<![\w/.-])((?:backend|frontend|android|scripts|installer|docs|\.github)/[\w./-]*[\w/])(?![\w<*./-])")
NAME = re.compile(r"\b([A-Z][A-Z0-9]*_[A-Z0-9_]{2,})\b")
ENDPOINT = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE) (/api/[\w/{}.-]*\w[}]?)")
CALL = re.compile(r"\b([a-z][a-z0-9_]*)\.([a-z_][a-z0-9_]*)\(\)")


def _text(doc: Path) -> str:
    return doc.read_text(encoding="utf-8")


def _prose(doc: Path) -> str:
    """Without the page's own scripts, where accounts.slice() is JavaScript."""
    return re.sub(r"<script[\s\S]*?</script>", "", _text(doc))


@pytest.mark.parametrize("doc", DOCS, ids=lambda d: d.relative_to(ROOT).as_posix())
def test_every_file_named_exists(doc):
    def there(p: str) -> bool:
        # A path git ignores counts as made later: on this computer it may be
        # there when GitHub's has none. docs/cli.md's commands run from backend/.
        if p.startswith(MADE_LATER) or _ignored(p) or _ignored(f"backend/{p}"):
            return True
        return (ROOT / p).exists() or (ROOT / "backend" / p).exists()
    gone = sorted({p for p in PATH.findall(_text(doc)) if not there(p)})
    assert not gone, f"{doc.name} names files that don't exist: {gone}"


@pytest.mark.parametrize("doc", DOCS, ids=lambda d: d.relative_to(ROOT).as_posix())
def test_every_setting_named_exists(doc):
    text = _text(doc)
    own = set(re.findall(r"\bconst ([A-Z][A-Z0-9_]+)", text))  # the explorer page's own script
    # A setting in .env is matched in any case (LITE_LLM_MODELS_DIR is lite_llm_models_dir in config.py).
    gone = sorted({n for n in NAME.findall(text) if n not in CODE and n.lower() not in CODE and n not in own and n not in PLACEHOLDERS})
    assert not gone, f"{doc.name} names settings or constants the code no longer has: {gone}"


def _route_pattern(path: str) -> re.Pattern:
    return re.compile("^" + re.sub(r"\\\{[^}]*\\\}", r"[^/]+", re.escape(path)) + "$")


ROUTES = [(m, _route_pattern(p)) for p, r in app_routes(app.routes) for m in getattr(r, "methods", ()) or ()]


@pytest.mark.parametrize("doc", DOCS, ids=lambda d: d.relative_to(ROOT).as_posix())
def test_every_endpoint_named_exists(doc):
    gone = sorted({f"{m} {p}" for m, p in ENDPOINT.findall(_text(doc))
                   if not any(m == rm and pat.match(re.sub(r"\{[^}]*\}", "x", p)) for rm, pat in ROUTES)})
    assert not gone, f"{doc.name} names endpoints the app doesn't have: {gone}"


MODULES = {p.stem: p for p in (ROOT / "backend/app").rglob("*.py")}


@pytest.mark.parametrize("doc", DOCS, ids=lambda d: d.relative_to(ROOT).as_posix())
def test_every_function_named_exists(doc):
    """`module.function()` where module is one of the app's Python files."""
    gone = sorted({f"{m}.{f}()" for m, f in CALL.findall(_prose(doc)) if m in MODULES
                   and not re.search(rf"^\s*(?:async\s+)?def {f}\b|^\s*{f}\s*=|^class {f}\b|^\s+def {f}\b",
                                     MODULES[m].read_text(encoding="utf-8"), re.M)})
    assert not gone, f"{doc.name} names functions that don't exist: {gone}"


def test_no_ai_model_is_named():
    """Each AI task uses only the model the admin picked (Admin page): the docs
    name none, so they never suggest one or go stale when models change."""
    named = re.compile(r"\b(Qwen|SmolLM|Gemma|Llama|Phi-\d|Mistral|DeepSeek)", re.I)
    found = {doc.name: sorted(set(named.findall(_text(doc)))) for doc in DOCS if named.search(_text(doc))}
    assert not found, f"the docs name AI models: {found}"


def test_the_readme_layout_lists_every_app_folder():
    readme = _text(ROOT / "README.md")
    layout = readme[readme.index("### Project layout"):readme.index("### Working on the frontend")]
    folders = sorted(p.name for p in (ROOT / "backend/app").iterdir() if p.is_dir() and not p.name.startswith("__"))
    missing = [f for f in folders if not re.search(rf"\b{f}/", layout)]
    assert not missing, f"README's Project layout doesn't list backend/app/{missing}: add a line saying what each holds"
