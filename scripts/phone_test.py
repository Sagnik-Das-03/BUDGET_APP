"""The real-phone tests (backend/tests/test_real_phone.py), in one command:

    py scripts/phone_test.py                    the phone plugged in (its own model name)
    py scripts/phone_test.py --model <model>    one of several plugged in (or TEST_PHONE_MODEL)
    py scripts/phone_test.py --build --install  a test build of this checkout first

The phone has to be connected over USB with USB debugging allowed. A test
build is its own app, "Budget Tracker (test)" (com.sd.budgetdashboard.test),
installed next to the signed app, never over it. --install updates the test
app only, keeping its data; Android refuses one with a lower build number,
and then this stops instead of removing it."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
APK = ROOT / "android/app/build/outputs/apk/debug/app-debug.apk"


def _java_home() -> str | None:
    """Android Studio's own Java: other ones (VS Code's) miss jlink."""
    for folder in (os.environ.get("JAVA_HOME"), r"C:\Program Files\Android\Android Studio\jbr"):
        if folder and (Path(folder) / "bin" / ("jlink.exe" if os.name == "nt" else "jlink")).exists():
            return folder
    return None


def _adb() -> str:
    sdk = os.environ.get("ANDROID_HOME") or str(Path.home() / "AppData/Local/Android/Sdk")
    found = Path(sdk) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
    return str(found) if found.exists() else "adb"


def build() -> None:
    java = _java_home()
    if not java:
        sys.exit("No Java with jlink found: set JAVA_HOME to Android Studio's jbr folder.")
    gradle = ROOT / "android" / ("gradlew.bat" if os.name == "nt" else "gradlew")
    env = os.environ | {"JAVA_HOME": java}
    subprocess.run([str(gradle), "--no-daemon", "-q", f"-Dorg.gradle.java.home={java}", ":app:assembleDebug"],
                   cwd=ROOT / "android", env=env, check=True)
    print(f"Built {APK.relative_to(ROOT)}")


def _connected() -> dict[str, str]:
    """serial -> model, of every phone plugged in and allowed for USB debugging."""
    lines = subprocess.run([_adb(), "devices"], capture_output=True, text=True).stdout.splitlines()[1:]
    return {s: subprocess.run([_adb(), "-s", s, "shell", "getprop ro.product.model"], capture_output=True, text=True)
            .stdout.strip() for s in (line.split()[0] for line in lines if line.strip().endswith("device"))}


def _which_model(named: str) -> str:
    if named:
        return named
    phones = _connected()
    if len(set(phones.values())) == 1:
        model = next(iter(phones.values()))
        print(f"Phone plugged in: {model}", flush=True)
        return model
    if not phones:
        sys.exit("No phone plugged in (and allowed for USB debugging).")
    sys.exit("Several phones plugged in: say which with --model or TEST_PHONE_MODEL.")


def install(model: str) -> None:
    serial = next((s for s, m in _connected().items() if m == model), None)
    if not serial:
        sys.exit(f"No phone {model!r} connected (and allowed for USB debugging).")
    done = subprocess.run([_adb(), "-s", serial, "install", "-r", str(APK)], capture_output=True, text=True)
    if "Success" not in done.stdout:
        sys.exit(f"Not installed, the app on the phone is untouched: {(done.stdout + done.stderr).strip()[-300:]}")
    print(f"Installed the test build on {model} ({serial}).")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", default=os.environ.get("TEST_PHONE_MODEL", ""),
                        help="the phone's model, as `adb shell getprop ro.product.model` says "
                             "(default: TEST_PHONE_MODEL, else the one phone plugged in)")
    parser.add_argument("--build", action="store_true", help="build a test build of this checkout first")
    parser.add_argument("--install", action="store_true", help="install the test build on the phone first")
    args, rest = parser.parse_known_args()
    args.model = _which_model(args.model)
    if args.build:
        build()
    if args.install:
        install(args.model)
    python = ROOT / "backend/.venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    env = os.environ | {"TEST_PHONE_MODEL": args.model, "PYTHONUTF8": "1"}
    sys.exit(subprocess.run([str(python), "-m", "pytest", "tests/test_real_phone.py", "-n0", "-v", "-p", "no:cacheprovider",
                             *rest], cwd=ROOT / "backend", env=env).returncode)


if __name__ == "__main__":
    main()
