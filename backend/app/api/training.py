"""The AI training page: start rounds, watch them, answer, see the rules."""
import re
from typing import NamedTuple, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.llm import category_for
from app.security.auth import is_admin_profile_active
from app.core.db import session_for
from app.llm.router import llm_router
from app.llm import rules_share
from app.llm.rules import Rules
from app.llm.training import MAX_ROUNDS, overview, trainer
from app.models import AiRule
from app.repositories.categories import CategoryRepository
from app.security.user_registry import ADMIN_USERNAME, registry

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
    with session_for(db_file) as session:
        yield Profile(db_file, session)


def read_words(answer: str) -> list[str]:
    """The model's list, whether it used commas, lines or bullets."""
    listed = re.split(r"words\W*:", answer, flags=re.IGNORECASE)[-1]
    found = (re.sub(r"[^\w\s&'-]|_", " ", part).strip(" -'").lower() for part in re.split(r"[,;\n]", listed))
    return list(dict.fromkeys(w for w in found if w))


def write_words(category: str, examples: list[str], known: list[str]) -> list[str]:
    # Plain text on purpose: forced into JSON, this model wrote "bytes" for rent.
    avoid = f"\nNot these: {', '.join(known[-12:])}" if known else ""
    answer = llm_router.complete(
        "query_parse", f"Category: {category} ({', '.join(examples)}){avoid}\nWords:",
        system_message=(
            "You list search words. Someone searches their own spending and types an everyday word. For a category, list "
            "words that mean it or are things bought in it. One or two plain English words each. No shop names, no "
            "general words like money, bill or payment.\n"
            "Example\nCategory: Medical (Pharmacy, Doctor visit)\n"
            "Words: medicine, hospital, dentist, health checkup, blood test, eye test"
        ),
        max_output_tokens=48,
    )
    return read_words(answer)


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
    if not llm_router.ready("query_parse"):
        raise HTTPException(503, llm_router.reason("query_parse"))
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


# ---------- sharing the rules (app/llm/rules_share.py) ----------

def _profile_name(profile: Optional[str]) -> str:
    return profile or registry.get_active() or ""


@router.get("/rules/file")
def rules_file(profile: Optional[str] = None, p: Profile = Depends(open_profile)):
    """The rules in use, as a file for someone else's app: words and category
    names only, no transactions or amounts."""
    from fastapi.responses import JSONResponse
    name = _profile_name(profile)
    return JSONResponse(rules_share.file_for(p.session, name),
                        headers={"Content-Disposition": f'attachment; filename="{_safe(name)} rules.json"'})


def _safe(name: str) -> str:
    return re.sub(r"[^\w -]", "", name)[:40] or "profile"


class RulesIn(BaseModel):
    file: dict


@router.post("/rules/file")
def take_rules_file(payload: RulesIn, p: Profile = Depends(open_profile)):
    try:
        items = rules_share.check_file(payload.file)
        return rules_share.take(p.session, items)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None


class CopyIn(BaseModel):
    to: str = Field(min_length=1, max_length=64)


@router.post("/rules/copy")
def copy_rules(payload: CopyIn, profile: Optional[str] = None, p: Profile = Depends(open_profile)):
    """To another profile of the same account."""
    why_not = rules_share.same_account(_profile_name(profile), payload.to)
    if why_not:
        raise HTTPException(400, why_not)
    items = rules_share.shared(p.session)
    with session_for(registry.get_db_file(payload.to)) as target:
        return rules_share.take(target, items)


@router.get("/rules/copy_to")
def copy_targets(profile: Optional[str] = None, p: Profile = Depends(open_profile)):
    """The account's other profiles, for the Copy rules list."""
    source = _profile_name(profile)
    account = registry.account_for_tenant(source)
    return [u["username"] for u in registry.tenants_for_account(account)
            if u["username"] != source] if account else []
