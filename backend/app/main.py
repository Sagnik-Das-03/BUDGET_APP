import logging
import os
import re
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import (
    account_login, account_view, accounts, appearance, budgets, categories, category_groups, conflicts, dashboard, data_export, docs_live,
    imports, kpis, llm, phone_inbox, phone_queue, recurring, saved_views, savings_goal, schema, sync, training, transactions, users,
)
from app.security import lan
from app.security.auth import is_admin_profile_active, require_admin_profile, require_auth
from app.core.config import settings
from app.core import db
from app.core.features import FEATURES, check_routes, disabled_feature_for
from app.core.db import init_db, session_scope, switch_active_db
from app.llm.router import llm_router
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.sheets.adapter import GoogleSheetsService
from app.sync import profiles as profile_sync, scheduler
from app.sync.reports import recover_registry_after_fresh_bootstrap
from app.security.user_registry import registry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("budget_tracker.main")

# Overridable so the Android host can point this at Chaquopy's app-private
# storage, where the frontend build is copied to instead of a sibling of
# this repo. Not read anywhere by desktop/Docker, which never sets this.
if os.environ.get("BUDGET_TRACKER_FRONTEND_DIST"):
    FRONTEND_DIST = Path(os.environ["BUDGET_TRACKER_FRONTEND_DIST"])
else:
    # backend/app/main.py -> backend/app -> backend -> budget_tracker -> frontend/dist
    FRONTEND_DIST = Path(__file__).resolve().parent.parent.parent / "frontend" / "dist"

app = FastAPI(title="Budget Tracker")

# The only POSTs a read-only host accepts. The first two decide WHO is looking
# (a cookie; the Android host replaces them with per-browser versions, see
# android/app/src/main/python/server.py). The others are the phone's queue,
# which is kept apart from the ledger until the desktop adds from it.
_READ_ONLY_POST_RE = re.compile(
    r"/api/account/(login|logout)|/api/users/[A-Za-z0-9_-]+/activate|/api/link|/api/phone_queue(/[a-z0-9/]+)?")


@app.middleware("http")
async def enforce_read_only(request: Request, call_next):
    """The Android host (see android/app/src/main/python/server.py) sets
    read_only_mode=True - every write route is blocked here, in ONE place,
    rather than annotating each mutating endpoint individually. A no-op on
    desktop/Docker, where the flag defaults to False and this middleware
    never rejects anything."""
    if settings.read_only_mode and request.method not in ("GET", "HEAD", "OPTIONS") \
            and not (request.method == "POST" and _READ_ONLY_POST_RE.fullmatch(request.url.path)):
        return JSONResponse(
            {"detail": "This server is read-only - editing happens in the main app."},
            status_code=403,
        )
    return await call_next(request)


@app.middleware("http")
async def refuse_disabled_features(request: Request, call_next):
    """Whatever features.yaml switches off for this host."""
    feature = disabled_feature_for(request.url.path)
    if feature:
        return JSONResponse({"detail": f"'{feature}' is switched off here (features.yaml)."}, status_code=404)
    return await call_next(request)


@app.middleware("http")
async def ask_other_devices_for_the_password(request: Request, call_next):
    """SHARE_ON_WIFI: added last, so it runs first and covers every address."""
    if settings.share_on_wifi:
        status = await run_in_threadpool(lan.refusal, request.client.host if request.client else None, request.headers.get("authorization"))
        if status:
            return JSONResponse(
                {"detail": {401: "Unauthorized", 403: "No password set for sharing."}.get(status, "Too many wrong passwords. Try again in 5 minutes.")},
                status_code=status, headers={"WWW-Authenticate": 'Basic realm="Budget Tracker"'} if status == 401 else None)
    return await call_next(request)


_auth = [Depends(require_auth)]
app.include_router(transactions.router, dependencies=_auth)
app.include_router(categories.router, dependencies=_auth)
app.include_router(category_groups.router, dependencies=_auth)
app.include_router(kpis.router, dependencies=_auth)
app.include_router(recurring.router, dependencies=_auth)
# Docs data: admin profile only (see auth.require_admin_profile).
_docs = _auth + [Depends(require_admin_profile)]
app.include_router(schema.router, dependencies=_docs)
app.include_router(docs_live.router, dependencies=_docs)
app.include_router(accounts.router, dependencies=_auth)
app.include_router(budgets.router, dependencies=_auth)
app.include_router(savings_goal.router, dependencies=_auth)
app.include_router(dashboard.router, dependencies=_auth)
app.include_router(sync.router, dependencies=_auth)
app.include_router(conflicts.router, dependencies=_auth)
app.include_router(imports.router, dependencies=_auth)
app.include_router(appearance.router, dependencies=_auth)
app.include_router(training.router, dependencies=_auth)
app.include_router(llm.router, dependencies=_auth)
app.include_router(saved_views.router, dependencies=_auth)
app.include_router(users.router, dependencies=_auth)
app.include_router(account_login.router, dependencies=_auth)
app.include_router(data_export.router, dependencies=_auth)
app.include_router(account_view.router, dependencies=_auth)
app.include_router(phone_inbox.router, dependencies=_auth)
app.include_router(phone_queue.router, dependencies=_auth)
app.include_router(phone_queue.link_router)
check_routes(r.path for r in app.routes)


