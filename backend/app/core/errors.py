"""Words for the screen when something fails: what it means and what to do.

An exception's own text can carry internals (file paths, library details,
whatever Google put in it), so it isn't sent to a browser (CodeQL: information
exposure through an exception). It goes to the log, which Sync Logs shows on
this computer; the screen gets one of these sentences instead. An error whose
words were written for the person (ShownError) keeps them."""
import socket
import sqlite3
from typing import Optional


class ShownError(ValueError):
    """An error whose words were written for the person: shown as they are."""

    def __init__(self, text: str):
        super().__init__(text)
        self.text = text


# The words Google's own errors get. "Quota exceeded" stays in the 429 one:
# the scheduler tells a rate limit from other errors by it.
GOOGLE = {
    400: "Google refused the request (400). The details are in Sync Logs.",
    401: "Google didn't accept the key or the sign-in (401): upload the key again, or sign in again.",
    403: "Google refused (403): share the Sheet with the key's address as an Editor, or sign in again.",
    404: "Google can't find this Sheet (404): check the Sheet's link in Settings.",
    429: "Google's limit for now is used up (Quota exceeded, 429). It tries again by itself.",
}
GOOGLE_DOWN = "Google had a problem ({status}). It tries again by itself."
OFFLINE = "Couldn't reach Google: check the internet connection. It tries again by itself."
REFUSED_KEY = "Google didn't accept the key or the sign-in: upload the key again, or sign in again."
SOMETHING = "Something went wrong. The details are in Sync Logs."


def db_busy(e: BaseException) -> bool:
    """SQLite's "database is locked": another write held the file longer than
    the wait (app/core/concurrency.py). Not a fault: the same work goes
    through a moment later."""
    seen: Optional[BaseException] = e
    while seen is not None:
        if isinstance(seen, sqlite3.OperationalError) and ("database is locked" in str(seen) or "database is busy" in str(seen)):
            return True
        seen = seen.__cause__ or getattr(seen, "orig", None)
    return False


def describe(e: BaseException) -> str:
    if isinstance(e, ShownError):
        return e.text
    from app.security.credentials_crypto import NOT_HERE, KeyUnavailable
    if isinstance(e, KeyUnavailable):
        return NOT_HERE
    status = _google_status(e)
    if status is not None:
        if status == 403 and _rate_limited(e):
            return GOOGLE[429]
        if status in GOOGLE:
            return GOOGLE[status]
        return GOOGLE_DOWN.format(status=status) if status >= 500 else GOOGLE[400].replace("400", str(status))
    if type(e).__name__ == "RefreshError":  # google.auth: a key or sign-in Google no longer takes
        return REFUSED_KEY
    if isinstance(e, (ConnectionError, TimeoutError, socket.gaierror)) \
            or type(e).__name__ in ("ServerNotFoundError", "TransportError"):
        return OFFLINE
    return SOMETHING


def _google_status(e: BaseException):
    response = getattr(e, "resp", None)
    status = getattr(response, "status", None)
    try:
        return int(status) if status is not None and type(e).__name__ == "HttpError" else None
    except (TypeError, ValueError):
        return None


def _rate_limited(e: BaseException) -> bool:
    content = getattr(e, "content", b"") or b""
    return any(m in content for m in (b"rateLimitExceeded", b"RESOURCE_EXHAUSTED", b"Quota exceeded"))
