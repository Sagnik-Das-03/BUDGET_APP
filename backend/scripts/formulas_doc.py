"""Writes docs/formulas.md: how each number on the Dashboard is worked out,
taken from the code itself, so it can't drift from what the app does.

For each formula it takes the description next to the code (the docstring, or
the /** */ comment in TypeScript), the current value of every setting it uses
(the constants it names and its defaults), and a fingerprint of its code. The
backend tests (tests/test_formulas_doc.py) write the doc again and fail when
it changed, so a change to a formula shows up in the doc in the same pull
request, with the list of formulas whose code changed: check their
descriptions still say what the code does.

    cd backend && python scripts/formulas_doc.py
"""
import hashlib
import importlib
import inspect
import re
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
DOC = ROOT / "docs" / "formulas.md"
sys.path.insert(0, str(BACKEND))

CALC = "app.dashboard.calculations"
FORECAST = "app.dashboard.forecast"
FRONTEND = "frontend/src/lib/safeToSpend.ts"

# (section, [(title, where)]): where is "python.module:function" or "file.ts:function".
FORMULAS = [
    ("The month at a glance", [
        ("Income, spending, net savings and savings rate", f"{CALC}:totals"),
        ("Left and likely left", f"{FRONTEND}:leftOver"),
        ("Refunds", f"{CALC}:refund_categories"),
        ("Money moved between profiles", f"{CALC}:moved"),
        ("Highlights: top category, count, average a day", f"{CALC}:highlights"),
        ("Compared with before", f"{CALC}:period_comparison"),
        ("The same days before", "app.dashboard.ranges:same_days_before"),
        ("Each category compared with before", f"{CALC}:category_trends"),
    ]),
    ("Where the month is heading", [
        ("Expected spending", f"{FORECAST}:project"),
        ("How far off the forecast usually is", f"{FORECAST}:_accuracy"),
        ("Budgets heading over", f"{FORECAST}:_budgets"),
        ("Safe to spend today", f"{FRONTEND}:safeToSpend"),
    ]),
    ("Budget and envelopes", [
        ("The monthly budget", "app.dashboard.goal_math:income_base"),
        ("What a goal comes to", "app.dashboard.goal_math:goal_amount"),
        ("Envelopes and safe to spend", "app.dashboard.envelopes:view"),
        ("Unspent each month", "app.dashboard.envelopes:_unspent"),
        ("An envelope set from what you spend", "app.dashboard.envelope_sets:from_spending"),
    ]),
    ("Needs attention", [
        ("Unusual spending", "app.dashboard.unusual:unusual"),
        ("Budget alerts", "app.dashboard.goal_math:budget_alerts"),
        ("Savings goal", "app.dashboard.goal_math:savings_goal_progress"),
        ("Unusually large, for the AI's summary", "app.dashboard.insights:detect_anomalies"),
    ]),
    ("Patterns", [
        ("Steady or swinging categories", "app.dashboard.insights:category_volatility"),
        ("Suggested budgets", "app.dashboard.goal_math:budget_suggestions"),
        ("Needs and wants", "app.dashboard.insights:essential_vs_discretionary"),
        ("A few big purchases or many small ones", "app.dashboard.insights:spend_concentration"),
        ("Saving streak", "app.dashboard.insights:savings_streak"),
        ("Which days the spending falls on", "app.dashboard.insights:spending_pattern"),
        ("The spending calendar's usual day", "app.dashboard.days:_usual"),
    ]),
    ("Bills and other repeats", [
        ("Monthly", "app.dashboard.recurring:find"),
        ("Every three months or once a year", "app.dashboard.recurring:find_occasional"),
    ]),
    ("Your own KPIs", [
        ("What a formula can use", f"{CALC}:kpi_variables"),
        ("Shown as a percentage", "app.dashboard.kpi_formula:is_share"),
        ("How a formula is worked out", "app.dashboard.kpi_formula:evaluate"),
    ]),
]

SETTING = re.compile(r"\b[A-Z][A-Z0-9_]{2,}\b")


def _fingerprint(code: str) -> str:
    return hashlib.sha256(code.replace("\r\n", "\n").encode()).hexdigest()[:10]


def _python(where: str) -> tuple[str, list[str], str, str]:
    module_name, name = where.split(":")
    module = importlib.import_module(module_name)
    function = getattr(module, name)
    code = inspect.getsource(function)
    settings = []
    for word in dict.fromkeys(SETTING.findall(code)):
        value = getattr(module, word, None)
        if isinstance(value, (int, float, str)) and not isinstance(value, bool):
            settings.append(f"`{word}` = {value!r}")
    for parameter in inspect.signature(function).parameters.values():
        if isinstance(parameter.default, (int, float)) and not isinstance(parameter.default, bool):
            settings.append(f"`{parameter.name}` = {parameter.default!r}")
    path = Path(inspect.getsourcefile(function)).resolve().relative_to(ROOT).as_posix()
    return inspect.getdoc(function) or "", settings, f"{path}, `{name}`", _fingerprint(code)


def _typescript(where: str) -> tuple[str, list[str], str, str]:
    path, name = where.split(":")
    text = (ROOT / path).read_text(encoding="utf-8").replace("\r\n", "\n")
    # The comment right before it: one that doesn't run on past a "*/".
    found = re.search(rf"/\*\*((?:(?!\*/).)*)\*/\n(export function {name}\b.*?\n\}}\n)", text, re.DOTALL)
    if not found:
        raise LookupError(f"No /** */ comment before `export function {name}` in {path}.")
    doc = "\n".join(line.strip().removeprefix("*").strip() for line in found[1].strip().splitlines())
    return doc, [], f"{path}, `{name}`", _fingerprint(found[2])


def render() -> str:
    out = ["# How the numbers are worked out", "",
           "Written from the code by `backend/scripts/formulas_doc.py`: don't edit it here.",
           "To change a description, change the docstring (or `/** */` comment) next to",
           "the formula. The backend tests write this file again and fail when it changed.", ""]
    for section, entries in FORMULAS:
        out += [f"## {section}", ""]
        for title, where in entries:
            doc, settings, source, fingerprint = (_typescript if where.split(":")[0].endswith(".ts") else _python)(where)
            out += [f"### {title}", "", doc, ""]
            if settings:
                out += ["Settings: " + ", ".join(settings) + ".", ""]
            out += [f"<sub>{source} · code {fingerprint}</sub>", ""]
    return "\n".join(out)


def changed(before: str, after: str) -> list[str]:
    """The titles whose part of the doc differs."""
    def parts(text: str) -> dict[str, str]:
        found = re.split(r"^### (.+)$", text.replace("\r\n", "\n"), flags=re.MULTILINE)
        return dict(zip(found[1::2], found[2::2]))
    old, new = parts(before), parts(after)
    return [title for title in new if old.get(title) != new[title]] + [title for title in old if title not in new]


def write() -> list[str]:
    """Writes the doc if it changed; returns what changed."""
    before = DOC.read_text(encoding="utf-8") if DOC.exists() else ""
    after = render()
    if before.replace("\r\n", "\n") == after:
        return []
    DOC.write_text(after, encoding="utf-8", newline="\n")
    return changed(before, after) or ["the heading"]


if __name__ == "__main__":
    what = write()
    print("Written; changed: " + ", ".join(what) if what else "Already up to date.")
