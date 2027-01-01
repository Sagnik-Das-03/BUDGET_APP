"""Learned rules and the rounds that learn them, with a made-up model."""
from contextlib import contextmanager
from datetime import date

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.api import llm
from app.api import training as api
from app.imports.demo_data import seed_demo_data
from app.llm import training
from app.llm.rules import Rules, key, weight
from app.models import AiRound, AiRule, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import CategorizeIn, SearchParseIn

MEANS = {"Transport": ["commute", "petrol"], "Food-Order": ["eating out", "takeaway"], "Shopping": ["gadgets", "takeaway"]}


@pytest.fixture
def profile(session):
    seed_demo_data(session, today=date.today())
    session.commit()
    return session


@pytest.fixture
def trainer(profile, monkeypatch):
    @contextmanager
    def same(_):
        yield profile
    monkeypatch.setattr(training, "session_for", same)
    monkeypatch.setattr(training, "ANSWER_SECONDS", 0.05)
    t = training.Trainer()
    monkeypatch.setattr(t, "_pick", lambda s: [(c, []) for c in CategoryRepository(s).list() if c.name in MEANS])
    t._db_file, t.state = "a.db", {"running": True, "words": [], "error": None}
    return t


def check(_, text):
    """Is sure about most, and thinks gadgets are something else."""
    return {"commute": "Transport", "petrol": "Transport", "eating out": "Food-Order", "takeaway": "Food-Order", "gadgets": "Subscriptions"}[text]


def learn(session, text, category, **counts):
    return Rules(session).learn(text, CategoryRepository(session).get_by_name(category), **counts)


def test_a_round_learns_what_the_second_look_confirms(profile, trainer):
    trainer._run(1, lambda name, *_: MEANS[name], check)
    assert trainer.state["error"] is None and not trainer.state["running"]
    assert Rules(profile).used() == {"commute": "Transport", "petrol": "Transport", "eating": "Food-Order", "takeaway": "Food-Order"}
    states = {w["text"]: w["state"] for w in trainer.state["words"]}
    assert states == {"commute": "learned", "petrol": "learned", "eating out": "learned", "takeaway": "learned", "gadgets": "unsure"}
    only = profile.scalar(select(AiRound))
    assert (only.words, only.before, only.after) == (5, 0, 4)


def test_the_next_round_starts_without_an_answer_and_knows_more(profile, trainer):
    trainer._run(2, lambda name, *_: MEANS[name], check)
    first, second = profile.scalars(select(AiRound).order_by(AiRound.id))
    assert (first.before, second.before) == (0, 4)


def test_the_answer_is_final(profile, trainer):
    trainer._run(1, lambda name, *_: MEANS[name], check)
    Rules(profile).said("Gadgets", CategoryRepository(profile).get_by_name("Shopping"))
    trainer.answered("a.db", "gadgets", "Shopping")
    assert Rules(profile).used()["gadget"] == "Shopping" and not trainer._open_questions()
    Rules(profile).not_this("gadgets", CategoryRepository(profile).get_by_name("Subscriptions"))
    assert Rules(profile).used()["gadget"] == "Shopping"
    Rules(profile).said("gadgets", None)
    assert "gadget" not in Rules(profile).used()


def test_transactions_weigh_more_than_the_model(profile):
    rule = learn(profile, "parking", "Shopping", right=2)
    assert weight(rule) == 0.75
    transport, account = CategoryRepository(profile).get_by_name("Transport"), AccountRepository(profile).default()
    for _ in range(3):
        TransactionRepository(profile).create(date=date.today(), description="Parking at mall", amount=40,
                                              transaction_type=TransactionType.expense, category=transport, account=account)
    Rules(profile).weigh_with_transactions()
    assert (rule.data_right, rule.data_wrong) == (0, 3) and weight(rule) == 0.3
    assert "parking" not in Rules(profile).used()


def test_search_and_categories_use_rules_before_the_model(profile, monkeypatch):
    def never(*a, **k):
        raise AssertionError("asked the model")
    monkeypatch.setattr(llm.llm_router, "complete_json", never)
    rule = learn(profile, "eating out", "Food-Order", right=2)
    out = llm.search_parse(SearchParseIn(text="eating out over 300"), profile)
    assert (out.category, out.amount_min, out.used_model) == (["Food-Order"], 300, False) and rule.uses == 1
    assert llm.categorize(CategorizeIn(description="Eating with friends"), profile).category == "Food-Order"


