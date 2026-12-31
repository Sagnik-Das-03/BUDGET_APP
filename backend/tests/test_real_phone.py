"""On a real phone over USB: what the simulated phone (tests/android_host.py)
and an emulator can't show. Run with scripts/phone_test.py, or:

    TEST_PHONE_MODEL=<model> python -m pytest tests/test_real_phone.py -n0

Skipped unless TEST_PHONE_MODEL is set; then a phone of exactly that model
(its `ro.product.model`) has to be connected, or the tests fail. Only the
test app (com.sd.budgetdashboard.test, its own app next to the signed one:
android/app/build.gradle.kts) is used; the signed app is never opened,
stopped or read, and if its server holds the port the run stops and says so.
The test app is only read from, except two things put back as they were: the test
build's lock-skip file and the "Share on Wi-Fi" switch. Never a real account:
the phone's own pages are only opened, never logged in to.

Checks the phone's own Python (on pydantic 1, a list field written for
pydantic 2 stopped its server in v1.54-v1.66, which no test here saw): the
packages it really installed, that it checks what it's sent, its pages and
their safety headers, what features.yaml switches off there, its read-only
guard, Wi-Fi sharing from another device, the lock, and no Python errors
over the whole run."""
import io
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pytest
import yaml

MODEL = os.environ.get("TEST_PHONE_MODEL", "")
PACKAGE = "com.sd.budgetdashboard.test"  # the test build only, never the signed app
PHONE_PORT, FORWARD = 8000, 8412
SKIP_LOCK = "files/test_skip_lock"
ROOT = Path(__file__).resolve().parents[2]

pytestmark = [
    pytest.mark.skipif(not MODEL, reason="no TEST_PHONE_MODEL: a real phone isn't asked for"),
    pytest.mark.skipif(bool(os.environ.get("PYTEST_XDIST_WORKER")), reason="one phone: run with -n0 (scripts/phone_test.py)"),
]


def _adb_path() -> str:
    sdk = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT") or str(Path.home() / "AppData/Local/Android/Sdk")
    found = Path(sdk) / "platform-tools" / ("adb.exe" if os.name == "nt" else "adb")
    return str(found) if found.exists() else "adb"


