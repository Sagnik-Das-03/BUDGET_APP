"""Sets the environment overrides app/core/config.py and app/main.py read, BEFORE
any app.* module is ever imported in this process - app/core/config.py's
Settings() singleton and BASE_DIR are both computed once, at first import,
so whichever of server.py / viewers.py Kotlin happens to
touch FIRST must have already set these. That's exactly the risk with
putting this logic directly in server.py: MainActivity.kt's data
and profile cards use viewers.py directly and can run before
the server has ever been started once, which would import app.core.config with
Android's overrides missing. Import this module first, before any app.*
import, from both - re-importing it after the first time is a cheap
no-op (Python only runs a module's top level once)."""
import os
from pathlib import Path

_HERE = Path(__file__).resolve().parent

# Not next to this file: Chaquopy wipes that folder on every app update, and
# with it the logins and pulled data. HOME is the app's private
# files directory there (Chaquopy sets it).
if "ANDROID_DATA" in os.environ and os.environ.get("HOME"):
    os.environ.setdefault("BUDGET_TRACKER_HOME", str(Path(os.environ["HOME"]) / "budget"))
else:
    os.environ.setdefault("BUDGET_TRACKER_HOME", str(_HERE))
Path(os.environ["BUDGET_TRACKER_HOME"]).mkdir(parents=True, exist_ok=True)
os.environ.setdefault("BUDGET_TRACKER_FRONTEND_DIST", str(_HERE / "static"))
os.environ.setdefault("READ_ONLY_MODE", "true")
