import json
import os
from pathlib import Path


class JsonFile:
    """A small file swapped in whole, so a crash never leaves half of one."""

    def __init__(self, path: Path, empty: dict):
        self.path, self.empty = path, empty

    def read(self) -> dict:
        return json.loads(self.path.read_text("utf-8")) if self.path.exists() else json.loads(json.dumps(self.empty))

    def write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(data), "utf-8")
        os.replace(temporary, self.path)
