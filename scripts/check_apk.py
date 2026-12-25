"""Fails if an APK carries a key or private data. The release build runs it on
every APK it makes (android/app/build.gradle.kts) and deletes one that fails,
so no release can carry them, whoever builds it.

Looks inside the APK and inside the zipped Python bundles it holds (.imy):
- file names: stored keys (.enc), .env, the encryption secret, databases,
  the profile list, a key file left in the app folder;
- contents: the text of a private key, or a service account key file.

Usage: python check_apk.py <app.apk> [--delete]
Standard library only: it runs before anything is installed."""
import io
import re
import sys
import zipfile
from pathlib import PurePosixPath

NAMES = re.compile(
    r"(\.enc|\.env|\.credentials_key|\.db|\.sqlite3?|users_registry\.yaml|dashboard_credentials\.json"
    r"|\.p12|\.jks|\.keystore|signing\.properties)$", re.IGNORECASE)
# A real key: the marker and then its base64 body. Libraries name the marker
# alone (Google's sign-in library looks for it), and that is fine.
KEY_TEXT = re.compile(rb"-----BEGIN (?:RSA |EC |ENCRYPTED )?PRIVATE KEY-----(?:\\n|\s)*[A-Za-z0-9+/]{40}")
SERVICE_ACCOUNT = re.compile(rb'"type"\s*:\s*"service_account".{0,4000}"private_key"\s*:\s*"-----BEGIN', re.DOTALL)
NESTED = (".imy", ".zip", ".jar")


def problems(data: bytes, where: str = "") -> list[str]:
    found = []
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for entry in archive.infolist():
            if entry.is_dir():
                continue
            name = f"{where}{entry.filename}"
            if NAMES.search(PurePosixPath(entry.filename).name):
                found.append(f"{name}: a key or private data file")
                continue
            content = archive.read(entry)
            if entry.filename.lower().endswith(NESTED) and zipfile.is_zipfile(io.BytesIO(content)):
                found += problems(content, f"{name}!/")
            elif KEY_TEXT.search(content) or SERVICE_ACCOUNT.search(content):
                found.append(f"{name}: holds a private key")
    return found


def main(argv: list[str]) -> int:
    if not argv or argv[0].startswith("-"):
        print(__doc__)
        return 2
    path = argv[0]
    with open(path, "rb") as f:
        found = problems(f.read())
    if not found:
        print(f"No keys or private data in {path}")
        return 0
    print(f"NOT SAFE TO RELEASE: {path}")
    for line in found:
        print("  " + line)
    if "--delete" in argv:
        import os
        os.remove(path)
        print("Deleted it.")
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
