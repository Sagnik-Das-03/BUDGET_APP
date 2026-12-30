import hashlib
import os
import sys
import tempfile
from pathlib import Path

from app.core.pydantic_compat import PYDANTIC_V2, BaseSettings, SettingsConfigDict

# Tests never reach this install's data or its Google sheets. Under pytest the
# app gets a fresh, empty home: not the real registry or databases, and no
# backend/.env (which names the real sheets and the key that can write them).
# A test once published its throwaway registry to the real manifest, and the
# phone lost every profile.
UNDER_TEST = "pytest" in sys.modules
if UNDER_TEST:
    import atexit
    import shutil
    os.environ["BUDGET_TRACKER_HOME"] = tempfile.mkdtemp(prefix="budget-tests-")
    atexit.register(shutil.rmtree, os.environ["BUDGET_TRACKER_HOME"], ignore_errors=True)

# Overridable so the Android host (see android/app/src/main/python/server.py)
# can point this at Chaquopy's app-private storage instead of a sibling of
# this file, which doesn't exist as a writable location on Android. Not read
# anywhere by desktop/Docker, which never sets this env var.
def base_dir(backend: Path, env=os.environ) -> Path:
    """Where .env, data/ and models/ live. Installed with the setup file
    (installer/build.py leaves installed.txt beside backend/), that is a folder
    of its own: updating or removing the program never touches the data."""
    if env.get("BUDGET_TRACKER_HOME"):
        return Path(env["BUDGET_TRACKER_HOME"])
    if (backend.parent / "installed.txt").exists() and env.get("LOCALAPPDATA"):
        return Path(env["LOCALAPPDATA"]) / "BudgetTracker"
    return backend


BASE_DIR = base_dir(Path(__file__).resolve().parents[2])
# Installed with the setup file (installer/build.py leaves installed.txt beside backend/).
INSTALLED = (Path(__file__).resolve().parents[3] / "installed.txt").exists()
# Its own port, so it and a copy run from the code (8000) can both be open.
INSTALLED_PORT = 8100


def home_id(home: Path) -> str:
    """Which copy of the app this is, by its data folder, without saying where
    that is (/health answers anyone, and the path has the Windows user's name).
    The installed app's launcher uses it to tell itself apart from a copy run
    from the code on the same port."""
    return hashlib.sha256(os.path.normcase(str(home.resolve())).encode()).hexdigest()[:16]


HOME_ID = home_id(BASE_DIR)


class Settings(BaseSettings):
    if PYDANTIC_V2:
        model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_file_encoding="utf-8", extra="ignore")
    else:
        class Config:
            env_file = str(BASE_DIR / ".env")
            env_file_encoding = "utf-8"
            extra = "ignore"

    # Seconds between syncs of the open profile with its Google Sheet.
    sync_interval_seconds: int = 45
    # For the whole app, whatever the number of profiles: see app/sheets/adapter.py,
    # which keeps it between 10 and 100.
    sheets_calls_per_minute: int = 60
    # HTTP Basic Auth - off by default. Set both to turn it on (see docs).
    auth_username: str = ""
    # The password for HTTP Basic Auth, with auth_username.
    auth_password: str = ""
    # The port the app answers on: 8000, or 8100 for the installed app.
    app_port: int = INSTALLED_PORT if INSTALLED else 8000
    # More names this computer answers to, besides localhost, its own name and
    # IP addresses (app/security/request_origin.py). Comma-separated.
    allowed_hosts: str = ""
    # The installed Windows app asks GitHub now and then for a newer version
    # (app/core/updater.py). Another update_url is only for testing that.
    check_for_updates: bool = True
    # Where to ask for the newest release.
    update_url: str = "https://api.github.com/repos/Sagnik-Das-03/budget-tracker/releases/latest"
    # Lets other devices on the same Wi-Fi open the desktop app. They log in
    # with their account, each into its own profile. See app/__main__.py and
    # app/security/one_login.py.
    share_on_wifi: bool = False
    # Directory holding .litertlm model files for local AI features (see app/llm/).
    # Empty = default to backend/models.
    lite_llm_models_dir: str = ""
    # "cpu" (default, dependable) or "gpu" (real speedup when it works, but
    # was unreliable in past testing on this machine - engine creation can
    # succeed while later inference calls fail outright). Opt-in per
    # app/llm/router.py's per-call fallback: a failed GPU call retries once
    # on CPU and that model then stays on CPU for the rest of the process,
    # rather than silently staying broken or paying the failure cost twice.
    llm_backend: str = "cpu"
    # Set by the Android host only (server.py) - see app/main.py's
    # read-only middleware. Never set on desktop/Docker, where it stays
    # False and that middleware is a no-op.
    read_only_mode: bool = False
    # Which column of app/core/features.yaml to follow. Empty: android when
    # read-only, else desktop. "demo" only for scripts/record_demo.py's copy.
    features_platform: str = ""

    @property
    def lite_llm_dir(self) -> Path:
        if self.lite_llm_models_dir:
            return Path(self.lite_llm_models_dir)
        return BASE_DIR / "models"

    @property
    def auth_enabled(self) -> bool:
        return bool(self.auth_username and self.auth_password)


settings = Settings()
