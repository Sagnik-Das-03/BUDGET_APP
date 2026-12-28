"""The real-phone suite only ever uses the test app, never the signed one
(tests/test_real_phone.py; a test build's own package: android/app/build.gradle.kts)."""
import re

from tests import test_real_phone
from tests.android_host import ROOT


def test_the_phone_suite_uses_the_test_app_only():
    gradle = (ROOT / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    signed = re.search(r'applicationId = "([^"]+)"', gradle).group(1)
    assert test_real_phone.PACKAGE == signed + ".test"
    for path in ("backend/tests/test_real_phone.py", "scripts/phone_test.py"):
        source = (ROOT / path).read_text(encoding="utf-8")
        # the signed app's name only ever as part of the test app's
        assert not re.search(re.escape(signed) + r"(?!\.test)", source), path
    assert "app-debug.apk" in (ROOT / "scripts/phone_test.py").read_text(encoding="utf-8")  # installs the test build only
