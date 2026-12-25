"""scripts/check_apk.py: what the release build runs on every APK it makes.
Made-up keys only."""
import importlib.util
import io
import zipfile

from tests.android_host import ROOT

_spec = importlib.util.spec_from_file_location("check_apk", ROOT / "scripts" / "check_apk.py")
check_apk = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check_apk)

FAKE_KEY = "-----BEGIN PRIVATE KEY-----\\nMIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC7madeup\\n-----END PRIVATE KEY-----\\n"


def zipped(files: dict) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, content in files.items():
            z.writestr(name, content)
    return out.getvalue()


def apk(app_files: dict, **outer) -> bytes:
    return zipped({"classes.dex": b"dex", "assets/chaquopy/app.imy": zipped(app_files), **outer})


def test_a_clean_apk_passes():
    # Libraries name the marker without a key behind it: that is fine.
    assert check_apk.problems(apk({"app/main.py": "print(1)", "lib/rsa.py": "_PKCS8 = '-----BEGIN PRIVATE KEY-----'"})) == []


def test_a_key_anywhere_fails():
    service_account = '{"type": "service_account", "client_email": "x@example.invalid", "private_key": "%s"}' % FAKE_KEY
    found = check_apk.problems(apk({"app/creds.txt": service_account},
                                   **{"assets/key.pem": FAKE_KEY.replace("\\n", "\n")}))
    assert len(found) == 2 and all("private key" in f for f in found)
    assert "app.imy!/app/creds.txt" in " ".join(found)


def test_key_and_data_files_fail_by_name():
    for name in ("app/data/credentials/Asha.enc", "app/.env", "data/.credentials_key", "data/viewer_Asha.db",
                 "data/users_registry.yaml", "dashboard_credentials.json"):
        assert check_apk.problems(apk({name: "x"})), name


def test_a_bad_apk_is_deleted(tmp_path, capsys):
    bad = tmp_path / "app-release.apk"
    bad.write_bytes(apk({"app/x.enc": "gAAAA"}))
    assert check_apk.main([str(bad), "--delete"]) == 1 and not bad.exists()
    good = tmp_path / "ok.apk"
    good.write_bytes(apk({"app/main.py": "print(1)"}))
    assert check_apk.main([str(good), "--delete"]) == 0 and good.exists()
