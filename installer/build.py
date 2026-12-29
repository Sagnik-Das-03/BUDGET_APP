"""Puts together what the Windows setup file installs: the app, the built
website and a Python of its own, so nobody has to install anything first.

    cd frontend && npm ci && npm run build
    py -3.13 installer/build.py                  -> installer/out/app
    ISCC installer/budget-tracker.iss            -> installer/out/BudgetTracker-Setup.exe

GitHub does all of it, and tries the result, in .github/workflows/installer.yml.
Only files git knows are copied, so no data, key or .env of this computer can
end up in it."""
import hashlib
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "installer" / "out"
APP = OUT / "app"
PYTHON = "3.13.17"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
PYTHON_SHA256 = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
# requirements.txt is what runs the app (the tests' tools are in requirements-dev.txt).
# The local AI's runtime goes in; its models are gigabytes, so they're added
# from the Admin page (app/llm/models_store.py).
GOOGLE_APIS = ("sheets.v4.json", "drive.v3.json")


def python_zip() -> Path:
    path = OUT / f"python-{PYTHON}.zip"
    if not path.exists():
        with urllib.request.urlopen(PYTHON_URL, timeout=120) as answer:
            path.write_bytes(answer.read())
    if hashlib.sha256(path.read_bytes()).hexdigest() != PYTHON_SHA256:
        path.unlink()
        sys.exit("The Python download isn't the expected file.")
    return path


def requirements(name: str = "requirements.txt") -> list[str]:
    lines = [line.split("#")[0].strip() for line in (ROOT / "backend" / name).read_text(encoding="utf-8").splitlines()]
    return [line for line in lines if line]


def app_files() -> list[str]:
    out = subprocess.run(["git", "ls-files", "-z", "backend/app", "backend/.env.example"],
                         cwd=ROOT, capture_output=True, check=True).stdout
    return [name for name in out.decode("utf-8").split("\0") if name]


def version() -> str:
    """As frontend/vite.config.ts: "v1.60" on a tag, "v1.60+3" three commits later."""
    tag = subprocess.run(["git", "describe", "--tags", "--match", "v*"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    return re.sub(r"-(\d+)-g[0-9a-f]+$", r"+\1", tag) or "v0.0"


def main() -> None:
    if sys.version_info[:2] != (3, 13) or sys.platform != "win32":
        sys.exit("Run this with Python 3.13 on Windows: the packages must match the Python inside.")
    if not (ROOT / "frontend" / "dist" / "index.html").exists():
        sys.exit("Build the website first: cd frontend, npm ci, npm run build")
    OUT.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(APP, ignore_errors=True)

    python = APP / "python"
    with zipfile.ZipFile(python_zip()) as z:
        z.extractall(python)
    # This Python looks only where this file says: never at another one's packages.
    (python / "python313._pth").write_text("python313.zip\n.\nLib\\site-packages\n..\\backend\n", encoding="ascii")
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--only-binary=:all:",
                    "--target", str(python / "Lib" / "site-packages"), *requirements()], check=True)
    # Without what they ask for: see requirements-nodeps.txt.
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--only-binary=:all:",
                    "--no-deps", "--target", str(python / "Lib" / "site-packages"), *requirements("requirements-nodeps.txt")], check=True)
    shutil.rmtree(python / "Lib" / "site-packages" / "bin", ignore_errors=True)  # commands with this computer's paths

    # Google's descriptions of all its services, 100 MB: the app uses these two (app/sheets/adapter.py).
    for f in (python / "Lib/site-packages/googleapiclient/discovery_cache/documents").iterdir():
        if f.name not in GOOGLE_APIS:
            f.unlink()

    for name in app_files():
        (APP / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, APP / name)
    shutil.copytree(ROOT / "frontend" / "dist", APP / "frontend" / "dist")
    # Tells app/core/config.py to keep the data in %LOCALAPPDATA%\BudgetTracker.
    # Its first line is the version app/core/updater.py compares with GitHub's.
    (APP / "installed.txt").write_text(f"{version()}\nYour data is in %LOCALAPPDATA%\\BudgetTracker, not here.\n", encoding="utf-8")
    # Compiled now, so the first start isn't slow.
    subprocess.run([str(python / "python.exe"), "-m", "compileall", "-q", "--invalidation-mode", "unchecked-hash",
                    str(APP / "backend"), str(python / "Lib")], check=True)
    size = sum(f.stat().st_size for f in APP.rglob("*") if f.is_file())
    print(f"{APP}: {size / 1e6:.0f} MB")


if __name__ == "__main__":
    main()
