"""Android host entry point - Kotlin's ServerService.kt calls
Python.getModule("server").callAttr("start_server"). Runs the REAL backend
(app/, a copy of backend/app/ - made by every Gradle build) as a read-only host: sets
the environment overrides app/core/config.py and app/main.py already know how to
read, BEFORE importing anything from app.*, then just serves it. Nothing in
app/ itself contains an "if Android" branch - this file is the only
Android-specific code in the whole request path.

Every browser, this phone's own app included, logs in with its account (or a
profile's own password) before it sees anything: app/security/one_login.py,
the same gate the desktop puts in front of other devices.

Where things live: bundled code sits next to this file. Everything written at
runtime goes to the app's private storage (env_setup.py's BUDGET_TRACKER_HOME),
which survives app updates:

    data/state/                  users_registry.yaml, the local mirror of the
                                  manifest sheet (see viewers.py) - who can
                                  log in here, refreshed automatically, never
                                  hand-edited.
    data/profiles/               one SQLite file per profile
                                  (the layout: app/core/paths.py).

The READ-ONLY service account key is in neither place: it's added from the
app's Security card and stored encrypted by the phone's keystore (KeyVault.kt),
never bundled in the APK. It must be shared as VIEWER (never Editor) on the
manifest spreadsheet AND on every profile's own spreadsheet it lists.

    static/                      a copy of frontend/dist - the SAME build
                                  the desktop app serves.
"""
import env_setup  # noqa: F401 - side effect: sets env vars app.* reads, see its docstring

import os
import threading
from typing import Optional

import traffic
import viewers
from app.security import one_login
from app.security.account_session import TOKEN_TTL_SECONDS, verify_token
from app.core.features import FEATURES
from app.phone_link import host as phone_host
from app.security.user_registry import ADMIN_USERNAME, registry

if "ANDROID_DATA" in os.environ:
    import link_glue
    link_glue.install()

# Which profile THIS browser is logged into: a signed cookie, read for each
# request by app.main's OneLogin. From here on every "who is active" in app/
# means "in this browser".
registry.set_active_resolver(one_login.request_profile)

REFRESH_INTERVAL_SECONDS = 60


def _background_refresh_loop(stopped: threading.Event) -> None:
    while not stopped.is_set():
        try:
            viewers.refresh_all()
        except Exception:
            pass  # a transient Sheets/network hiccup - try again next tick
        stopped.wait(REFRESH_INTERVAL_SECONDS)


def _install_session_routes(app) -> None:
    """Replaces the two desktop routes that act on the whole install
    (switching profile, logging out) with per-browser ones; every other
    route is the desktop's own. Same rules as app/api/users.py's
    activate_user. Spliced in at the FRONT of app.routes so they win over
    the originals and the catch-all SPA route.

    The login gate (app.main's OneLogin) covers these like any other route."""
    import fastapi

    from app.api.account_login import ACCOUNT_COOKIE
    from app.api.users import ActivateIn, UserOut, _to_out

    router = fastapi.APIRouter()

    @router.post("/api/users/{username}/activate", response_model=UserOut)
    def _activate(
        username: str, request: fastapi.Request, response: fastapi.Response, payload: ActivateIn = ActivateIn(),
        account_session: Optional[str] = fastapi.Cookie(default=None),
    ):
        user = registry.get_user(username)
        if not user:
            raise fastapi.HTTPException(404, f"Profile {username!r} not found")
        if username == ADMIN_USERNAME and not user.get("password_hash"):
            # Desktop treats "no password yet" as open; here that would show
            # every profile's details to the whole Wi-Fi.
            raise fastapi.HTTPException(403, "Set an admin password in the main app first.")
        if user.get("account"):
            if verify_token(account_session) != user["account"]:
                raise fastapi.HTTPException(403, f"Log in to account {user['account']!r} first")
        else:
            host = request.client.host if request.client else None
            if not one_login.fit_for_other_devices(user.get("password_hash"), payload.password or ""):
                raise fastapi.HTTPException(403, "Set your own password for this profile in the main app first.")
            try:
                one_login.check(host, username)
            except one_login.TooManyTries:
                raise fastapi.HTTPException(429, one_login.TOO_MANY) from None
            if not registry.verify_password(username, payload.password or ""):
                one_login.wrong(host, username)
                raise fastapi.HTTPException(403, "Incorrect password")
            one_login.right(host)
        response.set_cookie(
            one_login.PROFILE_COOKIE, one_login.profile_token(username),
            httponly=True, samesite="lax", max_age=TOKEN_TTL_SECONDS,
        )
        return _to_out(user, username)

    @router.post("/api/account/logout")
    def _logout(response: fastapi.Response):
        response.delete_cookie(ACCOUNT_COOKIE)
        response.delete_cookie(one_login.PROFILE_COOKIE)
        return {"logged_out": True}

    app.routes[0:0] = router.routes


def _install_session_override(app) -> None:
    """Every /api/* read resolves to this browser's own profile instead of
    app.core.db's single process-wide engine, so two devices never fight over one
    pointer. dependency_overrides is FastAPI's supported way to swap that in
    without touching any route."""
    import fastapi

    from app.core.db import get_session

    def _per_browser_session():
        name = registry.get_active()
        if name is None:
            raise fastapi.HTTPException(403, "Log in to a profile first")
        yield from viewers.get_request_session(name)

    app.dependency_overrides[get_session] = _per_browser_session


def _profile_of(scope) -> Optional[str]:
    from starlette.requests import Request
    return one_login.profile_in(Request(scope).cookies.get(one_login.PROFILE_COOKIE))


_app = None
_server = None


def build_app():
    """Once per process: Start after Stop reuses the same app."""
    global _app
    if _app is not None:
        return _app
    from app.main import app

    _install_session_routes(app)
    _install_session_override(app)
    # Last added is outermost.
    app.add_middleware(traffic.TrafficMiddleware, profile_of=_profile_of)
    _app = app
    return app


def start_server(host: str = "0.0.0.0", port: int = 8000) -> None:
    """Blocks until stop_server()."""
    global _server
    import uvicorn

    # A short grace period: a browser holding a connection open would
    # otherwise keep "Stop" waiting forever.
    _server = uvicorn.Server(uvicorn.Config(
        build_app(), host=host, port=port, log_level="info", timeout_graceful_shutdown=2,
    ))
    stopped = threading.Event()
    threading.Thread(target=_background_refresh_loop, args=(stopped,), daemon=True).start()
    if FEATURES["phone_queue"]:
        threading.Thread(target=phone_host.answer_probes, args=(stopped, host, port), daemon=True).start()
    try:
        _server.run()
    finally:
        stopped.set()
        _server = None


def serve(on_wifi: bool, port: int = 8000) -> None:
    """The app's "Share on Wi-Fi" switch. Off listens on the phone's own
    address only: another device can't even connect, let alone try a password."""
    phone_host.set_on_wifi(on_wifi)
    start_server("0.0.0.0" if on_wifi else "127.0.0.1", port)


def stop_server() -> None:
    if _server is not None:
        _server.should_exit = True


if __name__ == "__main__":
    start_server()
