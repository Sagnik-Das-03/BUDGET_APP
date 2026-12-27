"""Reads features.yaml, where every feature is described. Nothing here knows a
feature by name. The frontend gets the same answer through GET /api/sync/config."""
import logging
import pkgutil
from typing import Iterable, NamedTuple, Optional

import yaml

from app.core.config import settings

logger = logging.getLogger("budget_tracker.features")

_PLATFORMS = ("desktop", "android")
DEMO = "demo"  # the website's demo: false, true (to look at) or edit (frontend/src/demo/install.ts)
_KEYS = {*_PLATFORMS, DEMO, "routes", "needs_writing"}


class Feature(NamedTuple):
    on: bool
    routes: tuple[str, ...]
    edit: bool = False  # the demo only: its changes work in the page


def parse(text: str, platform: str, read_only: bool) -> dict[str, Feature]:
    """Strict on purpose: a typo in the file should stop the start with a
    sentence saying where, not quietly leave a feature on. Every platform is
    checked on each, so a phone-only mistake shows up on the desktop."""
    if platform not in (*_PLATFORMS, DEMO):
        raise ValueError(f"features.yaml: no platform called {platform!r}")
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError("features.yaml: no features in it")
    out = {}
    for name, row in data.items():
        if not isinstance(row, dict):
            raise ValueError(f"features.yaml: {name} needs {{ desktop: ..., android: ... }}")
        if set(row) - _KEYS:
            raise ValueError(f"features.yaml: {name} has unknown setting(s): {', '.join(map(str, set(row) - _KEYS))}")
        for p in _PLATFORMS:
            if not isinstance(row.get(p), bool):
                raise ValueError(f"features.yaml: {name} needs '{p}: true' or '{p}: false'")
        if row.get(DEMO) not in (True, False, "edit"):
            raise ValueError(f"features.yaml: {name} needs '{DEMO}: true', '{DEMO}: false' or '{DEMO}: edit'")
        needs_writing, routes = row.get("needs_writing", False), row.get("routes", [])
        if not isinstance(needs_writing, bool):
            raise ValueError(f"features.yaml: {name} needs 'needs_writing: true' or 'false'")
        if not isinstance(routes, list) or not all(isinstance(r, str) and r.startswith("/") for r in routes):
            raise ValueError(f"features.yaml: {name} needs routes as a list, like [/api/something]")
        on = row[platform] is not False
        if on and read_only and needs_writing:
            logger.warning("features.yaml: %s needs editing, which this read-only host can't do - left off", name)
            on = False
        out[name] = Feature(on, tuple(r.rstrip("/") for r in routes), platform == DEMO and row[DEMO] == "edit")
    return out


def _exists(route: str, path: str) -> bool:
    """Is `path`, one of the app's own, at or below `route`? A {parameter} may
    stand for a name in the middle (/api/users/admin/activate), but not for the
    last part: /api/transactions/{id} would accept any typo of .../trash."""
    wanted, have = route.split("/"), path.split("/")
    return len(have) >= len(wanted) and all(
        h == w or (h.startswith("{") and i < len(wanted) - 1) for i, (w, h) in enumerate(zip(wanted, have))
    )


def app_routes(routes, prefix: str = "") -> list:
    """Every route of the app, one by one. FastAPI from 0.16x keeps an
    included router as one entry (no .path) instead of copying its routes in;
    the routes inside already carry the router's own prefix, so only the
    prefix given to include_router is added. Older FastAPI (the phone's) has
    plain routes only."""
    out = []
    for route in routes:
        if hasattr(route, "path"):
            out.append((prefix + route.path, route))
        elif hasattr(route, "original_router"):
            out += app_routes(route.original_router.routes, prefix + (route.include_context.prefix or ""))
    return out


def check_routes(app_paths: Iterable[str], features: Optional[dict[str, Feature]] = None) -> None:
    """Stops the start if a listed route isn't real - switching its feature
    off would refuse nothing."""
    paths = list(app_paths)
    for name, feature in (_LOADED if features is None else features).items():
        for route in feature.routes:
            if not any(_exists(route, p) for p in paths):
                raise ValueError(f"features.yaml: {name} lists {route}, which isn't a route of this app")


def disabled_feature_for(path: str, features: Optional[dict[str, Feature]] = None) -> Optional[str]:
    """The switched-off feature this URL belongs to, if any."""
    for name, feature in (_LOADED if features is None else features).items():
        if not feature.on and any(path == r or path.startswith(r + "/") for r in feature.routes):
            return name
    return None


# pkgutil, not open(): inside the Android app this package isn't a folder.
_LOADED = parse(
    (pkgutil.get_data("app.core", "features.yaml") or b"").decode("utf-8"),
    settings.features_platform or ("android" if settings.read_only_mode else "desktop"), settings.read_only_mode,
)
FEATURES: dict[str, bool] = {name: feature.on for name, feature in _LOADED.items()}
# What the website's demo can change in the page; empty everywhere else.
DEMO_EDIT: list[str] = [name for name, feature in _LOADED.items() if feature.edit]
