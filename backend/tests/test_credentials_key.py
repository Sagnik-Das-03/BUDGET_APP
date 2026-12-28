"""The key that locks the Google keys and phone links (app/security/credentials_crypto.py):
on Windows kept wrapped by its protected store (DPAPI), carried in plain only
inside locked backups, never made again over files it locked, and a copy run
from the code never deletes anything in its folder."""
import pytest

from app import backup
from app.security import credentials_crypto as cc, dpapi


class FakeWindows:
    """DPAPI as if on Windows: a wrapped key opens only on the 'computer' that wrapped it."""
    def __init__(self, monkeypatch, computer="this pc"):
        self.computer = computer
        monkeypatch.setattr(dpapi, "available", True)
        monkeypatch.setattr(dpapi, "protect", lambda s: f"{self.computer}|".encode() + s)
        monkeypatch.setattr(dpapi, "unprotect", self.unprotect)

    def unprotect(self, wrapped):
        who, _, secret = wrapped.partition(b"|")
        if who.decode() != self.computer:
            raise dpapi.DpapiError("another computer")
        return secret


@pytest.fixture
def keys(tmp_path, monkeypatch):
    folder = tmp_path / "keys"
    folder.mkdir()
    monkeypatch.setattr(cc, "_KEY_PATH", folder / ".credentials_key")
    monkeypatch.setattr(cc, "CREDENTIALS_DIR", folder / "credentials")
    monkeypatch.setattr(cc.paths, "PHONE_LINK", folder / ".phone_link")
    monkeypatch.setattr(cc, "_fernet", None)
    monkeypatch.setattr(cc, "INSTALLED", True)
    monkeypatch.setattr(dpapi, "available", False)  # a plain key, unless a test makes it Windows (FakeWindows)
    return folder


def lock_a_google_key():
    cc.CREDENTIALS_DIR.mkdir(exist_ok=True)
    path = cc.CREDENTIALS_DIR / "Home.enc"
    path.write_bytes(cc.encrypt_text('{"client_email": "reader@example.iam.gserviceaccount.com"}'))
    return path


def test_on_windows_the_key_is_kept_wrapped_and_the_plain_file_goes(keys, monkeypatch):
    FakeWindows(monkeypatch)
    key = cc.load_key()
    assert not cc._KEY_PATH.exists() and cc._wrapped_path().read_bytes() == b"this pc|" + key
    assert cc.load_key() == key


def test_an_older_plain_key_is_wrapped_and_still_opens_what_it_locked(keys, monkeypatch):
    path = lock_a_google_key()  # an older version: the plain key only
    monkeypatch.setattr(cc, "_fernet", None)
    FakeWindows(monkeypatch)
    assert "reader@example" in cc.read_service_account_text(str(path))
    assert cc._wrapped_path().exists() and not cc._KEY_PATH.exists()


def test_a_copy_run_from_the_code_wraps_it_but_deletes_nothing(keys, monkeypatch):
    monkeypatch.setattr(cc, "INSTALLED", False)
    cc._KEY_PATH.write_bytes(b"x" * 44)
    FakeWindows(monkeypatch)
    assert cc.load_key() == b"x" * 44
    assert cc._KEY_PATH.exists() and cc._wrapped_path().exists()


def test_on_another_computer_it_says_so_and_never_makes_a_new_key_over_its_files(keys, monkeypatch):
    FakeWindows(monkeypatch)
    path = lock_a_google_key()
    locked, wrapped = path.read_bytes(), cc._wrapped_path().read_bytes()
    monkeypatch.setattr(cc, "_fernet", None)
    FakeWindows(monkeypatch, computer="a new pc")
    with pytest.raises(cc.KeyUnavailable, match="Upload each profile's Google keys again"):
        cc.read_service_account_text(str(path))
    assert path.read_bytes() == locked and cc._wrapped_path().read_bytes() == wrapped  # nothing written over


def test_a_file_locked_with_another_key_is_never_taken_for_plain_text(keys, monkeypatch):
    # Before this, a wrong key made it "upgrade" the locked file as if it were plain JSON: lost for good.
    path = lock_a_google_key()
    locked = path.read_bytes()
    monkeypatch.setattr(cc, "_fernet", None)
    cc._KEY_PATH.write_bytes(__import__("cryptography.fernet", fromlist=["Fernet"]).Fernet.generate_key())
    with pytest.raises(cc.KeyUnavailable):
        cc.read_service_account_text(str(path))
    assert path.read_bytes() == locked


def test_a_missing_key_with_locked_files_left_is_never_made_again(keys):
    path = lock_a_google_key()
    cc._KEY_PATH.unlink()
    cc._fernet = None
    with pytest.raises(cc.KeyUnavailable):
        cc.load_key()
    assert not cc._KEY_PATH.exists() and path.exists()


def test_a_locked_backup_carries_the_key_so_a_new_computer_opens_it(keys, tmp_path, monkeypatch):
    FakeWindows(monkeypatch)
    data, drive = tmp_path / "data", tmp_path / "usb"
    (data / "keys").mkdir(parents=True)
    drive.mkdir()
    monkeypatch.setattr(backup, "DATA", data)
    monkeypatch.setattr(backup, "STATE", data / "backup.json")
    monkeypatch.setattr(backup.paths, "DATA", data)
    monkeypatch.setattr(backup.paths, "CREDENTIALS_KEY", data / "keys" / ".credentials_key")
    monkeypatch.setattr(cc, "_KEY_PATH", data / "keys" / ".credentials_key")
    monkeypatch.setattr(cc, "CREDENTIALS_DIR", data / "keys" / "credentials")
    google = lock_a_google_key()
    key = cc.load_key()
    assert not cc._KEY_PATH.exists()  # in the data folder: wrapped only

    backup.set_folder(str(drive))
    unlocked = backup.run(force=True)
    assert unlocked["last_error"] == ""
    for f in drive.rglob("*"):  # an unlocked backup never holds the plain key
        assert not (f.is_file() and f.suffix != ".dpapi" and key in f.read_bytes()), f  # the fake wraps in the clear
    private = backup.new_key()
    backup.check_key(private)
    day = next(drive.rglob("*.age"))

    new_pc = tmp_path / "new-pc-data"
    FakeWindows(monkeypatch, computer="a new pc")
    monkeypatch.setattr(cc, "_fernet", None)
    monkeypatch.setattr(cc, "_KEY_PATH", new_pc / "keys" / ".credentials_key")
    monkeypatch.setattr(cc, "CREDENTIALS_DIR", new_pc / "keys" / "credentials")
    backup.restore(day, new_pc, private=private)
    assert "reader@example" in cc.read_service_account_text(str(new_pc / "keys" / "credentials" / google.name))
    assert cc._wrapped_path().read_bytes() == b"a new pc|" + key and not cc._KEY_PATH.exists()


ON_WINDOWS = dpapi.available


@pytest.mark.skipif(not ON_WINDOWS, reason="Windows only")
def test_windows_protected_store_round_trip():
    secret = b"a made-up secret \x00\xff"
    wrapped = dpapi.protect(secret)
    assert wrapped != secret and secret not in wrapped
    assert dpapi.unprotect(wrapped) == secret
    with pytest.raises(dpapi.DpapiError):
        dpapi.unprotect(b"not wrapped at all")
