"""Two-step login (app/security/two_step.py, app/api/two_step.py): the code
from an authenticator app, asked after the password, for logging in, for
linking a phone and for resetting a forgotten password on this computer."""
import time

import pytest
from cryptography.fernet import Fernet

from app.core import paths
from app.security import credentials_crypto, two_step
from app.security.user_registry import registry
from tests.test_share_on_wifi import HERE, PHONE, Device, shared  # noqa: F401  (the fixture)

# RFC 6238's own example secret ("12345678901234567890"), as base32.
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"


@pytest.fixture(autouse=True)
def apart(tmp_path, monkeypatch):
    """Its own file and key: never this computer's."""
    monkeypatch.setattr(paths, "KEYS", tmp_path / "keys")
    monkeypatch.setattr(credentials_crypto, "_fernet", Fernet(Fernet.generate_key()))
    two_step._pending.clear()
    two_step._wrong.clear()


def _now_code(secret, now=None):
    return two_step.code_at(secret, int((now or time.time()) // two_step.STEP))


def _turn_on(device, name, password):
    status, body = device.call("POST", f"/api/two_step/account/{name}/start", {"password": password})
    assert status == 200, body
    status, body = device.call("POST", f"/api/two_step/account/{name}/confirm", {"code": _now_code(body["secret"])})
    assert status == 200, body
    return body


def _secret(who):
    return credentials_crypto.decrypt_bytes(two_step._file().read()[who]["secret"].encode())


def test_the_code_matches_the_rfc_examples():
    # RFC 6238 appendix B, SHA-1, cut to 6 digits.
    for seconds, code in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924")):
        assert two_step.code_at(RFC_SECRET, seconds // 30) == code


def test_a_code_counts_once_and_a_little_clock_drift_is_fine():
    two_step.begin("account:x", "x")
    secret = two_step._pending["account:x"][0]
    now = 1_800_000_000.0
    two_step.confirm("account:x", _now_code(secret, now), now=now)
    later = now + 90
    assert two_step.verify("account:x", _now_code(secret, later - 30), now=later)  # the phone a step behind
    assert not two_step.verify("account:x", _now_code(secret, later - 30), now=later)  # the same code again
    assert not two_step.verify("account:x", _now_code(secret, later - 120), now=later)  # too old
    assert two_step.verify("account:x", _now_code(secret, later), now=later)


def test_only_hashes_of_the_recovery_codes_are_kept_and_each_works_once(shared):
    here = Device(HERE)
    assert here.login("Asha", "asha-pw") == 200
    codes = _turn_on(here, "Asha", "asha-pw")["recovery_codes"]
    assert len(codes) == two_step.RECOVERY_CODES
    stored = (paths.KEYS / ".two_step.json").read_text()
    assert not any(c in stored or c.replace("-", "") in stored for c in codes)
    assert _secret("account:Asha") not in stored  # the secret is locked with the key
    assert two_step.verify("account:Asha", codes[0].lower())
    assert not two_step.verify("account:Asha", codes[0])
    assert two_step.recovery_left("account:Asha") == two_step.RECOVERY_CODES - 1


def test_login_asks_for_the_code_after_the_password(shared):
    here = Device(HERE)
    assert here.login("Asha", "asha-pw") == 200
    _turn_on(here, "Asha", "asha-pw")
    phone = Device(PHONE)
    status, body = phone.call("POST", "/api/account/login", {"username": "Asha", "password": "wrong-pw"})
    assert status == 403  # the password first: a wrong one never learns that a code is next
    status, body = phone.call("POST", "/api/account/login", {"username": "Asha", "password": "asha-pw"})
    assert status == 401 and body["detail"] == two_step.CODE_NEEDED
    assert phone.call("GET", "/api/account/me")[0] == 401  # not logged in yet
    status, body = phone.call("POST", "/api/account/login", {"username": "Asha", "password": "asha-pw", "code": "000000"})
    assert status == 403 and body["detail"] == two_step.WRONG_CODE
    two_step._wrong.clear()
    good = _now_code(_secret("account:Asha"), time.time() + 30)  # this step's code turned it on
    assert phone.call("POST", "/api/account/login", {"username": "Asha", "password": "asha-pw", "code": good})[0] == 200
    assert phone.call("GET", "/api/account/me")[0] == 200
    assert Device("192.168.0.11").login("Ravi", "ravi-pw") == 200  # an account without it: as before


def test_wrong_codes_are_limited_even_on_this_computer(shared):
    here = Device(HERE)
    assert here.login("Asha", "asha-pw") == 200
    _turn_on(here, "Asha", "asha-pw")
    for i in range(two_step.MAX_WRONG):
        assert here.call("POST", "/api/account/login", {"username": "Asha", "password": "asha-pw", "code": f"{i:06d}"})[0] == 403
    status, body = here.call("POST", "/api/account/login", {"username": "Asha", "password": "asha-pw", "code": "123456"})
    assert status == 429 and body["detail"] == two_step.TOO_MANY


def test_changing_it_needs_the_login_and_the_password(shared):
    here = Device(HERE)
    assert here.call("POST", "/api/two_step/account/Asha/start", {"password": "asha-pw"})[0] == 403  # not logged in
    assert here.login("Ravi", "ravi-pw") == 200
    assert here.call("POST", "/api/two_step/account/Asha/start", {"password": "asha-pw"})[0] == 403  # another account
    assert here.login("Asha", "asha-pw") == 200
    assert here.call("POST", "/api/two_step/account/Asha/start", {"password": "nope"})[0] == 403
    assert here.call("GET", "/api/two_step/account/Asha")[1]["on"] is False
    _turn_on(here, "Asha", "asha-pw")
    assert here.call("GET", "/api/two_step/account/Asha")[1]["on"] is True
    code = _now_code(_secret("account:Asha"), time.time() + 30)  # the next step: this one was used to turn it on
    assert here.call("POST", "/api/two_step/account/Asha/off", {"password": "nope", "code": code})[0] == 403
    assert here.call("POST", "/api/two_step/account/Asha/off", {"password": "asha-pw", "code": ""})[0] == 401
    assert here.call("POST", "/api/two_step/account/Asha/off", {"password": "asha-pw", "code": code})[0] == 200
    assert not two_step.is_on("account:Asha")


def test_a_password_can_be_reset_with_a_code_on_this_computer_only(shared):
    here = Device(HERE)
    assert here.login("Asha", "asha-pw") == 200
    codes = _turn_on(here, "Asha", "asha-pw")["recovery_codes"]
    phone = Device(PHONE)
    assert phone.call("POST", "/api/two_step/account/Asha/reset", {"code": codes[0], "new_password": "brand-new-pw"})[0] in (401, 403)
    lost = Device(HERE)  # forgot it: not logged in
    assert lost.call("POST", "/api/two_step/account/Asha/reset", {"code": "AAAA-BBBB", "new_password": "brand-new-pw"})[0] == 403
    assert lost.call("POST", "/api/two_step/account/Asha/reset", {"code": codes[0], "new_password": "brand-new-pw"})[0] == 200
    assert registry.verify_account_password("Asha", "brand-new-pw")
    assert here.call("GET", "/api/account/me")[0] == 401  # older logins end
    # Without two-step there's nothing to prove who's asking.
    assert lost.call("POST", "/api/two_step/account/Ravi/reset", {"code": "123456", "new_password": "brand-new-pw"})[0] == 409


def test_linking_a_phone_needs_the_code(shared):
    here = Device(HERE)
    assert here.login("Asha", "asha-pw") == 200
    _turn_on(here, "Asha", "asha-pw")
    status, body = here.call("POST", "/api/phone_inbox/link/qr", {})
    assert status == 401 and body["detail"] == two_step.CODE_NEEDED
    assert here.call("POST", "/api/phone_inbox/link/start", {"address": "192.168.0.9"})[0] == 401
    assert here.call("POST", "/api/phone_inbox/link/qr", {"code": "000000"})[0] == 403


def test_admin_needs_its_code_to_open(shared):
    registry.set_password("admin", "admin-pw")
    here = Device(HERE)
    assert here.open("admin", "admin-pw") == 200
    assert here.call("POST", "/api/two_step/admin/start", {"password": "admin-pw"})[0] == 200
    secret = two_step._pending[two_step.ADMIN][0]
    assert here.call("POST", "/api/two_step/admin/confirm", {"code": _now_code(secret)})[0] == 200
    registry.set_active("Asha-HDFC")
    status, body = here.call("POST", "/api/users/admin/activate", {"password": "admin-pw"})
    assert status == 401 and body["detail"] == two_step.CODE_NEEDED
    code = _now_code(secret, time.time() + 30)
    assert here.call("POST", "/api/users/admin/activate", {"password": "admin-pw", "code": code})[0] == 200


def test_renaming_or_deleting_an_account_carries_or_drops_it(shared):
    here = Device(HERE)
    assert here.login("Ravi", "ravi-pw") == 200
    _turn_on(here, "Ravi", "ravi-pw")
    assert here.call("POST", "/api/account/Ravi/rename", {"new_username": "Ravi2"})[0] == 200
    assert two_step.is_on("account:Ravi2") and not two_step.is_on("account:Ravi")
    registry.set_active("Asha-HDFC")
    assert here.call("DELETE", "/api/account/Ravi2", {})[0] == 200
    assert here.call("DELETE", "/api/account/Ravi2/permanent", {})[0] == 200
    assert not two_step.is_on("account:Ravi2")


def test_the_login_screen_knows_the_code_needed_words():
    from pathlib import Path
    shared_words = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "twoStep.ts"
    assert f"'{two_step.CODE_NEEDED}'" in shared_words.read_text("utf-8")
