"""Locks backups with a key pair, in the age format (age-encryption.org/v1).

The app keeps only the public key ("age1…"), so it can lock a backup but
never open one. The private key ("AGE-SECRET-KEY-1…") is shown once when it
is made and lives wherever its owner keeps it; the app never stores it. A
locked file opens with this app's restore, or with the `age` tool itself:
    age -d -i key.txt 2026-12-27.age > backup.zip

pyrage (the Rust `rage`, from Python) is imported only when a key is used:
the Android host imports app.backup but never backs up, and has no pyrage.
"""
from pathlib import Path


class WrongKey(ValueError):
    """A key that isn't one, or doesn't open this file: the message says which, never the key."""


def new_pair() -> tuple[str, str]:
    """A fresh (public, private) key pair."""
    import pyrage
    identity = pyrage.x25519.Identity.generate()
    return str(identity.to_public()), str(identity)


def _identity(private: str):
    import pyrage
    try:
        return pyrage.x25519.Identity.from_str(private.strip())
    except pyrage.IdentityError:
        raise WrongKey("That isn't a backup key. It starts with AGE-SECRET-KEY-1 and is one line.") from None


def matches(private: str, public: str) -> bool:
    return str(_identity(private).to_public()) == public


def lock(source: Path, target: Path, public: str) -> None:
    """`source` locked into `target`, for the holder of `public`'s private key."""
    import pyrage
    pyrage.encrypt_file(str(source), str(target), [pyrage.x25519.Recipient.from_str(public)])


def unlock(source: Path, target: Path, private: str) -> None:
    """`source` opened into `target`; WrongKey if this key doesn't open it."""
    import pyrage
    identity = _identity(private)
    try:
        pyrage.decrypt_file(str(source), str(target), [identity])
    except pyrage.DecryptError:
        target.unlink(missing_ok=True)
        raise WrongKey(f"This key doesn't open {source.name}: it was locked with another key, or the file is damaged.") from None
