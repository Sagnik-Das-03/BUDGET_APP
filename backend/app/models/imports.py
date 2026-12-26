"""An import being reviewed: kept in the profile, so a long statement can be
gone through page by page, over days if need be."""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class ImportDraft(Base):
    """One per profile at most: a new file replaces it (app/imports/drafts.py).
    `rows`: JSON, each {"row": the preview row, "selected", "category",
    "guessing": the AI may still change its category}.
    `undo`: JSON, the last page added, so it can be taken back:
    {"ids": the transactions it made, "rows": [[where it was, the row], ...]}."""
    __tablename__ = "import_drafts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    kind: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    account: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    remembered: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    skipped_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    undo: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
