"""scripts/release.py: what it refuses before tagging, and how it reads the
built app's signature and version."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)

TAGS = ["v1.9", "v1.62", "v1.63", "not-a-version"]
READY = dict(branch="master", dirty=False, head="abc", remote="abc", tag="v1.64", tags=TAGS, notes="Net worth.")


def test_a_ready_master_passes():
    assert release.problems(**READY) == []


def test_only_the_next_version():
    # v1.64 after v1.63 (numbers, not text: v1.9 is older), or v2.0.
    assert release.is_next("v1.64", TAGS) and release.is_next("v2.0", TAGS)
    for tag in ("v1.63", "v1.65", "v1.10", "v2.1", "1.64", "v1.64.1"):
        assert not release.is_next(tag, TAGS), tag
    assert release.is_next("v1.0", [])


def test_each_unready_state_is_refused():
    for change, word in [({"branch": "fix/x"}, "master"), ({"dirty": True}, "uncommitted"),
                         ({"remote": "def"}, "GitHub"), ({"tag": "v1.63"}, "v1.63"), ({"notes": " \n"}, "empty")]:
        found = release.problems(**{**READY, **change})
        assert len(found) == 1 and word in found[0], (change, found)


def test_reads_the_signature_and_version():
    signer = ("Signer #1 certificate DN: CN=Budget Tracker\n"
              f"Signer #1 certificate SHA-256 digest: {release.CERT_SHA256}\n"
              "Signer #1 certificate SHA-1 digest: 00ff\n")
    assert release.cert_of(signer) == release.CERT_SHA256
    assert release.cert_of("DOES NOT VERIFY") is None
    badging = "package: name='com.budgettracker' versionCode='479' versionName='1.63' platformBuildVersionName='15'"
    assert release.version_name_of(badging) == "1.63"
    assert release.version_name_of("") is None


def test_gradle_is_called_by_its_whole_path():
    # By its bare name, Windows didn't find it when v1.64 was released.
    assert release.GRADLEW.is_absolute() and release.GRADLEW.is_file()
