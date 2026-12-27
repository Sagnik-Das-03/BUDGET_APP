"""The phone runs pydantic 1 (android/app/build.gradle.kts), which refuses
min_length/max_length on a list when the class is made: the phone's server
then can't start at all. Lists use app.core.pydantic_compat.list_field."""
import ast
from pathlib import Path

APP = Path(__file__).resolve().parent.parent / "app"


def test_no_list_field_uses_the_pydantic_2_only_length_names():
    found = []
    for path in APP.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(node, ast.AnnAssign) and isinstance(node.value, ast.Call)):
                continue
            kind = ast.unparse(node.annotation)
            call = node.value.func
            if (kind.startswith(("list[", "List[", "Optional[list", "set[")) and isinstance(call, ast.Name) and call.id == "Field"
                    and any(k.arg in ("min_length", "max_length") for k in node.value.keywords)):
                found.append(f"{path.relative_to(APP)}:{node.lineno}")
    assert not found, f"use list_field(min_len=, max_len=) here, or the phone app can't start: {found}"