class Phone:
    def __init__(self, serial: str):
        self.serial = serial

    def adb(self, *args: str, check: bool = True, timeout: int = 60) -> str:
        done = subprocess.run([_adb_path(), "-s", self.serial, *args], capture_output=True, text=True, timeout=timeout)
        if check and done.returncode:
            raise AssertionError(f"adb {' '.join(args)}: {done.stderr.strip() or done.stdout.strip()}")
        return done.stdout

    def shell(self, command: str, check: bool = True) -> str:
        return self.adb("shell", command, check=check)

    def run_as(self, command: str) -> subprocess.CompletedProcess:
        """In the app's own folder: works only on a test build."""
        return subprocess.run([_adb_path(), "-s", self.serial, "shell", f"run-as {PACKAGE} {command}"],
                              capture_output=True, text=True, timeout=30)

    @property
    def debuggable(self) -> bool:
        done = self.run_as("true")
        return done.returncode == 0 and "not debuggable" not in done.stdout + done.stderr

    def open_app(self) -> None:
        self.shell("input keyevent KEYCODE_WAKEUP")
        self.shell(f"monkey -p {PACKAGE} -c android.intent.category.LAUNCHER 1")

    def locked(self) -> bool:
        """The phone's own lock screen: no app can show over it."""
        window = self.shell("dumpsys window")
        return "mDreamingLockscreen=true" in window or "isKeyguardShowing=true" in window or \
            "mShowingLockscreen=true" in window

    def uid(self) -> str:
        found = re.search(r"uid:(\d+)", self.shell(f"pm list packages -U {PACKAGE}"))
        return found.group(1) if found else ""

    def port_owner(self) -> str:
        """The uid of the app listening on the phone's server port ("" if none)."""
        port = f"{PHONE_PORT:04X}"
        for line in self.shell("cat /proc/net/tcp6 /proc/net/tcp").splitlines():
            parts = line.split()
            if len(parts) > 7 and parts[1].endswith(f":{port}") and parts[3] == "0A":  # 0A: listening
                return parts[7]
        return ""

    def focus(self) -> str:
        return next((line for line in self.shell("dumpsys window").splitlines() if "mCurrentFocus" in line), "")

    def get(self, path: str, host: str = "127.0.0.1", port: int = FORWARD, timeout: int = 5):
        with urllib.request.urlopen(f"http://{host}:{port}{path}", timeout=timeout) as answer:
            return answer.status, answer.read().decode("utf-8", "replace")

    def answer(self, path: str):
        """Status, headers and body, also for a refusal."""
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{FORWARD}{path}", timeout=5) as answer:
                return answer.status, answer.headers, answer.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read().decode("utf-8", "replace")

    def post(self, path: str, body: bytes = b"{}") -> tuple[int, str]:
        request = urllib.request.Request(f"http://127.0.0.1:{FORWARD}{path}", data=body, method="POST",
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return answer.status, answer.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def wait_for_server(self, seconds: int = 120) -> None:
        end = time.time() + seconds
        while time.time() < end:
            try:
                if self.get("/health")[0] == 200:
                    return
            except OSError:
                pass
            time.sleep(2)
        raise AssertionError(f"The phone's server didn't answer within {seconds} s")

    def screen(self) -> ET.Element:
        self.shell("uiautomator dump /sdcard/budget-ui.xml")
        return ET.fromstring(self.shell("cat /sdcard/budget-ui.xml"))

    def wifi_address(self) -> str:
        found = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", self.shell("ip -f inet addr show wlan0", check=False))
        return found.group(1) if found else ""


def _center(node: ET.Element) -> tuple[int, int]:
    x1, y1, x2, y2 = map(int, re.findall(r"\d+", node.get("bounds", "")))
    return (x1 + x2) // 2, (y1 + y2) // 2


def share_switch(phone: Phone) -> ET.Element:
    """The checkable control on the same row as "Share on Wi-Fi"."""
    root = phone.screen()
    label = next((n for n in root.iter("node") if n.get("text") == "Share on Wi-Fi"), None)
    assert label is not None, "No 'Share on Wi-Fi' on the phone's screen"
    row = _center(label)[1]
    switches = [n for n in root.iter("node") if n.get("checkable") == "true"]
    assert switches, "No switch on the phone's screen"
    return min(switches, key=lambda n: abs(_center(n)[1] - row))


def tap_text(phone: Phone, text: str) -> bool:
    node = next((n for n in phone.screen().iter("node") if n.get("text") == text), None)
    if node is None:
        return False
    phone.shell("input tap {} {}".format(*_center(node)))
    return True


_setup_failed: list[str] = []  # a module fixture that fails is tried again for every test: once is enough


@pytest.fixture(scope="module")
def phone():
    if _setup_failed:
        pytest.fail(_setup_failed[0])
    try:
        yield from _phone()
    except pytest.fail.Exception as e:
        _setup_failed.append(str(e))
        raise


def _phone():
    lines = subprocess.run([_adb_path(), "devices"], capture_output=True, text=True).stdout.splitlines()[1:]
    serials = [line.split()[0] for line in lines if line.strip().endswith("device")]
    for serial in serials:
        found = Phone(serial)
        if found.shell("getprop ro.product.model").strip() == MODEL:
            break
    else:
        pytest.fail(f"No phone {MODEL!r} connected and allowed for USB debugging (adb devices: {serials or 'none'})")
    if not found.uid():
        pytest.fail("The test app (Budget Tracker (test)) isn't installed: scripts/phone_test.py --build --install")
    if found.port_owner() not in ("", found.uid()):
        pytest.fail(f"Another app's server holds port {PHONE_PORT} (the signed Budget Tracker?). "
                    "Stop its server in that app, then run again: this suite never touches it.")
    found.adb("forward", f"tcp:{FORWARD}", f"tcp:{PHONE_PORT}")
    had_skip = found.debuggable and found.run_as(f"ls {SKIP_LOCK}").stdout.strip() == SKIP_LOCK
    if found.debuggable:  # a new install has no files folder until it first runs
        found.run_as("mkdir -p files")
        found.run_as(f"touch {SKIP_LOCK}")
        assert found.run_as(f"ls {SKIP_LOCK}").stdout.strip() == SKIP_LOCK, "couldn't turn the test app's lock off"
    found.shell("logcat -c")
    found.open_app()
    time.sleep(3)
    if found.locked():
        pytest.fail("Unlock the phone (its own lock screen is showing) and run again.")
    if "BiometricDialog" in found.focus():
        pytest.fail("The app's fingerprint lock is up: unlock it on the phone, or use a test build "
                    "(scripts/phone_test.py --build --install), which skips it.")
    if tap_text(found, "Start server"):  # stopped, e.g. by installing a new build
        time.sleep(2)
    try:
        found.wait_for_server()
    except AssertionError as e:
        pytest.fail(f"{e}. On the phone: {found.focus().strip()}")
    if found.port_owner() != found.uid():
        pytest.fail(f"The server on port {PHONE_PORT} isn't the test app's")
    yield found
    if found.debuggable and not had_skip:
        found.run_as(f"rm -f {SKIP_LOCK}")
    found.adb("forward", "--remove", f"tcp:{FORWARD}", check=False)


def test_the_server_starts_on_the_phone(phone):
    status, body = phone.get("/health")
    assert status == 200 and '"ok"' in body


def test_the_server_answering_is_the_test_apps(phone):
    assert phone.port_owner() == phone.uid()


def test_its_python_raised_nothing_while_starting(phone):
    log = phone.adb("logcat", "-d", "-s", "python.stderr:W", "ServerService:E")
    assert "PyException" not in log and "Traceback" not in log, log[-3000:]


def test_its_pages_open(phone):
    status, body = phone.get("/")
    assert status == 200 and "<html" in body.lower()


def test_it_refuses_every_change(phone):
    # Not logged in (the suite never logs in to an account): "Log in first" (401)
    # or the read-only guard in app/main.py (403). Never anything that goes through.
    for path in ("/api/transactions", "/api/categories", "/api/users", "/api/sync/now"):
        status, body = phone.post(path)
        assert status in (401, 403), (path, status, body)


def test_the_lock_is_skipped_only_on_a_test_build(phone):
    if phone.debuggable:
        phone.open_app()
        time.sleep(3)
        assert "BiometricDialog" not in phone.focus() and PACKAGE in phone.focus(), phone.focus()
    else:  # a released app: the file can't even be written, so the lock stays
        done = phone.run_as(f"touch {SKIP_LOCK}")
        assert done.returncode != 0 or "not debuggable" in done.stdout + done.stderr


def test_another_device_reaches_it_only_while_shared_on_wifi(phone):
    """From this computer over the Wi-Fi, not USB: the phone's address, with
    Share on Wi-Fi on and then off. The switch is put back as it was."""
    if not phone.debuggable:
        pytest.skip("needs a test build: the lock would cover the switch")
    address = phone.wifi_address()
    if not address:
        pytest.skip("the phone isn't on a Wi-Fi")
    phone.wait_for_server()
    phone.open_app()
    time.sleep(2)
    was_on = share_switch(phone).get("checked") == "true"

    def set_shared(on: bool) -> None:
        switch = share_switch(phone)
        if (switch.get("checked") == "true") != on:
            phone.shell("input tap {} {}".format(*_center(switch)))
            time.sleep(4)  # the server starts again on the other address
        phone.wait_for_server()

    def reachable() -> bool:
        try:
            return phone.get("/health", host=address, port=PHONE_PORT, timeout=4)[0] == 200
        except OSError:
            return False

    try:
        set_shared(True)
        assert reachable(), f"Shared, but this computer can't reach {address}:{PHONE_PORT} over the Wi-Fi"
        set_shared(False)
        assert not reachable(), "Not shared, yet reachable over the Wi-Fi"
    finally:
        set_shared(was_on)


def _name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def test_it_installed_exactly_the_pinned_packages(phone, tmp_path):
    """What pip put in the installed test app, copied off the phone, against
    android/app/requirements.txt. Chaquopy keeps the packages in the app file
    (assets/chaquopy/requirements-*.imy) and unpacks them as they're imported."""
    apk = re.search(r"package:(\S+)", phone.shell(f"pm path {PACKAGE}")).group(1)
    phone.adb("pull", apk, str(tmp_path / "test.apk"), timeout=120)
    found = {}
    with zipfile.ZipFile(tmp_path / "test.apk") as app:
        for bundle in (n for n in app.namelist() if n.startswith("assets/chaquopy/requirements-")):
            with zipfile.ZipFile(io.BytesIO(app.read(bundle))) as packages:
                for entry in packages.namelist():
                    top = entry.split("/")[0]
                    if top.endswith(".dist-info"):
                        name, version = top.removesuffix(".dist-info").rsplit("-", 1)
                        found[_name(name)] = version
    pins = re.findall(r"^([\w.-]+)==([^\s#]+)", (ROOT / "android/app/requirements.txt").read_text(encoding="utf-8"), re.M)
    assert pins and found
    wrong = {name: (version, found.get(_name(name))) for name, version in pins if found.get(_name(name)) != version}
    assert not wrong, f"pinned, on the phone: {wrong}"


def test_pydantic_core_is_our_build_for_this_phone(phone):
    """Unpacked when the server imported it: the arm64 build from android/app/wheels."""
    if not phone.debuggable:
        pytest.skip("needs a test build: the app's folder can't be read otherwise")
    abi = phone.shell("getprop ro.product.cpu.abi").strip()
    files = phone.run_as("ls files/chaquopy/AssetFinder/requirements/pydantic_core").stdout.split()
    machine = {"arm64-v8a": "aarch64", "x86_64": "x86_64"}.get(abi, abi)
    assert f"_pydantic_core.cpython-313-{machine}-linux-android.so" in files, (abi, files)


def test_it_checks_what_it_is_sent(phone):
    """Pydantic on the phone refuses a bad login before any account is looked up."""
    status, body = phone.post("/api/account/login", b"{}")
    assert status == 422 and "username" in body, (status, body)
    status, body = phone.post("/api/account/login", b'{"username": 5}')
    assert status == 422 and "string" in body.lower(), (status, body)


def test_its_pages_carry_the_safety_headers(phone):
    status, headers, body = phone.answer("/")
    assert status == 200
    assert headers.get("X-Frame-Options") == "DENY" and headers.get("X-Content-Type-Options") == "nosniff"
    assert "default-src 'self'" in (headers.get("Content-Security-Policy") or "")
    script = re.search(r'src="(/assets/[^"]+\.js)"', body)
    assert script, "No script in the page"
    status, headers, _ = phone.answer(script.group(1))
    assert status == 200 and "javascript" in (headers.get("Content-Type") or ""), (script.group(1), status)


def test_what_features_yaml_switches_off_is_refused(phone):
    rows = yaml.safe_load((ROOT / "backend/app/core/features.yaml").read_text(encoding="utf-8"))
    off = [(name, row["routes"][0]) for name, row in rows.items() if not row["android"] and row.get("routes")]
    assert len(off) >= 5
    said_off = []
    for name, route in off:
        # Not logged in, most stop at "Log in first" (401), checked before the
        # feature; the ones open without a login reach the feature check (404).
        status, _, body = phone.answer(route)
        assert status in (401, 404), (route, status, body[:200])
        if status == 404:
            assert f"'{name}' is switched off" in body, (route, body[:200])
            said_off.append(name)
    assert said_off, "No switched-off route reached the feature check"


def test_its_python_raised_nothing_during_the_run(phone):
    """Last: everything above was asked of it, and it's still up."""
    assert phone.get("/health")[0] == 200
    log = phone.adb("logcat", "-d", "-s", "python.stderr:W", "ServerService:E")
    assert "PyException" not in log and "Traceback" not in log, log[-3000:]
