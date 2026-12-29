import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core.db import Base
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    s = Session()
    CategoryRepository(s).ensure_defaults()
    AccountRepository(s).ensure_default()
    s.commit()
    try:
        yield s
    finally:
        s.close()
        engine.dispose()


@pytest.fixture()
def sheets():
    from tests.fakes import FakeGoogleSheetsService
    return FakeGoogleSheetsService()


@pytest.fixture(autouse=True)
def _nothing_kept_between_tests():
    """What All profiles keeps per profile file (app/core/profile_cache.py)
    starts empty in every test, and is emptied after it."""
    from app.core import profile_cache
    profile_cache.forget()
    yield
    profile_cache.forget()


@pytest.fixture(autouse=True)
def _timings_apart(tmp_path, monkeypatch):
    """Speed and errors (app/core/timings.py) go to a file of each test's own,
    never next to the real profiles: syncs and AI answers in tests are timed too."""
    from app.core import timings
    monkeypatch.setattr(timings, "PATH", tmp_path / "timings.json")
    monkeypatch.setattr(timings, "_days", None)
