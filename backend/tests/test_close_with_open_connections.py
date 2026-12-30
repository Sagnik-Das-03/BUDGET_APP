"""Closing the app ends the program even while a request is still half way
in. Without a time limit (app/__main__.py, CLOSE_GRACE_SECONDS) it stopped
answering but kept running, holding its files: an update's setup then
couldn't replace them and rolled back (installer/try_setup.ps1 caught it).
The real `python -m app`, in a throwaway home with no Google settings."""
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import screenshots  # noqa: E402

PORT = 8767
pytestmark = pytest.mark.xdist_group("close")  # one port: one at a time


def _answers() -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=1).close()
        return True
    except OSError:
        return False


@pytest.mark.parametrize("stalled", [
    b"GET /health HTTP/1.1\r\nHost: 127.0.0.1\r\n",  # the request's head never ends
    b"POST /api/usage/page HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Type: application/json\r\nContent-Length: 100\r\n\r\n{",  # nor its body
])
def test_closing_ends_the_program_with_a_request_stalled_half_way(stalled):
    home = Path(tempfile.mkdtemp(prefix="budget-close-test-"))
    screenshots.check_home(home)
    screenshots.check_port(PORT)
    with open(home / "app.log", "wb") as log:
        app = subprocess.Popen([sys.executable, "-m", "app"], cwd=ROOT / "backend",
                               env=screenshots.clean_env(home, PORT), stdout=log, stderr=subprocess.STDOUT)
        try:
            end = time.monotonic() + 60
            while not _answers():
                assert app.poll() is None and time.monotonic() < end, (home / "app.log").read_text(errors="replace")
                time.sleep(0.2)
            with socket.create_connection(("127.0.0.1", PORT)) as half:
                half.sendall(stalled)
                time.sleep(0.3)
                close = urllib.request.Request(f"http://127.0.0.1:{PORT}/api/sync/close", data=b'{"force": true}',
                                               method="POST", headers={"Content-Type": "application/json"})
                urllib.request.urlopen(close, timeout=30).close()
                app.wait(timeout=30)  # it hung here for good before
        finally:
            if app.poll() is None:
                app.kill()
                app.wait()
