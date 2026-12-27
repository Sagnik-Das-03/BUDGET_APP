"""scripts/record_demo.py: the website demo's recording."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import record_demo  # noqa: E402
import screenshots  # noqa: E402

CASES = json.loads((ROOT / "frontend" / "src" / "test" / "demoKeys.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("path", "key"), CASES)
def test_answers_are_saved_under_the_key_the_demo_looks_up(path, key):
    # The same cases as frontend/src/test/demo.test.ts.
    assert record_demo.key_of("GET", "http://127.0.0.1:8765" + path) == key


def test_a_recording_that_names_this_computers_user_or_folders_is_refused():
    words = record_demo.private_words()
    assert str(Path.home()) in words
    for leak in (str(Path.home() / "budget.db"), Path.home().name.upper()):
        with pytest.raises(screenshots.Refused):
            record_demo.check_private(json.dumps({"path": leak}), words)  # as JSON, backslashes doubled


def test_a_recording_of_made_up_data_passes():
    record_demo.check_private(json.dumps({"rows": [{"merchant": "Blinkit", "amount": 450}]}), record_demo.private_words())


def test_the_recording_uses_the_guarded_throwaway_copy():
    # Never a server of its own: only screenshots.throwaway(), with its checks.
    source = (ROOT / "scripts" / "record_demo.py").read_text(encoding="utf-8")
    assert "s.throwaway(" in source
    assert "Popen" not in source and "BUDGET_TRACKER_HOME" not in source
