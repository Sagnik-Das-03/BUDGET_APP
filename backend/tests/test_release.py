"""scripts/release.py: what it refuses before tagging, and how it reads the
built app's signature and version."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
release = importlib.util.module_from_spec(spec)
spec.loader.exec_module(release)

TAGS = ["v1.9", "v1.62", "v1.63", "not-a-version"]
READY = dict(branch="master", dirty=False, head="abc", remote="abc", tag="v1.64", tags=TAGS, notes="Net worth.")


def test_a_ready_master_passes():
    assert release.problems(**READY) == []


def test_only_the_next_version():
    # v1.64 after v1.63 (numbers, not text: v1.9 is older), or v2.0.
    assert release.is_next("v1.64", TAGS) and release.is_next("v2.0", TAGS)
    for tag in ("v1.63", "v1.65", "v1.10", "v2.1", "1.64", "v1.64.1"):
        assert not release.is_next(tag, TAGS), tag
    assert release.is_next("v1.0", [])


def test_each_unready_state_is_refused():
    for change, word in [({"branch": "fix/x"}, "master"), ({"dirty": True}, "uncommitted"),
                         ({"remote": "def"}, "GitHub"), ({"tag": "v1.63"}, "v1.63"), ({"notes": " \n"}, "empty")]:
        found = release.problems(**{**READY, **change})
        assert len(found) == 1 and word in found[0], (change, found)


def test_reads_the_signature_and_version():
    signer = ("Signer #1 certificate DN: CN=Budget Tracker\n"
              f"Signer #1 certificate SHA-256 digest: {release.CERT_SHA256}\n"
              "Signer #1 certificate SHA-1 digest: 00ff\n")
    assert release.cert_of(signer) == release.CERT_SHA256
    assert release.cert_of("DOES NOT VERIFY") is None
    badging = "package: name='com.budgettracker' versionCode='479' versionName='1.63' platformBuildVersionName='15'"
    assert release.version_name_of(badging) == "1.63"
    assert release.version_name_of("") is None


def test_a_test_build_is_never_released():
    signer = f"Signer #1 certificate SHA-256 digest: {release.CERT_SHA256}\n"
    signed = f"package: name='{release.signed_app_id()}' versionCode='545' versionName='1.68'"
    assert release.apk_problems(signer, signed, "v1.68") == []
    test_app = f"package: name='{release.signed_app_id()}.test' versionCode='545' versionName='1.68'"
    assert any("test build" in p for p in release.apk_problems(signer, test_app, "v1.68"))
    debuggable = signed + "\napplication-debuggable"
    assert any("debuggable" in p for p in release.apk_problems(signer, debuggable, "v1.68"))
    assert release.APK.parent.name == "release"  # only the release build's output is ever published


def test_gradle_is_called_by_its_whole_path():
    # By its bare name, Windows didn't find it when v1.64 was released.
    assert release.GRADLEW.is_absolute() and release.GRADLEW.is_file()


def run(monkeypatch, tmp_path, build, asked=None, extra=(), commands=None):
    """main() for v1.64 with git, the build and GitHub stood in for; what it
    asked git, in order (with whatever the build adds to `asked`)."""
    asked = [] if asked is None else asked
    notes = tmp_path / "notes.md"
    notes.write_text("Net worth.", encoding="utf-8")
    monkeypatch.setattr(release, "git", lambda *a: asked.append(a) or ("master" if a[0] == "branch" else ""))
    monkeypatch.setattr(release, "problems", lambda **_: [])
    monkeypatch.setattr(release, "build", build)
    commands = [] if commands is None else commands
    monkeypatch.setattr(release.subprocess, "run", lambda *a, **k: commands.append(a[0]) or release.subprocess.CompletedProcess(a, 0))
    monkeypatch.setattr(release.sys, "argv", ["release.py", "v1.64", "--notes", str(notes), *extra])
    try:
        release.main()
    except SystemExit:
        pass
    return [a[:2] for a in asked]


def test_a_failed_build_publishes_nothing(monkeypatch, tmp_path):
    # v1.64: the tag reached GitHub, then the build failed. Now the tag only
    # goes there once the app is built and checked.
    def broken(tag):
        release.stop(["The app isn't signed with the app's key."])

    asked = run(monkeypatch, tmp_path, broken)
    assert ("tag", "-a") in asked and ("tag", "-d") in asked
    assert not any(a[0] == "push" for a in asked)


def test_a_good_build_pushes_the_tag_after_it(monkeypatch, tmp_path):
    asked = []

    def good(tag):
        asked.append(("build",))
        return tmp_path / "app.apk"

    order = run(monkeypatch, tmp_path, good, asked)
    assert order.index(("tag", "-a")) < order.index(("build",)) < order.index(("push", "-q"))
    assert ("tag", "-d") not in order


def test_files_git_doesnt_keep_dont_count_as_uncommitted(monkeypatch):
    # The notes file in the repo folder made it refuse ("?? notes.md").
    asked = []
    monkeypatch.setattr(release, "git", lambda *a: asked.append(a) or "")
    assert release.dirty() is False
    assert "--untracked-files=no" in asked[0]


def test_a_dry_run_builds_and_checks_the_app_and_publishes_nothing(monkeypatch, tmp_path):
    asked, commands = [], []

    def good(tag):
        asked.append(("build", tag))
        return tmp_path / "app.apk"

    order = run(monkeypatch, tmp_path, good, asked, extra=["--dry-run"], commands=commands)
    assert order.index(("tag", "-a")) < order.index(("build", "v1.64")) < order.index(("tag", "-d"))  # tagged only while it builds
    assert not any(a[0] == "push" for a in order)
    assert not any("release" in c for c in commands)  # no GitHub release made or changed


def test_a_dry_run_that_fails_leaves_no_tag(monkeypatch, tmp_path):
    def broken(tag):
        release.stop(["The app shows version 1.63, not 1.64."])

    order = run(monkeypatch, tmp_path, broken, extra=["--dry-run"])
    assert ("tag", "-a") in order and ("tag", "-d") in order and not any(a[0] == "push" for a in order)


def test_a_dry_run_can_try_the_windows_setup_file_on_github(monkeypatch, tmp_path):
    commands = []
    run(monkeypatch, tmp_path, lambda tag: tmp_path / "app.apk", extra=["--dry-run", "--windows"], commands=commands)
    assert [c[1:] for c in commands] == [["workflow", "run", "installer.yml", "--ref", "master"]]


def test_windows_alone_is_refused(monkeypatch, tmp_path):
    built = []
    run(monkeypatch, tmp_path, lambda tag: built.append(tag), extra=["--windows"])
    assert built == []  # stopped before anything was tagged or built
