<!-- Written by backend/scripts/reference_doc.py from the code: don't edit by hand. -->

# Settings

What `.env` can set, next to `backend/` (or in the data folder of the installed
app). Names are matched in any case: `SYNC_INTERVAL_SECONDS=60` sets
`sync_interval_seconds`. Leave a line out to keep its default.

| Setting | Type | Default | What it does |
|---|---|---|---|
| `SYNC_INTERVAL_SECONDS` | int | `45` | Seconds between syncs of the open profile with its Google Sheet. |
| `SHEETS_CALLS_PER_MINUTE` | int | `60` | For the whole app, whatever the number of profiles: see app/sheets/adapter.py, which keeps it between 10 and 100. |
| `AUTH_USERNAME` | str | `""` | HTTP Basic Auth - off by default. Set both to turn it on (see docs). |
| `AUTH_PASSWORD` | str | `""` | The password for HTTP Basic Auth, with auth_username. |
| `APP_PORT` | int | `INSTALLED_PORT if INSTALLED else 8000` | The port the app answers on: 8000, or 8100 for the installed app. |
| `ALLOWED_HOSTS` | str | `""` | More names this computer answers to, besides localhost, its own name and IP addresses (app/security/request_origin.py). Comma-separated. |
| `CHECK_FOR_UPDATES` | bool | `True` | The installed Windows app asks GitHub now and then for a newer version (app/core/updater.py). Another update_url is only for testing that. |
| `UPDATE_URL` | str | `"https://api.github.com/repos/Sagnik-Das-03/budget-tracker/releases/latest"` | Where to ask for the newest release. |
| `SHARE_ON_WIFI` | bool | `False` | Lets other devices on the same Wi-Fi open the desktop app. They log in with their account, each into its own profile. See app/__main__.py and app/security/one_login.py. |
| `LITE_LLM_MODELS_DIR` | str | `""` | Directory holding .litertlm model files for local AI features (see app/llm/). Empty = default to backend/models. |
| `LLM_BACKEND` | str | `"cpu"` | "cpu" (default, dependable) or "gpu" (real speedup when it works, but was unreliable in past testing on this machine - engine creation can succeed while later inference calls fail outright). Opt-in per app/llm/router.py's per-call fallback: a failed GPU call retries once on CPU and that model then stays on CPU for the rest of the process, rather than silently staying broken or paying the failure cost twice. |
| `READ_ONLY_MODE` | bool | `False` | Set by the Android host only (server.py) - see app/main.py's read-only middleware. Never set on desktop/Docker, where it stays False and that middleware is a no-op. |
| `FEATURES_PLATFORM` | str | `""` | Which column of app/core/features.yaml to follow. Empty: android when read-only, else desktop. "demo" only for scripts/record_demo.py's copy. |
