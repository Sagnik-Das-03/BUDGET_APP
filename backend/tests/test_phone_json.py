"""The JSON the phone's Python hands its Kotlin screens (PyHost.kt reads it
with PhoneJson.kt) keeps the shape the Kotlin side expects. The samples in
android/app/src/test/resources/phone_json/ are written from the real Python
here, and the phone's unit tests (PhoneJsonTest.kt) read the same files: a
renamed or dropped key fails one side or the other, not the phone at run time.

Rewrite the samples after a deliberate change:
    WRITE_PHONE_JSON=1 python -m pytest tests/test_phone_json.py
"""
import json
import os
import subprocess
import sys

import pytest

from tests.android_host import ROOT

SAMPLES = ROOT / "android" / "app" / "src" / "test" / "resources" / "phone_json"
pytestmark = [pytest.mark.skipif(not (ROOT / "android").is_dir(), reason="no Android project in this checkout"),
              pytest.mark.xdist_group("phone")]

_OUTPUTS = """
import json, os, sys
sys.path[:0] = [r"{root}/backend", r"{root}/android/app/src/main/python"]
os.environ.update(BUDGET_TRACKER_HOME=r"{home}", READ_ONLY_MODE="true")
sys.dont_write_bytecode = True
import server, viewers, traffic, quick_add
from app.phone_link import host
from tests.android_host import FakeSheets, readers, tabs
fake = FakeSheets(tabs())
viewers.GoogleSheetsService = lambda key_text: fake
viewers.Readers.take(readers())
viewers.refresh_all()
traffic.record("192.168.1.20", "Mozilla/5.0 (Linux; Android 14) Chrome/130.0", "Asha-HDFC")
print(json.dumps({{
    "status": json.loads(viewers.status_json()),
    "traffic": json.loads(traffic.traffic_json()),
    "quick_profiles": json.loads(quick_add.profiles_json("Asha")),
    "desktop_link": json.loads(host.status_json()),
}}))
"""


def _shape(value):
    """Keys and kinds, not values: a list by its first item."""
    if isinstance(value, dict):
        return {k: _shape(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_shape(value[0])] if value else []
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, (int, float)):
        return "number"
    return "null" if value is None else type(value).__name__


@pytest.fixture(scope="module")
def outputs(tmp_path_factory):
    home = tmp_path_factory.mktemp("phone")
    code = _OUTPUTS.format(root=ROOT.as_posix(), home=home.as_posix())
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


@pytest.mark.parametrize("name", ["status", "traffic", "quick_profiles", "desktop_link"])
def test_the_kotlin_samples_match_what_python_writes(outputs, name):
    sample = SAMPLES / f"{name}.json"
    if os.environ.get("WRITE_PHONE_JSON"):
        sample.write_text(json.dumps(outputs[name], indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    assert outputs[name], f"{name}: nothing to compare, the made-up data has none"
    assert _shape(json.loads(sample.read_text(encoding="utf-8"))) == _shape(outputs[name]), (
        f"{name}.json no longer matches the phone's Python: check PhoneJson.kt still reads it, then rewrite the "
        "samples (see this file's docstring)")
