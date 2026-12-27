"""Fails if a change adds a key, a private file or private data. GitHub runs it
on every push and pull request (.github/workflows/tests.yml), on the lines and
files the change adds, so nothing like that reaches master unnoticed.

Looks for:
- files that must never be committed: .env, stored keys, databases, the
  profile list, the Google key file, the app's signing key;
- text that is a key: a private key with its body (a Google service
  account file holds one), a Google API key;
- the owner's own private words (an email, a password, a Sheet id): one
  regular expression per line in the PRIVATE_PATTERNS environment variable,
  a GitHub secret, so the words themselves are never in the repo.

Usage: python check_secrets.py <base> [<head>]   (git revisions; head defaults to HEAD)
Standard library only."""
import os
import re
import subprocess
import sys

FILES = re.compile(
    r"(^|/)(\.env|\.credentials_key|\.account_session_secret|\.phone_link\w*|users_registry\.yaml|dashboard_credentials\.json|signing\.properties"
    r"|CLAUDE\.local\.md)$|\.(enc|db|sqlite3?|p12|jks|keystore)$", re.IGNORECASE)
ALLOWED_FILES = re.compile(r"(^|/)\.env\.example$")
# A key's marker alone is fine (code that looks for keys names it); with its
# base64 body after it, it is a real key.
TEXT = [
    ("a private key", re.compile(r"-----BEGIN (?:RSA |EC |ENCRYPTED |OPENSSH )?PRIVATE KEY-----(?:\\n|\s)*[A-Za-z0-9+/]{40}")),
    ("a Google API key", re.compile(r"AIza[0-9A-Za-z_\-]{35}")),
]
# Tests that hold made-up keys on purpose, to check the checks.
MADE_UP_KEYS = {"backend/tests/test_apk_check.py", "backend/tests/test_check_secrets.py"}


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], check=True, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout


def private_patterns() -> list[re.Pattern]:
    return [re.compile(line.strip()) for line in os.environ.get("PRIVATE_PATTERNS", "").splitlines() if line.strip()]


def problems(base: str, head: str = "HEAD") -> list[str]:
    found = []
    for path in _git("diff", "--name-only", "--diff-filter=AR", f"{base}...{head}").splitlines():
        if FILES.search(path) and not ALLOWED_FILES.search(path):
            found.append(f"{path}: a key or private data file")
    checks = TEXT + [("private data (PRIVATE_PATTERNS)", p) for p in private_patterns()]
    path = ""
    for line in _git("diff", "-U0", "--no-color", f"{base}...{head}").splitlines():
        if line.startswith("+++ "):
            path = line[6:] if line.startswith("+++ b/") else ""
        elif line.startswith("+") and path and path not in MADE_UP_KEYS:
            for what, pattern in checks:
                if pattern.search(line):
                    found.append(f"{path}: {what}")  # never the line itself: the log is public
    return sorted(set(found))


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    found = problems(*sys.argv[1:3])
    for problem in found:
        print(f"::error::{problem}")
    if not found:
        print("No keys or private data in this change.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
