"""scripts/copy_data_out.py: the code folder's data copied to the installed
app's folder, every file checked, nothing in the code folder changed, and
nothing ever written over. Temporary folders only."""
import hashlib
import importlib.util
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("copy_data_out", ROOT / "scripts" / "copy_data_out.py")
cdo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cdo)


def made_up_backend(root: Path) -> Path:
    backend = root / "backend"
    data = backend / "data"
    (data / "profiles").mkdir(parents=True)
    con = sqlite3.connect(data / "profiles" / "made-up.db")
    con.execute("CREATE TABLE transactions (id INTEGER PRIMARY KEY, description TEXT)")
    con.executemany("INSERT INTO transactions (description) VALUES (?)", [(f"row {i}",) for i in range(50)])
    con.commit()
    con.close()
    (data / "keys").mkdir()
    (data / "keys" / ".credentials_key").write_bytes(b"made-up key")
    (data / "logs").mkdir()
    (data / "logs" / "keeper.log").write_text("big")
    (backend / ".env").write_text("APP_PORT=8000\nAPP_HOST=127.0.0.1\nSHARE_ON_WIFI=false\n# APP_PORT=1\n")
    model = backend / "models" / "tiny"
    model.mkdir(parents=True)
    (model / "Tiny.litertlm").write_bytes(b"LITERTLM model")
    (model / "Tiny.litertlm_1_2.xnnpack_cache").write_bytes(b"cache")
    return backend


def fingerprint(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(folder.rglob("*")) if p.is_file()}


def test_everything_is_copied_and_checked_and_the_code_folder_is_untouched(tmp_path):
    backend = made_up_backend(tmp_path)
    before = fingerprint(backend)
    home = tmp_path / "LocalAppData" / "BudgetTracker"
    done = cdo.copy_out(backend, home)
    assert fingerprint(backend) == before  # nothing changed or deleted in the code folder
    assert done == {"data": 2, ".env": 1, "models": 1}
    con = sqlite3.connect(home / "data" / "profiles" / "made-up.db")
    assert con.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] == 50
    con.close()
    assert (home / "data" / "keys" / ".credentials_key").read_bytes() == b"made-up key"
    assert not (home / "data" / "logs").exists()  # logs stay: big, and made again
    assert (home / "models" / "tiny" / "Tiny.litertlm").exists()
    assert not list((home / "models").rglob("*xnnpack_cache"))  # caches are made again
    env = (home / ".env").read_text().splitlines()
    assert env[0].startswith("# APP_PORT=8000") and env[1].startswith("# APP_HOST=") and env[2] == "SHARE_ON_WIFI=false"
    assert env[3] == "# APP_PORT=1"  # already off: left as it was
    assert not [p for p in home.parent.iterdir() if p.name.startswith("BudgetTracker-copying-")]


def test_it_never_writes_over_an_installed_apps_data(tmp_path):
    backend = made_up_backend(tmp_path)
    home = tmp_path / "BudgetTracker"
    (home / "data").mkdir(parents=True)
    (home / "data" / "users_registry.yaml").write_text("theirs")
    with pytest.raises(cdo.Refused, match="already holds files"):
        cdo.copy_out(backend, home)
    assert (home / "data" / "users_registry.yaml").read_text() == "theirs"


def test_a_failed_copy_leaves_nothing_half_done(tmp_path, monkeypatch):
    backend = made_up_backend(tmp_path)
    before = fingerprint(backend)
    home = tmp_path / "BudgetTracker"
    monkeypatch.setattr(cdo, "_sha", lambda p: str(p))  # every copy "differs"
    with pytest.raises(cdo.Refused, match="didn't match"):
        cdo.copy_out(backend, home)
    assert not home.exists() and list(tmp_path.iterdir()) == [tmp_path / "backend"]
    assert fingerprint(backend) == before


def test_it_refuses_while_the_app_runs(monkeypatch):
    monkeypatch.delenv("BUDGET_TRACKER_HOME", raising=False)
    monkeypatch.setattr(cdo, "running", lambda: [8000])
    monkeypatch.setattr(cdo, "copy_out", lambda *a: pytest.fail("copied while the app ran"))
    with pytest.raises(cdo.Refused, match="Close the app first"):
        cdo.main([])


def test_it_refuses_another_data_folder(monkeypatch):
    monkeypatch.setenv("BUDGET_TRACKER_HOME", "somewhere")
    with pytest.raises(cdo.Refused, match="BUDGET_TRACKER_HOME"):
        cdo.main([])


def test_install_reruns_itself_with_the_code_folders_python(monkeypatch, tmp_path):
    # v1.68: started with `py`, the install step had no pydantic.
    monkeypatch.delenv("BUDGET_TRACKER_HOME", raising=False)
    monkeypatch.setattr(cdo, "in_venv", lambda: False)
    real_rerun = cdo.rerun_in_venv
    ran = []
    monkeypatch.setattr(cdo, "rerun_in_venv", lambda argv: ran.append(argv) or 0)
    monkeypatch.setattr(cdo, "copy_out", lambda *a: pytest.fail("copied before switching Python"))
    assert cdo.main(["--install"]) == 0 and ran == [["--install"]]
    with pytest.raises(cdo.Refused, match="No "):
        real_rerun([], python=tmp_path / "missing" / "python.exe")


def test_install_again_after_a_copy_does_not_copy_twice(monkeypatch, tmp_path):
    monkeypatch.delenv("BUDGET_TRACKER_HOME", raising=False)
    monkeypatch.setattr(cdo, "in_venv", lambda: True)
    monkeypatch.setattr(cdo, "running", lambda: [])
    home = tmp_path / "BudgetTracker"
    (home / "data").mkdir(parents=True)
    monkeypatch.setattr(cdo, "target_home", lambda: home)
    monkeypatch.setattr(cdo, "copy_out", lambda *a: pytest.fail("copied over existing data"))
    installed = []
    monkeypatch.setattr(cdo, "install", lambda: installed.append(True))
    assert cdo.main(["--install"]) == 0 and installed == [True]
    monkeypatch.setattr(cdo, "copy_out", lambda *a: (_ for _ in ()).throw(cdo.Refused("already holds files")))
    with pytest.raises(cdo.Refused):  # without --install it still refuses
        cdo.main([])