def test_a_search_teaches_too(profile, monkeypatch):
    asked = []
    monkeypatch.setattr(type(llm.llm_router), "ready", lambda self, task: True)
    monkeypatch.setattr(llm.llm_router, "complete_json", lambda *a, **k: asked.append(1) or {"category": "Transport"})
    assert llm.search_parse(SearchParseIn(text="commute last month"), profile).used_model
    again = llm.search_parse(SearchParseIn(text="commuting or commute"), profile)
    assert again.category == ["Transport"] and len(asked) == 2  # "commuting" was new, "commute" wasn't


def test_the_page(profile, trainer, monkeypatch):
    here = api.Profile("a.db", profile)
    monkeypatch.setattr(training, "trainer", trainer)
    monkeypatch.setattr(api, "trainer", trainer)
    trainer._run(1, lambda name, *_: MEANS[name], check)
    page = api.answer(api.AnswerIn(text="gadgets", category="Shopping"), here)
    best = page["rules"][0]
    assert (best["phrase"], best["category"], best["weight"], best["used"], best["said"]) == ("gadgets", "Shopping", 1.0, True, True)
    assert page["rounds"][0]["after"] == 4 and [w["text"] for w in page["state"]["words"] if w["state"] == "answered"] == ["gadgets"]
    assert len(api.forget(best["id"], here)["rules"]) == len(page["rules"]) - 1
    assert profile.get(AiRule, best["id"]) is None
    assert any("gadgets: written for Shopping, the second look says Subscriptions" in line["text"] for line in page["state"]["log"])
    assert training.Trainer().state_for("b.db") == {"running": False, "elsewhere": False}
    assert key("Eating out!") == "eating"


@pytest.mark.parametrize("active, asked, opens", [("mine", None, True), ("mine", "other", False), ("admin", "other", True), ("admin", None, False)])
def test_only_the_admin_trains_another_profile(profile, monkeypatch, active, asked, opens):
    @contextmanager
    def same(_):
        yield profile
    monkeypatch.setattr(api, "session_for", same)
    monkeypatch.setattr(api.registry, "get_active", lambda: active)
    monkeypatch.setattr(api.registry, "get_db_file", lambda name: f"{name}.db")
    if opens:
        assert next(api.open_profile(asked)).db_file == f"{asked or active}.db"
    else:
        with pytest.raises(HTTPException):
            next(api.open_profile(asked))


def test_the_models_list_is_read_however_it_is_written():
    assert api.read_words("**Category: Transport (Auto)**\n**Words:** car, Bus, ride share") == ["car", "bus", "ride share"]
    assert api.read_words("Words:  \n- gift wrap  \n- cards\n- cards") == ["gift wrap", "cards"]
    assert api.read_words("") == []


def test_one_bad_answer_skips_its_category_only(profile, trainer):
    def write(name, *_):
        if name == "Shopping":
            raise ValueError("Unterminated string")
        return MEANS[name] + ["bus", "train", "taxi", "ferry", "tram"] if name == "Transport" else MEANS[name]
    trainer._run(1, write, lambda _, text: "Food-Order" if text in MEANS["Food-Order"] else "Transport")
    assert trainer.state["error"] is None and any("Shopping couldn't be read" in line["text"] for line in trainer.state["log"])
    assert [w["text"] for w in trainer.state["words"] if w["group"] == "Transport"] == ["commute", "petrol", "bus", "train"]


def test_words_it_was_shown_are_not_new(profile, trainer, monkeypatch):
    monkeypatch.setattr(trainer, "_pick", lambda s: [(CategoryRepository(s).get_by_name("Transport"), ["Cab ride", "Bus"])])
    trainer._run(1, lambda *_: ["cabs", "ride", "bus", "petrol"], check)
    assert [w["text"] for w in trainer.state["words"]] == ["petrol"]


def test_no_words_at_all_says_so(profile, trainer):
    trainer._run(1, lambda *_: [], check)
    assert "no usable words" in trainer.state["error"] and profile.scalar(select(AiRound)) is None


def test_a_model_that_cant_start_stops_the_round_with_why(profile, trainer):
    from app.llm.config import ModelCantLoad
    asked = []

    def write(name, *_):
        asked.append(name)
        raise ModelCantLoad("some_web_build", "cpu", RuntimeError("litert_lm_engine_create failed with status NOT_FOUND"))
    trainer._run(1, write, check)
    # Stopped at the first category, saying what to do, not "couldn't be read" for each.
    assert len(asked) == 1
    assert "can't be started on this computer's processor" in trainer.state["error"] and "Admin page" in trainer.state["error"]
    assert not any("couldn't be read" in line["text"] for line in trainer.state.get("log", []))
