"""scripts/release_windows.bat with a stand-in for gh: when it publishes, when
it only asks for the file, and when it does nothing."""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(os.name != "nt", reason="a Windows script")

# What GitHub knows is files in the folder: released, attached, running.
GH = r"""@echo off
echo %*>> "%STATE%\calls.txt"
if "%1 %2"=="release view" (
    if not exist "%STATE%\released" exit /b 1
    if exist "%STATE%\attached" echo BudgetTracker-Setup.exe
    exit /b 0
)
if "%1 %2"=="release create" (type nul> "%STATE%\running" & exit /b 0)
if "%1 %2"=="workflow run" (type nul> "%STATE%\running" & exit /b 0)
if "%1 %2"=="run list" (if exist "%STATE%\running" echo 4711)
if "%1 %2"=="run watch" (if exist "%STATE%\broken" exit /b 1)
exit /b 0
"""


@pytest.fixture
def repo(tmp_path):
    folder, state, tools = tmp_path / "repo", tmp_path / "state", tmp_path / "bin"
    for d in (folder / "scripts", folder / ".github" / "workflows", state, tools):
        d.mkdir(parents=True)
    shutil.copy(ROOT / "scripts" / "release_windows.bat", folder / "scripts")
    (folder / ".github" / "workflows" / "installer.yml").write_text("name: installer\n")
    (tools / "gh.cmd").write_text(GH.replace("\n", "\r\n"), newline="")
    me = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    for args in (["init", "-q"], ["add", "."], [*me, "commit", "-qm", "x"], [*me, "tag", "-a", "v9.1", "-m", "v9.1"]):
        subprocess.run(["git", *args], cwd=folder, check=True, capture_output=True)
    # Windows' own tools first: Git's find.exe would search the whole disk instead.
    path = [str(tools), str(Path(os.environ["SystemRoot"]) / "System32"), str(Path(shutil.which("git")).parent)]
    env = {**os.environ, "STATE": str(state), "PATH": ";".join(path)}

    def run():
        # Through stdin, so its own command line has no "/c" (see the script's start).
        out = subprocess.run(["cmd", "/q"], cwd=folder, env=env, capture_output=True, text=True, timeout=60,
                             input="call scripts\\release_windows.bat\n\nexit %errorlevel%\n")
        calls = (state / "calls.txt").read_text().splitlines() if (state / "calls.txt").exists() else []
        return out.returncode, out.stdout, [" ".join(c.split()[:2]) for c in calls]
    return folder, state, run


def test_it_publishes_the_tag_and_waits_for_the_file(repo):
    _, _, run = repo
    code, out, calls = run()
    assert code == 0 and "releases/latest/download/BudgetTracker-Setup.exe" in out, out
    assert "release create" in calls and calls[-1] == "run watch" and "workflow run" not in calls


def test_a_release_the_phone_app_made_gets_the_file_added(repo):
    _, state, run = repo
    (state / "released").touch()
    code, out, calls = run()
    assert code == 0 and "workflow run" in calls and "release create" not in calls, out


def test_it_joins_work_already_going_on(repo):
    _, state, run = repo
    (state / "released").touch()
    (state / "running").touch()
    code, out, calls = run()
    assert code == 0 and "workflow run" not in calls and calls[-1] == "run watch", out


def test_nothing_to_do_when_the_file_is_there(repo):
    _, state, run = repo
    (state / "released").touch()
    (state / "attached").touch()
    code, out, calls = run()
    assert code == 0 and "already in it" in out and set(calls) == {"release view"}, out


def test_a_failed_try_is_not_called_published(repo):
    _, state, run = repo
    (state / "broken").touch()
    code, out, _ = run()
    assert code == 1 and "nothing was attached" in out and "Published." not in out, out


def test_it_refuses_untagged_or_changed_code_before_asking_github(repo):
    folder, _, run = repo
    (folder / ".github" / "workflows" / "installer.yml").write_text("changed\n")
    code, out, calls = run()
    assert code == 1 and "uncommitted" in out and not calls, out
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qam", "y"], cwd=folder, check=True)
    code, out, calls = run()
    assert code == 1 and "no version tag" in out and not calls, out
