"""A profile's learned words, copied to another of the account's profiles or
shared in a file: only words and category names travel, and the other
profile's own words and transactions keep the last say."""
import json
from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.llm import rules_share
from app.llm.rules import Rules, weight
from app.core.db import Base
from app.models import AiRule, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository


@pytest.fixture
def other():
    """A second profile's database."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(bind=engine)
    s = sessionmaker(bind=engine, expire_on_commit=False)()
    CategoryRepository(s).ensure_defaults()
    AccountRepository(s).ensure_default()
    s.commit()
    yield s
    s.close()
    engine.dispose()


def learn(session, text, category, **counts):
    return Rules(session).learn(text, CategoryRepository(session).get_by_name(category), **counts)


def test_only_words_in_use_travel_and_never_an_amount(session):
    learn(session, "petrol", "Transport", right=3)
    learn(session, "gadgets", "Shopping", wrong=4)  # not in use: not shared
    Rules(session).said("chai", CategoryRepository(session).get_by_name("Food-Order"))
    session.commit()
    out = rules_share.file_for(session, "Household")
    assert {r["words"] for r in out["rules"]} == {"petrol", "chai"}
    assert set(out["rules"][0]) == {"words", "category", "right", "wrong"}  # nothing about money
    json.dumps(out)  # a plain file


def test_another_profile_takes_what_it_lacks_and_keeps_its_own(session, other):
    learn(session, "petrol", "Transport", right=3)
    learn(session, "takeaway", "Food-Order", right=3)
    learn(session, "fees", "Utilities", right=3)
    learn(other, "takeaway", "Shopping", right=3)  # the other profile's own meaning
    CategoryRepository(other).get_by_name("Utilities").name = "Bills"  # it calls it something else
    other.commit()
    result = rules_share.take(other, rules_share.shared(session))
    assert result == {"added": 1, "kept": 1, "skipped": [{"words": "fees", "category": "Utilities"}]}
    assert Rules(other).used() == {"petrol": "Transport", "takeaway": "Shopping"}


def test_the_users_own_answer_is_only_a_strong_hint_elsewhere(session, other):
    Rules(session).said("chai", CategoryRepository(session).get_by_name("Food-Order"))
    session.commit()
    rules_share.take(other, rules_share.shared(session))
    rule = other.query(AiRule).one()
    assert rule.said is None and weight(rule) >= 0.75


def test_the_other_profiles_transactions_outvote_a_shared_word(session, other):
    learn(session, "metro", "Shopping", right=3)  # wrong where it came from
    session.commit()
    for _ in range(3):  # here, metro is clearly Transport
        TransactionRepository(other).create(
            date=date(2026, 12, 1), description="Metro card", amount=100, transaction_type=TransactionType.expense,
            category=CategoryRepository(other).get_by_name("Transport"), account=AccountRepository(other).default())
    other.commit()
    rules_share.take(other, rules_share.shared(session))
    assert "metro" not in Rules(other).used()


@pytest.mark.parametrize("bad", [
    [], {"kind": "something else"}, {"kind": rules_share.KIND, "version": 99, "rules": []},
    {"kind": rules_share.KIND, "version": 1}, {"kind": rules_share.KIND, "version": 1, "rules": [{"words": 5}]},
])
def test_a_file_that_isnt_a_rules_file_is_refused(bad):
    with pytest.raises(ValueError):
        rules_share.check_file(bad)


def test_a_file_cant_carry_too_many_rules_or_wild_numbers(other):
    item = {"words": "x" * 500, "category": "Transport", "right": 10 ** 9, "wrong": -5}
    (checked,) = rules_share.check_file({"kind": rules_share.KIND, "version": 1, "rules": [item]})
    assert (len(checked["words"]), checked["right"], checked["wrong"]) == (80, 1000, 0)
    with pytest.raises(ValueError):
        rules_share.take(other, [checked] * (rules_share.MAX_RULES + 1))


def test_copied_only_to_an_active_profile_of_the_same_account(monkeypatch):
    from app.security import user_registry
    accounts = {"Household": "demo", "Personal": "demo", "Theirs": "someone", "admin": None}

    class Registry:
        def account_for_tenant(self, name):
            return accounts.get(name)

        def tenants_for_account(self, account):  # Old is in the trash: not listed
            return [{"username": n} for n, a in accounts.items() if a == account]
    monkeypatch.setattr(user_registry, "registry", Registry())
    assert rules_share.same_account("Household", "Personal") is None
    for target in ("Household", "Theirs", "admin", "Old", "nobody"):
        assert rules_share.same_account("Household", target), target


def test_copy_moves_the_words_into_the_other_profiles_database(session, other, monkeypatch):
    from contextlib import contextmanager

    from fastapi import HTTPException

    from app.api import training as api
    from app.security import user_registry
    learn(session, "petrol", "Transport", right=3)
    session.commit()

    class Registry:
        def get_active(self):
            return "Household"

        def get_db_file(self, name):
            return f"{name}.db"

        def account_for_tenant(self, name):
            return {"Household": "demo", "Personal": "demo"}.get(name)

        def tenants_for_account(self, account):
            return [{"username": "Household"}, {"username": "Personal"}] if account == "demo" else []
    monkeypatch.setattr(user_registry, "registry", Registry())
    monkeypatch.setattr(api, "registry", Registry())
    opened = []

    @contextmanager
    def open_db(db_file):
        opened.append(db_file)
        yield other
    monkeypatch.setattr(api, "session_for", open_db)
    me = api.Profile("Household.db", session)
    assert api.copy_targets(None, me) == ["Personal"]
    assert api.copy_rules(api.CopyIn(to="Personal"), None, me) == {"added": 1, "kept": 0, "skipped": []}
    assert opened == ["Personal.db"] and Rules(other).used() == {"petrol": "Transport"}
    with pytest.raises(HTTPException):
        api.copy_rules(api.CopyIn(to="Someone"), None, me)
    taken = api.take_rules_file(api.RulesIn(file=rules_share.file_for(session, "Household")), api.Profile("Personal.db", other))
    assert taken == {"added": 0, "kept": 1, "skipped": []}  # it has petrol now