def _ensure_defaults() -> None:
    with session_scope() as session:
        CategoryRepository(session).ensure_defaults()
        AccountRepository(session).ensure_default()


@app.on_event("startup")
def on_startup() -> None:
    init_db()
    _ensure_defaults()

    # One-time: an existing setup's AUTH_USERNAME/AUTH_PASSWORD in .env
    # (plaintext) is migrated into the registry's hashed lan_auth entry (see
    # app/security/user_registry.py's set_lan_auth) the first time it's seen, so
    # upgrading never silently turns this gate off. Only runs while nothing's
    # been migrated yet - once set, change it with the `set-lan-password` CLI
    # command instead. It is what other devices need with SHARE_ON_WIFI
    # (app/security/lan.py). While AUTH_* stay in .env, require_auth also asks
    # everyone for those.
    if settings.auth_enabled and registry.get_lan_auth() is None:
        registry.set_lan_auth(settings.auth_username, settings.auth_password)
        logger.warning(
            "Migrated AUTH_USERNAME/AUTH_PASSWORD from .env into the registry, hashed - "
            "you can remove them from .env now; use `set-lan-password` to change this going forward."
        )

    # users_registry.yaml was missing ENTIRELY this run (not just missing a
    # few users), so the engine above is bound to a bare, just-created
    # "admin" placeholder - try recovering the REAL registry from the
    # Sheets backup before settling for that placeholder. Best-effort: any
    # failure (no network, nothing configured, backup tab doesn't exist
    # yet) just leaves the placeholder in place, exactly like today.
    if db.REGISTRY_WAS_BOOTSTRAPPED and settings.viewer_manifest_spreadsheet_id \
            and settings.google_service_account_key_path:
        try:
            sheets = GoogleSheetsService(settings.google_service_account_key_path)
            restored = recover_registry_after_fresh_bootstrap(sheets, settings.viewer_manifest_spreadsheet_id)
            if restored:
                logger.warning("Recovered registry from Sheets backup on fresh bootstrap: %s", restored)
                new_active = registry.get_active()
                new_db_file = registry.get_db_file(new_active) if new_active else None
                # Only rebind if recovery actually changed who's active (it
                # can, since removing the bare admin placeholder clears
                # `active` until the next restored entry claims it) -
                # switch_active_db() re-runs init_db() for the new file too.
                if new_db_file and new_db_file != "admin.db":
                    switch_active_db(new_db_file)
                    _ensure_defaults()
        except Exception:
            logger.exception("Registry recovery from Sheets failed - continuing with the bare admin placeholder")

    # The Android host runs its OWN pull-only refresh loop (see
    # android/app/src/main/python/viewers.py) instead of this bidirectional
    # scheduler - there's nothing local to push (writes are blocked by
    # enforce_read_only above), and its Viewer-only credentials couldn't
    # push even if something tried to.
    if not settings.read_only_mode:
        scheduler.start()
        profile_sync.sync_soon()  # only if the last run left something unsent
    if FEATURES["ai"]:
        llm_router.warm_up()


@app.on_event("shutdown")
def on_shutdown() -> None:
    if not settings.read_only_mode:
        scheduler.run_once()  # final sync before shutting down
        scheduler.stop()
    llm_router.shutdown()


@app.get("/health")
def health():
    return {"status": "ok"}


# ---------- serve the built React/Vite frontend ----------
_DOCS_FORBIDDEN = """<!doctype html><meta charset="utf-8"><title>Docs</title><link rel="icon" type="image/svg+xml" href="/favicon.svg?v=2">
<body style="font:16px system-ui;max-width:34rem;margin:15vh auto;padding:0 1rem;line-height:1.5">
<h1 style="font-size:22px">The docs are for the admin profile</h1>
<p>Switch to the <b>admin</b> profile in the app, then open Docs from the sidebar.</p>
<p><a href="/">Back to the app</a></p></body>"""

# Registered after /health and all /api/* routers so nothing above is shadowed.
if FRONTEND_DIST.is_dir():
    # On the Android host, the static bundle itself must load WITHOUT the
    # LAN password - the React app renders its own shadcn password screen
    # (see frontend/src/lib/lanAuth.ts) instead of the browser's native
    # Basic Auth prompt, which only appears in response to a 401 on an
    # already-loaded page. Desktop is unaffected (still gated by _auth when
    # its own optional AUTH_ENABLED is on) - read_only_mode is always False
    # there. The actual DATA (every /api/* router above) stays behind
    # require_auth regardless; only the JS/CSS/HTML shell is exempt.
    # These keep their names between versions (/assets has a hash in each), so
    # a browser must ask whether its copy is still the current one.
    _RECHECK = {"Cache-Control": "no-cache"}
    _static_deps = [] if settings.read_only_mode else _auth
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="frontend-assets")

    @app.get("/{full_path:path}", dependencies=_static_deps)
    def spa(full_path: str):
        """Serves a real static file if one exists at that path (favicon.svg, etc.),
        otherwise falls back to index.html so React Router's client-side routes
        (e.g. /transactions, /settings) work on direct load and refresh."""
        if full_path == "docs" or full_path.startswith("docs/"):
            if not is_admin_profile_active():
                return HTMLResponse(_DOCS_FORBIDDEN, status_code=403)
        candidate = FRONTEND_DIST / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate, headers=_RECHECK)
        return FileResponse(FRONTEND_DIST / "index.html", headers=_RECHECK)
