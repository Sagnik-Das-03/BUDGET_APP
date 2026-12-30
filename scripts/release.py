"""Publish a version: tag master, build the signed phone app, check it, and put
it in that tag's GitHub release. Publishing starts GitHub's work on the
Windows setup file (.github/workflows/installer.yml).

    py -3.13 scripts/release.py v1.64 --notes notes.md   tag and publish a new version
    py -3.13 scripts/release.py                          publish the tag this commit has again
    py -3.13 scripts/release.py v1.64 --notes notes.md --dry-run [--windows]

--dry-run does everything but publish: the checks, then the signed phone app
built and checked under the new version (tagged here only while it builds,
then untagged), and nothing pushed or published. --windows also starts the
Windows setup file's workflow on master (.github/workflows/installer.yml):
built, installed, updated and removed on a clean Windows, attached nowhere.

Stops before changing anything unless: on master, nothing uncommitted, the same
commit as GitHub's master, and the version is the next one after the last tag.
Then it builds the app and checks it: signed with the app's own key (or
phones refuse the update) and showing that version. Only then does the tag
go to GitHub, so a failed build publishes nothing. Standard library only."""
import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APK = ROOT / "android" / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"
# The app's signing certificate (public, not the key). A different one means
# the wrong key, and every installed phone app would refuse the update.
CERT_SHA256 = "d1a3fa57fe8d96622d79c4d8ec0cf3fad1a02db00fc7881105479b4977c19f1f"
GRADLEW = ROOT / "android" / "gradlew.bat"
VERSION = re.compile(r"^v(\d+)\.(\d+)$")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def gh() -> str:
    return shutil.which("gh") or str(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "GitHub CLI" / "gh.exe")


def version(tag: str) -> tuple[int, int] | None:
    found = VERSION.match(tag)
    return (int(found[1]), int(found[2])) if found else None


def is_next(tag: str, tags: list[str]) -> bool:
    """v1.64 after v1.63, or v2.0 after v1.x; not a gap, not a repeat."""
    new = version(tag)
    known = sorted(filter(None, map(version, tags)))
    if new is None:
        return False
    if not known:
        return True
    major, minor = known[-1]
    return new in ((major, minor + 1), (major + 1, 0))


def problems(*, branch: str, dirty: bool, head: str, remote: str, tag: str, tags: list[str], notes: str) -> list[str]:
    found = []
    if branch != "master":
        found.append(f"On {branch}: releases come from master.")
    if dirty:
        found.append("There are uncommitted changes: they would not be in the release.")
    if head != remote:
        found.append("master isn't the same commit as on GitHub: pull or push first.")
    if not is_next(tag, tags):
        last = max(tags, key=lambda t: version(t) or (0, 0), default="none")
        found.append(f"{tag} isn't the next version (the last one is {last}).")
    if not notes.strip():
        found.append("The release notes are empty.")
    return found


def cert_of(apksigner_output: str) -> str | None:
    found = re.search(r"certificate SHA-256 digest: ([0-9a-f]{64})", apksigner_output)
    return found[1] if found else None


def version_name_of(aapt_output: str) -> str | None:
    found = re.search(r"versionName='([^']*)'", aapt_output)
    return found[1] if found else None


def build_tools() -> Path:
    sdk = Path(os.environ.get("ANDROID_HOME") or Path(os.environ.get("LOCALAPPDATA", "")) / "Android" / "Sdk")
    versions = sorted((sdk / "build-tools").glob("*"), key=lambda p: [int(n) for n in re.findall(r"\d+", p.name)])
    if not versions:
        sys.exit(f"No Android build-tools in {sdk}.")
    return versions[-1]


