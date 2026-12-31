"""Signing in with Google, for an account whose admin chose it when making
the account (registry.google_way == "signin"), in place of a service account
key. docs/plans/google-sign-in.md has the why.

- The sign-in client (a Google Cloud "Desktop app" OAuth client) is set once
  on the Admin page and stored encrypted, like the keys. It's never in the
  code: anyone can use their own.
- Signing in happens on this computer's browser: Google sends it back to
  127.0.0.1 (a "loopback" address, as Google asks of desktop apps), with a
  one-time state and a PKCE code so nobody else can finish it.
- What Google gives back is kept as the account's writer key, an
  "authorized_user" file in the same encrypted place (app/security/keys.py),
  so every profile of the account syncs with it, as with an account key.
- The permission is drive.file: only the Sheets this app makes. So each
  profile gets a new Sheet of its own in that Google Drive (app/sync/new_sheets.py);
  the old ones are left as they were.

Tests never reach Google: _exchange is the one place that would.
"""
import base64
import hashlib
import json
import logging
import secrets
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Optional

from app.core.config import UNDER_TEST
from app.security import credentials_crypto, keys
from app.security.user_registry import registry
from app.sheets.adapter import SIGNIN_SCOPES

log = logging.getLogger(__name__)

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
STATE_SECONDS = 600
_CLIENT = "google_client"  # data/keys/credentials/google_client.enc

_pending: dict[str, dict] = {}
_lock = threading.Lock()


class SignInError(ValueError):
    """A message of the app's own, fit to show (never an exception's text from below)."""
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


# ---------- the sign-in client (Admin page) ----------

def _client_path() -> Path:
    return credentials_crypto.CREDENTIALS_DIR / f"{_CLIENT}.enc"


def read_client() -> Optional[dict]:
    path = _client_path()
    if not path.exists():
        return None
    try:
        return json.loads(credentials_crypto.decrypt_bytes(path.read_bytes()))
    except Exception:
        log.warning("The Google sign-in client file can't be read: treated as not set up", exc_info=True)
        return None


def save_client(text: str) -> dict:
    """The file Google Cloud gives for a "Desktop app" client; what's kept of it."""
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError as e:
        raise SignInError(f"Not valid JSON: {e}") from None
    installed = parsed.get("installed") if isinstance(parsed, dict) else None
    if not isinstance(installed, dict):
        raise SignInError('Not a Desktop app client file (it starts with "installed"). '
                          "Make one under Google Auth Platform > Clients > Desktop app.")
    client = {"client_id": installed.get("client_id"), "client_secret": installed.get("client_secret")}
    if not all(isinstance(v, str) and v for v in client.values()):
        raise SignInError("The client file has no client_id or client_secret.")
    credentials_crypto.CREDENTIALS_DIR.mkdir(parents=True, exist_ok=True)
    _client_path().write_bytes(credentials_crypto.encrypt_text(json.dumps(client)))
    return client


def clear_client() -> None:
    _client_path().unlink(missing_ok=True)


def client_hint() -> Optional[str]:
    """Enough of the client's id to recognise it, not the whole thing."""
    client = read_client()
    return f"{client['client_id'][:12]}…" if client else None


# ---------- signing in ----------

def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def start(account: str, redirect: str) -> tuple[str, str]:
    """The Google address to open in this computer's browser, and its state."""
    client = read_client()
    if not client:
        raise SignInError("Google sign-in isn't set up: admin adds the sign-in client on the Admin page.")
    verifier = secrets.token_urlsafe(64)
    state = secrets.token_urlsafe(24)
    now = time.monotonic()
    with _lock:
        for old in [s for s, p in _pending.items() if p["until"] < now]:
            del _pending[old]
        _pending[state] = {"account": account, "verifier": verifier, "redirect": redirect, "until": now + STATE_SECONDS}
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(SIGNIN_SCOPES), "state": state, "access_type": "offline", "prompt": "consent",
        "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256",
    }), state


