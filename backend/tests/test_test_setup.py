"""How the tests themselves run."""
import re
from pathlib import Path

HERE = Path(__file__).parent


def test_every_file_that_starts_a_simulated_phone_runs_in_the_phone_group():
    """A simulated phone is a process of its own: with every other worker busy
    it timed out now and then. Its tests share one worker (pytest.ini)."""
    starting = [p for p in HERE.glob("test_*.py") if 'with_name("android_host.py")' in p.read_text(encoding="utf-8")]
    assert {p.name for p in starting} >= {"test_phone_link.py", "test_android_host.py"}
    for path in starting:
        assert 'xdist_group("phone")' in path.read_text(encoding="utf-8"), path.name
    assert re.search(r"--dist loadgroup", (HERE.parent / "pytest.ini").read_text(encoding="utf-8"))


def test_each_test_has_its_own_keys_folder(tmp_path):
    from app.security import credentials_crypto
    assert credentials_crypto.CREDENTIALS_DIR == tmp_path / "credentials"


def test_each_test_starts_with_no_profile_opened_by_name():
    """conftest's _profile_engines_apart: an earlier test's profile file,
    still on disk, would otherwise answer for the same name here."""
    from app.core import db
    assert db._other_engines == {}
