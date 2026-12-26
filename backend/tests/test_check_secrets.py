"""scripts/check_secrets.py, which GitHub runs on every change: it must catch
key files, key text and the owner's private words, and pass ordinary code."""
import importlib.util
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_secrets", ROOT / "scripts" / "check_secrets.py")
check_secrets = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_secrets)

FAKE_KEY = "-----BEGIN PRIVATE KEY-----\\n" + "A" * 64


def _repo(tmp_path, monkeypatch, files: dict[str, str]) -> str:
    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       cwd=tmp_path, check=True, capture_output=True)
    git("init", "-q")
    (tmp_path / "README.md").write_text("start\n")
    git("add", "-A")
    git("commit", "-q", "-m", "start")
    base = subprocess.run(["git", "rev-parse", "HEAD"], cwd=tmp_path, capture_output=True, text=True).stdout.strip()
    for name, text in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text)
    git("add", "-A")
    git("commit", "-q", "-m", "change")
    monkeypatch.chdir(tmp_path)
    return base


def test_ordinary_code_and_the_key_marker_alone_pass(tmp_path, monkeypatch):
    base = _repo(tmp_path, monkeypatch, {
        "app.py": 'MARKER = "-----BEGIN PRIVATE KEY-----"\nprint("hello")\n', ".env.example": "GOOGLE_SHEET_ID=\n"})
    assert check_secrets.problems(base) == []


def test_key_files_and_key_text_are_caught(tmp_path, monkeypatch):
    base = _repo(tmp_path, monkeypatch, {
        "backend/.env": "X=1\n", "backend/data/me.db": "x", "key.json": f'{{"private_key": "{FAKE_KEY}"}}\n',
        "conf.py": 'API = "AIza' + "b" * 35 + '"\n'})
    found = check_secrets.problems(base)
    assert found == ["backend/.env: a key or private data file", "backend/data/me.db: a key or private data file",
                     "conf.py: a Google API key", "key.json: a private key"]


def test_private_words_come_from_the_environment_and_are_never_printed(tmp_path, monkeypatch, capsys):
    base = _repo(tmp_path, monkeypatch, {"notes.md": "write to someone.private@example.invalid\n"})
    monkeypatch.setenv("PRIVATE_PATTERNS", "nobody-else\nsomeone\\.private@")
    monkeypatch.setattr("sys.argv", ["check_secrets.py", base])
    assert check_secrets.main() == 1
    out = capsys.readouterr().out
    assert "notes.md: private data" in out and "someone.private" not in out
