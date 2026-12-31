"""Type-checks the backend with pyright (basic mode, backend/pyrightconfig.json).

The 145 errors it found when this started (2026-12-31) are listed in
backend/type-check-known.txt, by file, kind and message: they are allowed.
Anything else fails, so new code is checked from the first line. When one of
the known ones is fixed, take it off the list with --write.

Run it with the Python that has the backend's packages (backend/.venv here):
pyright reads them from there.

    python scripts/type_check.py            # in CI and before a pull request
    python scripts/type_check.py --write    # after fixing known ones
"""
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
KNOWN = BACKEND / "type-check-known.txt"  # one line per error: not .json, which backend/.gitignore keeps out
PYRIGHT = "pyright@1.1.414"


def _errors() -> Counter:
    done = subprocess.run(["npx", "--yes", PYRIGHT, "--outputjson", "--pythonpath", sys.executable], cwd=BACKEND, capture_output=True, text=True,
                          encoding="utf-8", shell=sys.platform == "win32")
    try:
        report = json.loads(done.stdout)
    except ValueError:
        sys.exit(f"pyright didn't run:\n{done.stdout}\n{done.stderr}")
    if not report["summary"]["filesAnalyzed"]:
        sys.exit("pyright checked no files")
    found = Counter()
    for d in report["generalDiagnostics"]:
        if d["severity"] == "error":
            where = Path(d["file"]).resolve().relative_to(BACKEND).as_posix()
            found[f"{where}: [{d.get('rule', '')}] {d['message'].splitlines()[0]}"] += 1
    return found


def main() -> int:
    found = _errors()
    if "--write" in sys.argv:
        KNOWN.write_text("".join(f"{line}\n" for line in sorted(found.elements())), encoding="utf-8", newline="\n")
        print(f"{sum(found.values())} known errors written to {KNOWN.name}")
        return 0
    known = Counter(KNOWN.read_text(encoding="utf-8").splitlines())
    new, fixed = found - known, known - found
    for line in sorted(new.elements()):
        print(f"new: {line}")
    if fixed:
        print(f"{sum(fixed.values())} known errors are fixed: run with --write to take them off the list")
    print(f"pyright: {sum(found.values())} errors, {sum(known.values())} known, {sum(new.values())} new")
    return 1 if new or fixed else 0


if __name__ == "__main__":
    sys.exit(main())
