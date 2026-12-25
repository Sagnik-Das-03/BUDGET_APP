"""The Settings page's check for a suggested KPI you already have
(frontend/src/lib/formulaKey.ts), run as-is under Node."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
ESBUILD = FRONTEND / "node_modules" / ".bin" / ("esbuild.cmd" if shutil.which("cmd") else "esbuild")
pytestmark = pytest.mark.skipif(not (shutil.which("node") and ESBUILD.exists()), reason="no Node or esbuild here")


def keys(*formulas: str) -> list[str]:
    js = subprocess.run([str(ESBUILD), str(FRONTEND / "src/lib/formulaKey.ts"), "--format=cjs", "--log-level=error"],
                        capture_output=True, text=True, check=True).stdout
    run = f"const m = {{exports: {{}}}}; (function (module, exports) {{ {js} }})(m, m.exports);" \
          f"console.log(JSON.stringify({json.dumps(list(formulas))}.map(m.exports.formulaKey)))"
    return json.loads(subprocess.run(["node", "-e", run], capture_output=True, text=True, check=True).stdout)


def test_the_same_sum_in_another_order_is_the_same_kpi():
    a, b, c, d = keys("income - savings - investment - expenses", "income - expenses - savings - investment",
                      "income - savings", "savings - income")
    assert a == b
    assert c != d  # what is taken away still matters


def test_other_formulas_compare_as_written():
    a, b, c = keys("( emi + insurance ) / income", "( emi + insurance ) / income", "income / ( emi + insurance )")
    assert a == b != c
