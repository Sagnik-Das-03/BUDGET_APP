"""Which features this host offers, read from features.yaml next to this file
(the one place to switch something off for the desktop or the phone). The
frontend gets the same answer through GET /api/sync/config."""
import logging
import pkgutil
from typing import Optional

import yaml

from app.config import settings

logger = logging.getLogger("budget_tracker.features")

# feature -> the URLs that exist only for it, refused while it's off. Pages
# built from shared endpoints (Compare, Settings) have none of their own.
_PATHS: dict[str, tuple[str, ...]] = {
    "import": ("/api/imports",),
    "conflicts": ("/api/conflicts",),
    "compare": (),
    "trash": ("/api/transactions/trash",),
    "settings": (),
    "sync_logs": ("/api/sync/logs",),
    "ai": ("/api/llm",),
    "admin": ("/api/users/admin/activate",),
    "docs": ("/docs", "/api/docs", "/api/schema"),
}
_NEED_WRITING = {"import", "conflicts"}


def parse(text: str, platform: str, read_only: bool) -> dict[str, bool]:
    """Strict on purpose: a typo in the file should stop the start with a
    sentence saying where, not quietly leave a feature on."""
    data = yaml.safe_load(text) or {}
    if set(data) != set(_PATHS):
        wrong = sorted(set(data) ^ set(_PATHS))
        raise ValueError(f"features.yaml: unknown or missing feature(s): {', '.join(map(str, wrong))}")
    out = {}
    for name, row in data.items():
        value = row.get(platform) if isinstance(row, dict) else None
        if not isinstance(value, bool):
            raise ValueError(f"features.yaml: {name} needs '{platform}: true' or '{platform}: false'")
        if value and read_only and name in _NEED_WRITING:
            logger.warning("features.yaml: %s needs editing, which this read-only host can't do - left off", name)
            value = False
        out[name] = value
    return out


# pkgutil, not open(): inside the Android app this package isn't a folder.
FEATURES = parse(
    (pkgutil.get_data("app", "features.yaml") or b"").decode("utf-8"),
    "android" if settings.read_only_mode else "desktop", settings.read_only_mode,
)


def disabled_feature_for(path: str, features: Optional[dict[str, bool]] = None) -> Optional[str]:
    """The switched-off feature this URL belongs to, if any."""
    for name, on in (FEATURES if features is None else features).items():
        if not on and any(path == p or path.startswith(p + "/") for p in _PATHS[name]):
            return name
    return None
