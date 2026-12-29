"""Evaluates custom KPI formulas like "income - savings - investment".

A formula is parsed with Python's ast module and walked by hand, allowing only
numbers, known variable names, + - * /, unary minus and parentheses - never
eval(), attribute access, calls or anything else - so a formula typed into
Settings can't run code. Variables are the period's totals (income, expenses,
net) plus one per category group, named by the group's key.
"""
import ast
import math
import operator
from typing import Optional

from app.core.errors import ShownError

_BINOPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
_UNARY = {ast.USub: operator.neg, ast.UAdd: operator.pos}
MAX_LENGTH = 300


class FormulaError(ShownError):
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


def _money_power(node: ast.AST) -> Optional[int]:
    """1 for an amount, 0 for an amount divided by an amount. None for a plain
    number, which can be either (income - 5000, savings / income - 0.2)."""
    if isinstance(node, ast.Name):
        return 1
    if isinstance(node, ast.UnaryOp):
        return _money_power(node.operand)
    if isinstance(node, ast.BinOp):
        left, right = _money_power(node.left), _money_power(node.right)
        if left is None and right is None:
            return None
        if isinstance(node.op, ast.Mult):
            return (left or 0) + (right or 0)
        if isinstance(node.op, ast.Div):
            return (left or 0) - (right or 0)
        return max(p for p in (left, right) if p is not None)
    return None


def is_share(formula: str) -> bool:
    """Whether it already divides money by money, like savings / income."""
    return _money_power(_parse(formula)) == 0


def validate(formula: str, names: set[str]) -> None:
    """Raises FormulaError unless the formula would evaluate with these names.
    Division by zero is allowed here: it depends on the period's data, so it is
    reported per evaluation instead of blocking the save."""
    try:
        _walk(_parse(formula), {n: 1.0 for n in names})
    except FormulaError as e:
        if e.text != "Division by zero":
            raise


def evaluate(formula: str, variables: dict[str, float]) -> tuple[Optional[float], Optional[str]]:
    """A formula uses numbers, + - * /, brackets and the names kpi_variables()
    gives (income, expenses, net, and each group by its key), like
    "income - savings - investment", for the period shown. Returns (value,
    None) or (None, reason), such as dividing by zero this period - never
    raises, so one broken KPI can't take down the rest of the dashboard."""
    try:
        value = _walk(_parse(formula), variables)
        return (value, None) if math.isfinite(value) else (None, "The result is too large")
    except FormulaError as e:
        return None, e.text
