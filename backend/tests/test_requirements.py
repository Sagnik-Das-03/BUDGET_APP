"""pdfplumber is installed without what it asks for (requirements-nodeps.txt):
every place that installs the app's packages has to install that file too,
with --no-deps, or PDF imports stop working there."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALL = re.compile(r"pip.* install .*requirements\.txt")


def test_every_install_also_installs_pdfplumber_without_its_extras():
    places = [*ROOT.glob(".github/workflows/*.yml"), ROOT / "Dockerfile", *ROOT.glob("*.bat"), ROOT / "README.md"]
    installing = [p for p in places if INSTALL.search(p.read_text(encoding="utf-8"))]
    assert len(installing) >= 5  # tests, pages, screenshots, Dockerfile, run.bat
    for path in installing:
        text = path.read_text(encoding="utf-8")
        assert re.search(r"install .*--no-deps -r (backend/)?requirements-nodeps\.txt", text), path.name
    build = (ROOT / "installer/build.py").read_text(encoding="utf-8")
    assert '"--no-deps"' in build and 'requirements("requirements-nodeps.txt")' in build


def test_pdfplumber_is_only_in_the_no_deps_file():
    def names(name):
        return {line.split("==")[0].strip().lower() for line in (ROOT / "backend" / name).read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.startswith("#")}
    assert names("requirements-nodeps.txt") == {"pdfplumber"}
    assert "pdfminer.six" in names("requirements.txt")
    assert not names("requirements.txt") & {"pdfplumber", "pillow", "pypdfium2"}
    assert "pillow" not in names("requirements-dev.txt")  # the screenshots use the browser instead
