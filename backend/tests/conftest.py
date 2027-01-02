import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core import concurrency
from app.core.db import Base

concurrency.STRICT = True  # a model asked while a write is held fails the test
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
def _keys_apart(tmp_path, monkeypatch):
    """Every test stores Google keys in a folder of its own. In one shared
    folder, a key one test set (the account "Asha"'s writer, say) was found
    by the next test in the same worker, and that one failed now and then."""
    from app.security import credentials_crypto
    monkeypatch.setattr(credentials_crypto, "CREDENTIALS_DIR", tmp_path / "credentials")


@pytest.fixture(autouse=True)
def _profile_engines_apart(monkeypatch):
    """A request's profile is opened by its file name (app/core/db.py
    _other_engines): one test's file, still on disk, must never answer for
    the same name in the next test's folder."""
    from app.core import db
    monkeypatch.setattr(db, "_other_engines", {})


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
    from app.phone_link import errors
    from app.phone_link.store import JsonFile
    monkeypatch.setattr(errors, "_file", JsonFile(tmp_path / "phone_errors.json", {"phones": {}}))


_MODEL_CALLS = {"complete", "complete_json", "complete_stream", "_raw_complete"}


@pytest.fixture(autouse=True)
def _a_made_up_model_is_still_the_ai(monkeypatch):
    """Once a model answers, only the AI's own tables are written
    (app/core/ai_writes.py). Tests put made-up answers in place of the model
    calls, so those count as the model too: a test of an AI feature that
    changes a transaction afterwards fails, as the app would refuse it.
    Nothing it marks outlives the test."""
    from app.core import ai_writes
    from app.llm.router import LLMRouter

    token = ai_writes._model_answered.set(False)
    original = pytest.MonkeyPatch.setattr

    def setattr_(self, target, name, *rest, **kwargs):
        is_router = isinstance(target, LLMRouter) or target is LLMRouter
        if is_router and name in _MODEL_CALLS and rest and callable(rest[0]):
            fake = rest[0]

            def answering(*args, **kw):
                ai_writes.model_answering()
                return fake(*args, **kw)
            rest = (answering, *rest[1:])
        return original(self, target, name, *rest, **kwargs)
    monkeypatch.setattr(pytest.MonkeyPatch, "setattr", setattr_)
    yield
    ai_writes._model_answered.reset(token)
