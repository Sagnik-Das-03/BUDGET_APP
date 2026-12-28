"""The phone app's lock can be skipped for automated testing, on a test build
only (android/.../MainActivity.kt testSkipsLock). A release build must never
read the marker file."""
import re

from tests.android_host import ROOT

ACTIVITY = ROOT / "android/app/src/main/java/com/sd/budgetdashboard/MainActivity.kt"


def test_the_lock_is_only_ever_skipped_on_a_test_build():
    source = ACTIVITY.read_text(encoding="utf-8")
    reads = [line.strip() for line in source.splitlines() if re.search(r"File\(.*TEST_SKIP_LOCK", line)]
    assert reads and all(re.search(r"BuildConfig\.DEBUG &&", line) for line in reads), reads
    assert source.count("testSkipsLock()") == 2  # defined once, asked once: at the start of authenticate()


def test_a_test_build_is_its_own_app_never_the_signed_one():
    """Installing a test build must never replace the signed app or reach its data."""
    gradle = (ROOT / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    debug = re.search(r"\bdebug \{(.*?)\n        \}", gradle, re.S)
    assert debug and 'applicationIdSuffix = ".test"' in debug.group(1)
    assert "applicationIdSuffix" not in gradle.replace(debug.group(0), "")  # the release keeps its own name
    name = (ROOT / "android/app/src/debug/res/values/strings.xml").read_text(encoding="utf-8")
    assert "Budget Tracker (test)" in name
    for icon in ("ic_launcher", "ic_launcher_round"):  # its own icon, with a TEST band
        assert "ic_launcher_test_foreground" in (ROOT / f"android/app/src/debug/res/mipmap-anydpi-v26/{icon}.xml").read_text(encoding="utf-8")
