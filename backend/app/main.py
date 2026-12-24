import logging
import os
import re
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api import (
    account_login, account_view, accounts, appearance, usage, budgets, categories, category_groups, conflicts, dashboard, data_export, docs_live,
    imports, kpis, llm, phone_inbox, phone_queue, recurring, saved_views, savings_goal, schema, sync, training, transactions, transfers, balances,
    users,
)
from app.security import one_login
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


class OneLogin:
    """Other devices log in like this computer does, then each works in its
    own profile (app/security/one_login.py). Plain ASGI, not
    BaseHTTPMiddleware: what it sets here is copied into the route threads.
    Added last, so it runs first and covers every address."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.inner(scope, receive, send)
        scope = one_login.with_tab_account(scope, scope["client"][0] if scope.get("client") else None)
        request = Request(scope)
        if not one_login.begin(request.client.host if request.client else None, request.cookies, request.headers):
            # This computer: a tab that opened another profile than the one
            # open here works in that one, like another device.
            profile = one_login.tab_profile()
            if not profile or profile == registry.stored_active():
                return await self.inner(scope, receive, send)
            db.request_db.set(registry.get_db_file(profile) or "")
        else:
            if not one_login.allowed(request.method, request.url.path, request.cookies):
                return await JSONResponse({"detail": "Log in first."}, status_code=401)(scope, receive, send)
            if settings.read_only_mode:  # the phone has its own per-browser sessions (server.py)
                return await self.inner(scope, receive, send)
            profile = one_login.request_profile()
            db.request_db.set((registry.get_db_file(profile) or "") if profile else "")
        done = {}

        async def watch(message):
            if message["type"] == "http.response.start":
                done["status"] = message["status"]
            await send(message)

        await self.inner(scope, receive, watch)
        # What another device changed goes to its profile's Sheet too: only the
        # profile open here syncs by itself.
        if profile and request.method not in ("GET", "HEAD") and 200 <= done.get("status", 500) < 300 \
                and profile != registry.stored_active():
            profile_sync.sync_soon([profile])


app.add_middleware(OneLogin)
if not settings.read_only_mode:
    # Who is active: this tab's, this computer's open profile, or another device's own.
    # (The phone sets its own, android/app/src/main/python/server.py.)
    registry.set_active_resolver(
        lambda: one_login.request_profile() if one_login.other_device()
        else one_login.tab_profile() or registry.stored_active())


@app.exception_handler(db.NoProfile)
def _no_profile(request: Request, exc: db.NoProfile):
    return JSONResponse({"detail": "Open one of your profiles first."}, status_code=403)


@app.get("/api/capabilities")
def capabilities():
    """What the login screen may know before anyone has logged in."""
    return {"read_only": settings.read_only_mode, "features": FEATURES}


_auth = [Depends(require_auth)]
app.include_router(transactions.router, dependencies=_auth)
app.include_router(categories.router, dependencies=_auth)
app.include_router(category_groups.router, dependencies=_auth)
app.include_router(kpis.router, dependencies=_auth)
app.include_router(recurring.router, dependencies=_auth)
app.include_router(transfers.router, dependencies=_auth)
app.include_router(balances.router, dependencies=_auth)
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
app.include_router(usage.router, dependencies=_auth)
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
        scheduler.start(others=profile_sync.sync_others)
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
    # The page itself loads before any login - its own login screen asks
    # (app/security/one_login.py lets the shell through, never the /api/ data).
    # The desktop's optional AUTH_ENABLED still guards it with _auth.
    # These keep their names between versions (/assets has a hash in each), so
    # a browser must ask whether its copy is still the current one.
    _RECHECK = {"Cache-Control": "no-cache"}
    _static_deps = [] if settings.read_only_mode else _auth
    _DIST = FRONTEND_DIST.resolve()
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="frontend-assets")

    @app.get("/{full_path:path}", dependencies=_static_deps)
    def spa(full_path: str):
        """Serves a real static file if one exists at that path (favicon.svg, etc.),
        otherwise falls back to index.html so React Router's client-side routes
        (e.g. /transactions, /settings) work on direct load and refresh."""
        if full_path == "docs" or full_path.startswith("docs/"):
            if not is_admin_profile_active():
                return HTMLResponse(_DOCS_FORBIDDEN, status_code=403)
        candidate = (FRONTEND_DIST / full_path).resolve()
        # Only files inside the build: "/%2e%2e/..." must not reach .env or the keys.
        if full_path and candidate.is_relative_to(_DIST) and candidate.is_file():
            return FileResponse(candidate, headers=_RECHECK)
        return FileResponse(FRONTEND_DIST / "index.html", headers=_RECHECK)
