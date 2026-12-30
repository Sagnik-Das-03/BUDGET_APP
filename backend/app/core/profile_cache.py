"""What All profiles works out from each profile, kept until that profile's
file changes (app/api/account_view.py).

All profiles opens every profile of the account and runs a dozen queries in
each, on every load and every range picked, though most profiles haven't
changed since the last look. Here each profile's part is kept under what it
was worked out from: the file's own change counter (SQLite adds one at every
commit, in its header), its size and time, the same for a -wal file next to
it, and today's date. Any write, from this app, a sync or the phone link,
changes the counter, so nothing stale is ever shown; a new day starts over.
What isn't in the file (names, colours, tags, sync state) is never kept."""
import copy
import threading
from datetime import date
from typing import Callable, TypeVar

from app.core import db

T = TypeVar("T")
MOST = 500  # parts kept in all; past it, it starts over (a few profiles x ranges never get there)

_lock = threading.Lock()
_kept: dict[tuple, tuple[tuple, object]] = {}


def _state(db_file: str) -> tuple:
    path = db._db_path_for(db_file)
    out = []
    for f in (path, path.with_name(path.name + "-wal")):
        try:
            st = f.stat()
        except OSError:
            out.append(None)
            continue
        counter = b""
        if f == path:
            with open(f, "rb") as h:
                counter = h.read(28)[24:28]  # the file change counter (sqlite.org/fileformat.html)
        out.append((counter, st.st_size, st.st_mtime_ns))
    return (*out, date.today())


def kept(db_file: str, what: tuple, work_out: Callable[[], T]) -> T:
    """work_out()'s answer for this profile and `what` (the range, ...), from
    the last time if the file hasn't changed since. A copy each time: a caller
    changing it changes nothing kept."""
    state, key = _state(db_file), (db_file, *what)
    with _lock:
        found = _kept.get(key)
    if found and found[0] == state:
        return copy.deepcopy(found[1])
    value = work_out()
    if _state(db_file) == state:  # not written to while it was worked out
        with _lock:
            if len(_kept) >= MOST:
                _kept.clear()
            _kept[key] = (state, copy.deepcopy(value))
    return value


def forget() -> None:
    with _lock:
        _kept.clear()
