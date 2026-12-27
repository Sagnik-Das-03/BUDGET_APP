"""Builds the project's website into one folder, ready for GitHub Pages.

    py -3.13 scripts/build_site.py site-out [--recording demo-api.json]

    site-out/            the landing page (site/index.html) and its pictures
    site-out/demo/       the app, built to answer from recorded data
    site-out/code/       the code explorer (frontend/public/docs/index.html)

Without --recording, scripts/record_demo.py makes one first, from a throwaway
copy with made-up data. The site lives at /budget-tracker/ (the repo's name).
"""
import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"
BASE = "/budget-tracker/"
PICTURES = ["dashboard", "dashboard-dark", "transactions", "recurring", "phone-dashboard", "phone-transactions"]


def npm(*args: str) -> None:
    subprocess.run(["npm", *args], cwd=FRONTEND, check=True, shell=sys.platform == "win32")


def build(out: Path, recording: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "site", out)
    shutil.copy2(FRONTEND / "public" / "favicon.svg", out / "favicon.svg")
    (out / "screenshots").mkdir()
    for name in PICTURES:
        shutil.copy2(ROOT / "docs" / "screenshots" / f"{name}.png", out / "screenshots" / f"{name}.png")

    demo = out / "demo"
    npm("run", "build", "--", "--mode", "demo", "--base", f"{BASE}demo/", "--outDir", str(demo), "--emptyOutDir")
    shutil.copy2(recording, demo / "demo-api.json")
    # A page opened by its own address (/budget-tracker/demo/transactions):
    # Pages has no such file and shows 404.html, which is the app too.
    shutil.copy2(demo / "index.html", out / "404.html")

    code = out / "code"
    code.mkdir()
    explorer = (demo / "docs" / "index.html").read_text(encoding="utf-8")
    # Its version list sits beside it here; the parts read from a running app say they can't be read.
    explorer = explorer.replace("fetch('/docs/versions.json')", "fetch('versions.json')").replace('"/favicon.svg', '"../favicon.svg')
    (code / "index.html").write_text(explorer, encoding="utf-8")
    if (demo / "docs" / "versions.json").exists():
        shutil.copy2(demo / "docs" / "versions.json", code / "versions.json")
    shutil.rmtree(demo / "docs")
    (out / ".nojekyll").write_text("")
    print(f"Built the website into {out}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--recording", type=Path, help="answers from scripts/record_demo.py (made now if left out)")
    args = parser.parse_args()
    recording = args.recording
    if recording is None:
        recording = args.out.with_name("demo-api.json")
        subprocess.run([sys.executable, str(ROOT / "scripts" / "record_demo.py"), str(recording)], check=True)
    build(args.out.resolve(), recording)
    return 0


if __name__ == "__main__":
    sys.exit(main())
