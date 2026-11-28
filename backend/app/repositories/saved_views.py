from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SavedView


class SavedViewRepository:
    def __init__(self, session: Session):
        self.session = session

    def list(self) -> list[SavedView]:
        return list(self.session.scalars(select(SavedView).order_by(SavedView.created_at)))

    def get(self, view_id: int) -> Optional[SavedView]:
        return self.session.get(SavedView, view_id)

    def get_by_name(self, name: str) -> Optional[SavedView]:
        return self.session.scalar(select(SavedView).where(SavedView.name == name))

    def create(self, name: str, filters_json: str) -> SavedView:
        view = SavedView(name=name, filters=filters_json)
        self.session.add(view)
        self.session.flush()
        return view

    def upsert(self, name: str, filters_json: str) -> SavedView:
        """By name, not id - used wherever a view travels as plain data
        (Android's Config-tab pull, the tenant export/import bundle) rather
        than through the normal create()-with-a-fresh-id API flow, so
        re-applying the same source twice updates the existing view instead
        of piling up duplicates."""
        view = self.get_by_name(name)
        if view:
            view.filters = filters_json
            self.session.flush()
            return view
        return self.create(name, filters_json)

    def delete(self, view_id: int) -> bool:
        view = self.get(view_id)
        if not view:
            return False
        self.session.delete(view)
        self.session.flush()
        return True
