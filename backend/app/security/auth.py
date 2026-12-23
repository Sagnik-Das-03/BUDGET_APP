"""HTTP Basic Auth for the whole app - the standard 'basic way' to protect a
single-user localhost tool: the browser's native username/password prompt,
checked against AUTH_USERNAME/AUTH_PASSWORD in .env. Off by default (neither
set) so an existing setup isn't locked out by upgrading. Other devices on the
Wi-Fi, and the phone, log in through app/security/one_login.py instead."""
import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.core.config import settings

security = HTTPBasic(auto_error=False)


def require_auth(credentials: HTTPBasicCredentials = Depends(security)) -> None:
    if not settings.auth_enabled:
        return
    valid = credentials is not None and (
        secrets.compare_digest(credentials.username, settings.auth_username)
        and secrets.compare_digest(credentials.password, settings.auth_password)
    )
    if not valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized",
            headers={"WWW-Authenticate": "Basic"},
        )


def is_admin_profile_active() -> bool:
    """The in-app docs (frontend/public/docs and the live /api/schema and
    /api/docs/* endpoints behind them) are for whoever runs the install:
    only while the admin profile is active. Admin is gated by its own
    password, so this is the same bar as the Admin page itself. On the
    Android host "active" means this browser's own signed login (see
    UserRegistry.set_active_resolver)."""
    from app.security.user_registry import ADMIN_USERNAME, registry
    return registry.get_active() == ADMIN_USERNAME


def require_admin_profile() -> None:
    if not is_admin_profile_active():
        raise HTTPException(status_code=403, detail="Only the admin profile can open the docs.")
