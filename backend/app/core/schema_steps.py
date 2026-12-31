"""Numbered upgrades for what app/core/db.py's automatic part can't do.

Opening a file adds the tables, columns and indexes the models have and the
file lacks. That can't rename or drop a column, change its type, or fix rows
already there. Those go here, as steps that run once per file, in order.

The file keeps how many have run in SQLite's own `PRAGMA user_version`; each
step runs in one transaction with that number, so a step that fails leaves
the file as it was. Before the first step that runs, a copy of the file is
kept next to it (`<file>.before-v<N>`).

Rules for a step:
- Append only: never reorder, change or remove one that was released.
- Make it harmless on a file that already has the new shape: a brand-new file
  is made from today's models and still runs every step once.
- Add a test with a file in the old shape (tests/test_schema_upgrades.py).
"""
from typing import Callable

from sqlalchemy.engine import Connection

STEPS: list[Callable[[Connection], None]] = []