def _exchange(code: str, verifier: str, redirect: str, client: dict) -> dict:
    """The one call to Google: the code for the tokens."""
    if UNDER_TEST:
        raise RuntimeError("Tests never reach Google: replace google_signin._exchange")
    body = urllib.parse.urlencode({
        "code": code, "code_verifier": verifier, "redirect_uri": redirect, "grant_type": "authorization_code",
        "client_id": client["client_id"], "client_secret": client["client_secret"],
    }).encode()
    with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=body, method="POST"), timeout=30) as answer:
        return json.loads(answer.read())


def _email_in(id_token: Optional[str]) -> Optional[str]:
    """The address in the sign-in's id token. Not checked further: it came
    straight from Google over HTTPS, and only says whom to show as signed in."""
    try:
        part = id_token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("email")
    except Exception:  # quiet: only says whom to show as signed in
        return None


def finish(state: str, code: str) -> tuple[str, str]:
    """Google came back with a code: kept as the account's writer key.
    (account, the authorized_user file's text)."""
    with _lock:
        pending = _pending.pop(state, None)
    if not pending or pending["until"] < time.monotonic():
        raise SignInError("This sign-in has expired or was already used: start it again from Account settings.")
    client = read_client()
    if not client:
        raise SignInError("Google sign-in isn't set up any more.")
    tokens = _exchange(code, pending["verifier"], pending["redirect"], client)
    if not tokens.get("refresh_token"):
        raise SignInError("Google didn't give a lasting sign-in. Remove the app under your Google account's "
                          "third-party access, then sign in again.")
    info = {"type": "authorized_user", "client_id": client["client_id"], "client_secret": client["client_secret"],
            "refresh_token": tokens["refresh_token"], "email": _email_in(tokens.get("id_token")), "scopes": SIGNIN_SCOPES}
    text = json.dumps(info)
    keys.set_account_signin(pending["account"], text)
    return pending["account"], text


def signed_in_as(account: str) -> Optional[str]:
    """The Google address the account is signed in with ("" if Google didn't
    say), or None if it isn't signed in."""
    path = keys.account_key(account, "writer")
    if not path:
        return None
    try:
        info = json.loads(credentials_crypto.read_service_account_text(path))
    except Exception:
        log.warning("%s's Google key can't be read", account, exc_info=True)
        return None
    return (info.get("email") or "") if info.get("type") == "authorized_user" else None


def _revoke(token: str) -> None:
    """Tells Google to end the sign-in, so the token is worth nothing anywhere."""
    if UNDER_TEST:
        raise RuntimeError("Tests never reach Google: replace google_signin._revoke")
    body = urllib.parse.urlencode({"token": token}).encode()
    urllib.request.urlopen(urllib.request.Request(REVOKE_URL, data=body, method="POST"), timeout=15).close()


def same_google(account: str) -> list[str]:
    """The other app accounts signed in with the same Google account."""
    email = signed_in_as(account)
    if not email:
        return []
    return [a["username"] for a in registry.list_accounts()
            if a["username"] != account and signed_in_as(a["username"]) == email]


def revoke(account: str) -> None:
    """Ends the account's sign-in at Google, keeping it here. Offline, it's
    left for the person to remove under their Google account's third-party
    access."""
    path = keys.account_key(account, "writer")
    try:
        token = json.loads(credentials_crypto.read_service_account_text(path)).get("refresh_token") if path else None
        if token:
            _revoke(token)
    except Exception:
        log.warning("Google sign-in: couldn't end the sign-in at Google; forgotten here only", exc_info=True)


def sign_out(account: str) -> list[str]:
    """Ends the sign-in at Google, then forgets it here; the profiles that
    lost it. Google ends the app's access for the whole Google account, so
    the other app accounts signed in with it (same_google; the screen warns
    first) are signed out here too. Offline, it's forgotten here all the
    same and the person can remove the app under their Google account's
    third-party access."""
    others = same_google(account)
    revoke(account)
    cleared = keys.clear_account_key(account, "writer")
    for other in others:
        cleared += keys.clear_account_key(other, "writer")
    return cleared
