"""Encrypts the Google service-account key files this app stores at rest
under data/credentials/ (see app/api/sync.py's upload_credentials) - these
are long-lived credentials capable of reading/writing whichever spreadsheet
they're scoped to, so leaving them as plain JSON means anyone who can read
this machine's filesystem (a backup, a synced folder, another app, a stolen
drive) can read them directly, the same risk class as a stored password.
Keyed by a secret generated once (keys/.credentials_key). On Windows it is
kept wrapped by Windows' own protected store instead (keys/.credentials_key.dpapi,
app/security/dpapi.py), so a copy of the data folder can't open the Google
keys anywhere but on this computer for this Windows user. A plain key found
there (an older version, or a restored locked backup) is wrapped on first
use and, in an installed copy, the plain file removed. Elsewhere (Docker, Linux) it stays a plain
file, and a copy run from the code wraps it but keeps the plain file (it
never deletes anything in its own folder). Locked backups carry the plain key inside their encryption
(app/backup.py), so a new computer can open them; unlocked backups never do.

A key is never made again while something it locked is still there: a new
one would leave those files unreadable for good. Then KeyUnavailable says
what to do instead. This defends against someone reading the files off disk,
not against someone with access to this running process.
"""
import json
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from app.core import paths
from app.core.config import INSTALLED

if TYPE_CHECKING:
    from cryptography.fernet import Fernet

# cryptography is imported only where a key is actually encrypted or
# decrypted, never at module load: the Android host imports this module
# (via the Sheets adapter) but only ever reads its plain dashboard key from
# outside data/credentials/, and cryptography - a compiled package - isn't
# installed there. Importing it at the top crashed the phone on startup.

CREDENTIALS_DIR = paths.CREDENTIALS

_KEY_PATH = paths.CREDENTIALS_KEY
_fernet: Optional["Fernet"] = None


class KeyUnavailable(RuntimeError):
    """The key that locked the Google keys and phone links can't be opened here."""


NOT_HERE = ("This computer can't open the saved Google keys and phone links (they were locked on another "
            "computer or Windows user). Upload each profile's Google keys again and link the phone again, "
            "or restore a locked backup, which carries the key.")


def _locked_files() -> list[Path]:
    """What the key has locked, if anything is left."""
    found = sorted(CREDENTIALS_DIR.glob("*.enc")) if CREDENTIALS_DIR.is_dir() else []
    return found + [p for p in (paths.PHONE_LINK,) if p.exists()]


def _wrapped_path() -> Path:
    """Beside the plain key's place, wherever that is."""
    return _KEY_PATH.with_name(_KEY_PATH.name + ".dpapi")


def _wrap(key: bytes) -> None:
    """On Windows: the key wrapped by its protected store and checked. The
    plain file goes only in an installed copy's own data folder: a copy run
    from the code never deletes anything in its folder."""
    from app.security import dpapi
    wrapped = dpapi.protect(key)
    if dpapi.unprotect(wrapped) != key:
        raise KeyUnavailable("Windows' protected store gave back another key.")
    tmp = _wrapped_path().with_suffix(".tmp")
    tmp.write_bytes(wrapped)
    tmp.replace(_wrapped_path())
    if INSTALLED:
        _KEY_PATH.unlink(missing_ok=True)


def load_key() -> bytes:
    from cryptography.fernet import Fernet
    from app.security import dpapi

    _KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if dpapi.available and _wrapped_path().exists():
        try:
            key = dpapi.unprotect(_wrapped_path().read_bytes())
            if INSTALLED:
                _KEY_PATH.unlink(missing_ok=True)  # a plain copy beside it (a restored locked backup) isn't needed
            return key
        except dpapi.DpapiError:
            if not _KEY_PATH.exists():  # from another computer, and no plain key came with it
                raise KeyUnavailable(NOT_HERE) from None
    if _KEY_PATH.exists():
        key = _KEY_PATH.read_bytes().strip()
    elif _locked_files():
        raise KeyUnavailable(NOT_HERE)
    else:
        key = Fernet.generate_key()
        _KEY_PATH.write_bytes(key)
    if dpapi.available:  # none yet, or one from another computer: wrapped for this one now
        _wrap(key)
    return key


def plain_key() -> Optional[bytes]:
    """For a locked backup only (app/backup.py): None if there's no key yet,
    or it can't be opened here."""
    if not (_KEY_PATH.exists() or _wrapped_path().exists()):
        return None
    try:
        return load_key()
    except KeyUnavailable:
        return None


def _get_fernet() -> "Fernet":
    from cryptography.fernet import Fernet

    global _fernet
    if _fernet is None:
        _fernet = Fernet(load_key())
    return _fernet


def encrypt_text(text: str) -> bytes:
    """What app/api/sync.py's upload_credentials writes to disk instead of
    the raw JSON text."""
    return _get_fernet().encrypt(text.encode("utf-8"))


def decrypt_bytes(data: bytes) -> str:
    return _get_fernet().decrypt(data).decode("utf-8")


def _is_ours(path: Path) -> bool:
    try:
        path.resolve().relative_to(CREDENTIALS_DIR.resolve())
        return True
    except ValueError:
        return False


def read_service_account_text(path: str) -> str:
    """Returns a service account key's JSON text, decrypting it first if
    needed. A path outside data/credentials/ (the shared .env default,
    wherever the user put that file) is never ours to touch and is assumed
    to already be plain JSON - we only ever encrypt what we ourselves wrote.
    A legacy plaintext file still sitting under data/credentials/ from
    before this existed is upgraded to encrypted in place the moment it's
    read, so an old install heals itself just by running, with no separate
    migration step."""
    p = Path(path)
    raw = p.read_bytes()
    if not _is_ours(p):
        return raw.decode("utf-8")
    from cryptography.fernet import InvalidToken

    try:
        return _get_fernet().decrypt(raw).decode("utf-8")
    except InvalidToken:
        # Only a real plain key file is upgraded. Anything else is a file
        # locked with another key: never written over (it would be lost).
        text = raw.decode("utf-8", errors="replace")
        try:
            json.loads(text)
        except ValueError:
            raise KeyUnavailable(NOT_HERE) from None
        p.write_bytes(encrypt_text(text))
        return text
