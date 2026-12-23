"""users_registry.yaml is the only map from profile names to their files."""
import threading

import pytest

from app.security import user_registry
from app.security.user_registry import UserRegistry


def test_changes_from_many_threads_are_all_kept(tmp_path):
    """Sheets sync and requests change it at the same time; each change
    reads the whole file and writes it back, so without a lock one is lost."""
    registry = UserRegistry(tmp_path / "registry.yaml")
    names = [f"p{i}" for i in range(40)]
    threads = [threading.Thread(target=registry.add_user, args=(n, f"{n}.db")) for n in names]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(u["username"] for u in registry.list_users()) == sorted(names)


def test_a_crash_while_writing_leaves_the_old_file_whole(tmp_path, monkeypatch):
    registry = UserRegistry(tmp_path / "registry.yaml")
    registry.add_user("Asha", "asha.db")

    def power_cut(*args, **kwargs):
        raise OSError("power cut")
    monkeypatch.setattr(user_registry.os, "replace", power_cut)
    with pytest.raises(OSError):
        registry.add_user("Ravi", "ravi.db")
    assert [u["username"] for u in registry.list_users()] == ["Asha"]
