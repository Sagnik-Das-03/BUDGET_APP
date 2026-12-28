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
