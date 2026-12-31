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


def _pins(path):
    """name -> version for each `name==version` line (extras like [standard] dropped)."""
    pins = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if "==" in line and not line.startswith("#"):
            name, version = line.split("#")[0].split("==")
            pins[re.sub(r"\[.*\]", "", name).strip().lower()] = version.strip()
    return pins


# Held back on the phone, each for the reason next to it in android/app/requirements.txt:
# PyYAML has C code, so pip there only takes Chaquopy's own Android build, which
# lags PyPI; newer google-auth needs cryptography, whose Chaquopy build is old.
PHONE_HELD = {"pyyaml", "google-auth"}


def test_phone_has_the_desktops_versions():
    """The phone runs the same backend code, so every package both lists have
    must be at the same version. Dependabot only bumps backend/requirements.txt:
    when it does, android/app/requirements.txt has to follow, and for pydantic,
    pydantic-core rebuilt for Android (android/app/wheels/README.md)."""
    desktop = _pins(ROOT / "backend/requirements.txt")
    phone = _pins(ROOT / "android/app/requirements.txt")
    assert {"fastapi", "pydantic", "sqlalchemy", "uvicorn"} <= phone.keys() & desktop.keys()
    wrong = {name: (phone[name], desktop[name]) for name in phone.keys() & desktop.keys() - PHONE_HELD
             if phone[name] != desktop[name]}
    assert not wrong, f"phone, desktop: {wrong}"


def test_phone_pydantic_core_is_the_one_pydantic_asks_for_and_was_built():
    import importlib.metadata as metadata

    phone = _pins(ROOT / "android/app/requirements.txt")
    core = phone["pydantic-core"]
    if metadata.version("pydantic") == phone["pydantic"]:  # what the backend tests installed
        assert f"pydantic-core=={core}" in metadata.requires("pydantic")
    wheels = [p.name for p in (ROOT / "android/app/wheels").glob("pydantic_core-*.whl")]
    # One per phone chip the app is built for: real phones and the emulator.
    assert sorted(wheels) == [f"pydantic_core-{core}-cp313-cp313-android_24_{abi}.whl" for abi in ("arm64_v8a", "x86_64")]
