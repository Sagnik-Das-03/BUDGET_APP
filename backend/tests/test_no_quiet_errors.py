"""Every `except Exception` in the app leaves a trace: it logs, raises again,
reports through the sync cycle (`failed`), prints to whoever runs the tool,
or says on its line why it stays quiet (`# quiet: <why>`). A failure caught
and dropped otherwise looks like "it just didn't work", with nothing in the
log to say why."""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
LEAVES_A_TRACE = {"debug", "info", "warning", "error", "exception", "critical", "failed", "print", "print_exc"}


def _broad(handler: ast.ExceptHandler) -> bool:
    kinds = handler.type.elts if isinstance(handler.type, ast.Tuple) else [handler.type]
    return handler.type is None or any(isinstance(k, ast.Name) and k.id in ("Exception", "BaseException") for k in kinds)


def _traced(handler: ast.ExceptHandler) -> bool:
    for node in ast.walk(ast.Module(body=handler.body, type_ignores=[])):
        if isinstance(node, ast.Raise):
            return True
        if isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in LEAVES_A_TRACE:
                return True
    return False


def _quiet_ones(root: Path = APP) -> list[str]:
    found = []
    for path in sorted(root.rglob("*.py")):
        source = path.read_text(encoding="utf-8")
        lines = source.splitlines()
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ExceptHandler) and _broad(node) and not _traced(node) \
                    and "# quiet:" not in lines[node.lineno - 1]:
                found.append(f"{path.relative_to(root).as_posix()}:{node.lineno}")
    return found


def test_no_failure_is_dropped_without_a_trace():
    assert _quiet_ones() == [], "log it (logger.warning(..., exc_info=True)) or say why not: `except Exception:  # quiet: <why>`"


def test_the_check_sees_a_quiet_one_and_lets_the_rest_pass(tmp_path):
    (tmp_path / "x.py").write_text(
        "try:\n    pass\nexcept Exception:\n    pass\n"                                   # dropped: line 3
        "try:\n    pass\nexcept Exception:  # quiet: nothing to do\n    pass\n"          # says why
        "try:\n    pass\nexcept Exception:\n    log.warning('x', exc_info=True)\n"       # logged
        "try:\n    pass\nexcept ValueError:\n    pass\n",                                # a narrow one
        encoding="utf-8")
    assert _quiet_ones(tmp_path) == ["x.py:3"]
