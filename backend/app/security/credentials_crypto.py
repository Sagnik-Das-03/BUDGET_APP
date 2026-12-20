"""Encrypts the Google service-account key files this app stores at rest
under data/credentials/ (see app/api/sync.py's upload_credentials) - these
are long-lived credentials capable of reading/writing whichever spreadsheet
they're scoped to, so leaving them as plain JSON means anyone who can read
this machine's filesystem (a backup, a synced folder, another app, a stolen
drive) can read them directly, the same risk class as a stored password.
Keyed by a secret generated once and kept server-side (data/.credentials_key,
same lazy-generate-and-persist pattern as app/security/account_session.py's own
secret) - this defends against someone reading the file off disk, not
against someone with access to this running process (which could just as
easily read the decrypted key back out through this app's own API), which
is the honest limit of what's possible without a separate secrets store on
a single-user local app.
"""
from pathlib import Path
from typing import TYPE_CHECKING, Optional

from app.core.config import BASE_DIR

if TYPE_CHECKING:
    from cryptography.fernet import Fernet

# cryptography is imported only where a key is actually encrypted or
# decrypted, never at module load: the Android host imports this module
# (via the Sheets adapter) but only ever reads its plain dashboard key from
# outside data/credentials/, and cryptography - a compiled package - isn't
# installed there. Importing it at the top crashed the phone on startup.

CREDENTIALS_DIR = BASE_DIR / "data" / "credentials"

_KEY_PATH = BASE_DIR / "data" / ".credentials_key"
_fernet: Optional["Fernet"] = None


def _get_fernet() -> "Fernet":
    from cryptography.fernet import Fernet

    global _fernet
    if _fernet is not None:
        return _fernet
    _KEY_PATH.parent.mkdir(parents=True, exist_ok=True)
    if _KEY_PATH.exists():
        key = _KEY_PATH.read_bytes()
    else:
        key = Fernet.generate_key()
        _KEY_PATH.write_bytes(key)
    _fernet = Fernet(key)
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
        text = raw.decode("utf-8")
        p.write_bytes(encrypt_text(text))
        return text
