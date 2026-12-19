"""The AI training page: start rounds, watch them, answer, see the rules."""
from typing import NamedTuple, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.llm import category_for
from app.auth import is_admin_profile_active
from app.db import create_empty_db, session_for
from app.llm.router import llm_router
from app.llm.rules import Rules
from app.llm.training import MAX_ROUNDS, WORDS_EACH, overview, trainer
from app.models import AiRule
from app.repositories.categories import CategoryRepository
from app.user_registry import ADMIN_USERNAME, registry

router = APIRouter(prefix="/api/llm/training", tags=["llm"])


class Profile(NamedTuple):
    db_file: str
    session: Session


def open_profile(profile: Optional[str] = None):
    """The open profile, or for the admin the one they chose."""
    active = registry.get_active()
    name = profile or active
    db_file = registry.get_db_file(name) if name else None
    if profile and profile != active and not is_admin_profile_active():
        raise HTTPException(403, "Only the admin can train another profile")
    if not db_file or name == ADMIN_USERNAME:
        raise HTTPException(409, "Choose a profile")
    create_empty_db(db_file)  # one saved by an older version has no tables for this
    with session_for(db_file) as session:
        yield Profile(db_file, session)


def write_words(category: str, examples: list[str], known: list[str]) -> list[str]:
    avoid = f" Not these, they are known already: {', '.join(known[-12:])}." if known else ""
    answer = llm_router.complete_json(
        "query_parse",
        f'Category: "{category}"\nTransactions in it: {", ".join(examples)}\n'
        f"Write {WORDS_EACH} other everyday words for it.{avoid}",
        system_message=(
            "People search their own spending with everyday words. For a category, write short words (one or two each, "
            "in English or Hinglish) that someone might type and that clearly mean this category. No shop names, no "
            "amounts, no dates, and none of the words given."
        ),
        schema={"type": "object", "properties": {"words": {"type": "array", "items": {"type": "string", "maxLength": 24},
                                                           "minItems": WORDS_EACH, "maxItems": WORDS_EACH}},
                "required": ["words"], "additionalProperties": False},
        max_output_tokens=80,
    )
    return [w for w in answer.get("words", []) if isinstance(w, str)]


class StartIn(BaseModel):
    rounds: int = Field(default=1, ge=1, le=MAX_ROUNDS)


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=80)
    category: Optional[str] = None  # none of them
    wrong: bool = False  # it does not mean this category


@router.get("")
def get_training(p: Profile = Depends(open_profile)):
    return overview(p.session, p.db_file)


@router.post("/start")
def start(payload: StartIn, p: Profile = Depends(open_profile)):
    if not llm_router.available:
        raise HTTPException(503, "AI features are not available")
    if not trainer.start(p.db_file, payload.rounds, write_words, category_for):
        raise HTTPException(409, "A training is already running")
    return overview(p.session, p.db_file)


@router.post("/stop")
def stop(p: Profile = Depends(open_profile)):
    if trainer.state_for(p.db_file)["running"]:
        trainer.stop()
    return {"stopping": True}


@router.post("/continue")
def go_on(p: Profile = Depends(open_profile)):
    if trainer.state_for(p.db_file)["running"]:
        trainer.go_on()
    return {"continuing": True}


@router.post("/answer")
def answer(payload: AnswerIn, p: Profile = Depends(open_profile)):
    category = CategoryRepository(p.session).get_by_name(payload.category) if payload.category else None
    if payload.category and not category:
        raise HTTPException(404, f"No category {payload.category!r}")
    if payload.wrong and category:
        Rules(p.session).not_this(payload.text, category)
        p.session.commit()
    else:
        Rules(p.session).said(payload.text, category)
        p.session.commit()
        trainer.answered(p.db_file, payload.text, payload.category)
    return overview(p.session, p.db_file)


@router.delete("/rules/{rule_id}")
def forget(rule_id: int, p: Profile = Depends(open_profile)):
    rule = p.session.get(AiRule, rule_id)
    if not rule:
        raise HTTPException(404, "No such rule")
    p.session.delete(rule)
    p.session.commit()
    return overview(p.session, p.db_file)
