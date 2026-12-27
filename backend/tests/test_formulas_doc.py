"""docs/formulas.md follows the code: running the tests writes it again, and
fails when that changed it, so the new doc goes in the same pull request."""
import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("formulas_doc", Path(__file__).resolve().parents[1] / "scripts" / "formulas_doc.py")
formulas_doc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(formulas_doc)


def test_the_formulas_doc_follows_the_code():
    changed = formulas_doc.write()
    if changed:
        pytest.fail("docs/formulas.md was out of date, and is now written again: commit it. Changed: "
                    + ", ".join(changed) + ". Check each description still says what its code does.")


def test_a_changed_formula_is_named():
    before = "# Doc\n\n### Savings rate\n\nnet / income\n\n### Left\n\nincome - spending\n"
    after = before.replace("net / income", "net / (income + moved in)")
    assert formulas_doc.changed(before, after) == ["Savings rate"]
    assert formulas_doc.changed(before, before.replace("\n", "\r\n")) == []


def test_every_formula_is_described():
    for section, entries in formulas_doc.FORMULAS:
        for title, where in entries:
            assert f"### {title}\n\n" in formulas_doc.render(), title
    assert "\n\n\n<sub>" not in formulas_doc.render(), "a formula without a description"