def signed_app_id() -> str:
    """The signed app's package name (android/app/build.gradle.kts); a test
    build adds .test to it and is never released."""
    gradle = (ROOT / "android" / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    return re.search(r'applicationId = "([^"]+)"', gradle)[1]


def apk_problems(signer: str, badging: str, tag: str) -> list[str]:
    """What apksigner and aapt say about the APK, against what a release must be."""
    found = []
    if cert_of(signer) != CERT_SHA256:
        found.append("The app isn't signed with the app's key: phones would refuse the update.")
    package = re.search(r"package: name='([^']*)'", badging)
    if not package or package[1] != signed_app_id():
        found.append(f"The app is {package[1] if package else 'unknown'}, not {signed_app_id()}: a test build is never released.")
    if "application-debuggable" in badging:
        found.append("The app is a test (debuggable) build: it is never released.")
    if version_name_of(badging) != tag.removeprefix("v"):
        found.append(f"The app shows version {version_name_of(badging)}, not {tag.removeprefix('v')}.")
    return found


def check_apk(apk: Path, tag: str) -> list[str]:
    tools = build_tools()
    signer = subprocess.run([str(tools / "apksigner.bat"), "verify", "--print-certs", str(apk)],
                            capture_output=True, text=True)
    badging = subprocess.run([str(tools / "aapt.exe"), "dump", "badging", str(apk)], capture_output=True, text=True)
    return apk_problems(signer.stdout, badging.stdout, tag)


def dirty() -> bool:
    """Changes to what git keeps. Files it doesn't keep, like the notes, can't
    end up in the release, so they don't count."""
    return bool(git("status", "--porcelain", "--untracked-files=no"))


def build(tag: str) -> Path:
    """The signed phone app for this commit, checked; stops if it fails."""
    # --no-daemon: VS Code's Java extension keeps a Gradle running whose Java can't build Android apps.
    # The whole path: Windows may not look in the current folder for a bare name.
    subprocess.run([str(GRADLEW), "assembleRelease", "--no-daemon", "-q"], cwd=GRADLEW.parent, check=True)
    stop(check_apk(APK, tag))
    named = APK.with_name(f"budget-tracker-{tag}-{git('rev-list', '--count', 'HEAD')}.apk")
    shutil.copyfile(APK, named)
    print(f"Built and checked {named.name}.")
    return named


def dry_run(tag: str, notes: Path | None, windows: bool) -> None:
    """The release without publishing: the app built and checked as it would
    be. A new version is tagged here only while it builds (the app reads its
    version from the tag) and untagged after, whatever happens."""
    if notes:
        git("tag", "-a", tag, "-F", str(notes.resolve()))
    try:
        named = build(tag)
    finally:
        if notes:
            git("tag", "-d", tag)
    if windows:
        subprocess.run([gh(), "workflow", "run", "installer.yml", "--ref", "master"], cwd=ROOT, check=True)
        print("Started the Windows setup file's check on GitHub: gh run watch, or the Actions tab (installer).")
    print(f"Dry run passed for {tag}: {named.name} is built and checked. Nothing was pushed or published.")


def stop(found: list[str]) -> None:
    if found:
        sys.exit("Stopped, nothing published:\n- " + "\n- ".join(found))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("tag", nargs="?", help="the new version, like v1.64; leave out to publish this commit's tag again")
    parser.add_argument("--notes", type=Path, help="the release notes (the tag's message)")
    parser.add_argument("--dry-run", action="store_true", help="everything but publishing: the checks, then the app built and checked")
    parser.add_argument("--windows", action="store_true", help="with --dry-run: also try the Windows setup file on GitHub")
    args = parser.parse_args()

    if args.tag:
        if not args.notes:
            parser.error("a new version needs --notes")
        git("fetch", "-q", "budget-tracker", "master", "--tags")
        stop(problems(branch=git("branch", "--show-current"), dirty=dirty(),
                      head=git("rev-parse", "HEAD"), remote=git("rev-parse", "budget-tracker/master"),
                      tag=args.tag, tags=git("tag", "--list", "v*").split(),
                      notes=args.notes.read_text(encoding="utf-8")))
        tag = args.tag
    else:
        tag = subprocess.run(["git", "describe", "--tags", "--exact-match", "--match", "v*"],
                             cwd=ROOT, capture_output=True, text=True).stdout.strip()
        stop([] if tag else ["This commit has no version tag: give one, like v1.64."])
        stop(["There are uncommitted changes: the app would not match " + tag] if dirty() else [])
    print(f"Checks passed for {tag}.")
    if args.windows and not args.dry_run:
        parser.error("--windows goes with --dry-run (a real release makes the setup file by itself)")
    if args.dry_run:
        dry_run(tag, args.notes if args.tag else None, args.windows)
        return

    if args.tag:
        # Tagged here first: the app takes its version from the tag. GitHub gets
        # the tag only once the app is built and checked, so a failed build
        # leaves nothing half-published.
        git("tag", "-a", tag, "-F", str(args.notes.resolve()))
        try:
            named = build(tag)
        except BaseException:
            git("tag", "-d", tag)
            print(f"Nothing published, and {tag} is untagged again: fix it and run the same command.")
            raise
        git("push", "-q", "budget-tracker", tag)
        print(f"Pushed the tag {tag}.")
    else:
        named = build(tag)

    exists = subprocess.run([gh(), "release", "view", tag], cwd=ROOT, capture_output=True).returncode == 0
    # Inside the repo, without --repo: --notes-from-tag needs the local tag.
    command = (["release", "upload", tag, str(named), "--clobber"] if exists else
               ["release", "create", tag, str(named), "--verify-tag", "--notes-from-tag", "--title", tag])
    subprocess.run([gh(), *command], cwd=ROOT, check=True)
    print(f"Published {tag}. GitHub now makes the Windows setup file and adds it (a few minutes).")


if __name__ == "__main__":
    main()
