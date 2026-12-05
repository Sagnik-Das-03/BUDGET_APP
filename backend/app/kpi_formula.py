"""Evaluates custom KPI formulas like "income - savings - investment".

A formula is parsed with Python's ast module and walked by hand, allowing only
numbers, known variable names, + - * /, unary minus and parentheses - never
eval(), attribute access, calls or anything else - so a formula typed into
Settings can't run code. Variables are the period's totals (income, expenses,
net) plus one per category group, named by the group's key.
"""
import ast
import operator
from typing import Optional

_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_UNARY = {ast.USub: operator.neg, ast.UAdd: operator.pos}
MAX_LENGTH = 300


class FormulaError(ValueError):
    pass


def _parse(formula: str) -> ast.AST:
    text = (formula or "").strip()
    if not text:
        raise FormulaError("Formula is empty")
    if len(text) > MAX_LENGTH:
        raise FormulaError(f"Formula is longer than {MAX_LENGTH} characters")
    try:
        return ast.parse(text, mode="eval").body
    except SyntaxError as e:
        raise FormulaError(f"Can't read this formula near character {e.offset or '?'}") from e


def _walk(node: ast.AST, variables: dict[str, float]) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in variables:
            raise FormulaError(f'Unknown name "{node.id}"')
        return float(variables[node.id])
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left, right = _walk(node.left, variables), _walk(node.right, variables)
        if isinstance(node.op, ast.Div) and right == 0:
            raise FormulaError("Division by zero")
        return _BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_walk(node.operand, variables))
    raise FormulaError("Only numbers, names, + - * / and brackets are allowed")


def validate(formula: str, names: set[str]) -> None:
    """Raises FormulaError unless the formula would evaluate with these names.
    Division by zero is allowed here: it depends on the period's data, so it is
    reported per evaluation instead of blocking the save."""
    try:
        _walk(_parse(formula), {n: 1.0 for n in names})
    except FormulaError as e:
        if str(e) != "Division by zero":
            raise


def evaluate(formula: str, variables: dict[str, float]) -> tuple[Optional[float], Optional[str]]:
    """Returns (value, None) or (None, reason) - never raises, so one broken
    KPI can't take down the rest of the dashboard."""
    try:
        return round(_walk(_parse(formula), variables), 2), None
    except FormulaError as e:
        return None, str(e)
