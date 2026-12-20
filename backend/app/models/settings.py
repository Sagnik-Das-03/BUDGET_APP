"""What the user chose: settings and saved views."""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class AppSetting(Base):
    """Generic runtime-editable key/value store - e.g. a sync interval override
    from the UI - that takes effect immediately and survives restarts, unlike
    .env (which needs a restart to pick up). Not for secrets - those stay in .env."""
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class SavedView(Base):
    """A named combination of Transactions-page filters (e.g. "Personal
    Expenses") - previously kept only in the browser's localStorage, so it
    never survived a different browser/device and nothing server-side (Ask
    included) could reference it by name."""
    __tablename__ = "saved_views"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    filters: Mapped[str] = mapped_column(Text, nullable=False)  # JSON-encoded ViewFilters
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    # The Sheets tab (named after this view) that mirrors it - see
    # app/sync/reports.py's regenerate_saved_view_tab. None until the first
    # successful sync, same pattern as MonthlyPeriod.sheet_gid above.
    sheet_gid: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
