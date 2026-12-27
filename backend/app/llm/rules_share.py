"""Sharing what a profile's words mean (app/llm/rules.py): copied to another
of the account's profiles, or in a file for someone else's app.

Only the meaning travels: the words, the category's name and the evidence the
model gave. Never a transaction, an amount or the user's own answers ("said"):
in another profile they are only a strong hint, which that profile's own
transactions can outvote (rules.weigh_with_transactions), and a word that
profile already knows keeps its own meaning."""
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.llm import rules as rules_mod
from app.llm.rules import Rules
from app.models import AiRule
from app.repositories.categories import CategoryRepository

KIND = "budget-tracker-ai-rules"
VERSION = 1
MAX_RULES = 5000
SAID_EVIDENCE = 3  # what the user's own yes counts as elsewhere: a weight of 0.8


def shared(session: Session) -> list[dict]:
    """The rules in use, one meaning per phrase (the heaviest)."""
    best: dict[str, tuple[float, dict]] = {}
    for rule, category in Rules(session).all():
        w = rules_mod.weight(rule)
        if w < rules_mod.USED_FROM or w <= best.get(rule.phrase, (0.0, {}))[0]:
            continue
        right = max(rule.model_right, SAID_EVIDENCE if rule.said else 0)
        best[rule.phrase] = (w, {"words": rule.text, "category": category.name,
                                 "right": right, "wrong": 0 if rule.said else rule.model_wrong})
    return sorted((r for _, r in best.values()), key=lambda r: (r["category"], r["words"]))


def file_for(session: Session, profile: str) -> dict:
    return {"kind": KIND, "version": VERSION, "from": profile, "rules": shared(session)}


def take(session: Session, items: list[dict]) -> dict:
    """Adds the rules this profile doesn't have. A phrase it already has (in
    any category) keeps its own meaning; a category it lacks is listed."""
    if len(items) > MAX_RULES:
        raise ValueError(f"At most {MAX_RULES} rules at a time.")
    known = set(session.scalars(select(AiRule.phrase)))
    categories = CategoryRepository(session)
    added, kept, skipped = 0, 0, []
    for item in items:
        phrase = rules_mod.key(item["words"])
        if not phrase or len(phrase) > 80:
            continue
        if phrase in known:
            kept += 1
            continue
        category = categories.get_by_name(item["category"])
        if not category:
            skipped.append({"words": item["words"], "category": item["category"]})
            continue
        session.add(AiRule(phrase=phrase, text=item["words"][:80], category_id=category.id,
                           model_right=max(0, int(item.get("right") or 0)), model_wrong=max(0, int(item.get("wrong") or 0)),
                           data_right=0, data_wrong=0, uses=0))
        known.add(phrase)
        added += 1
    session.flush()
    if added:
        Rules(session).weigh_with_transactions()  # this profile's own transactions have their say
    session.commit()
    return {"added": added, "kept": kept, "skipped": skipped}


def check_file(data: object) -> list[dict]:
    """The rules of a file someone made with file_for(), or ValueError."""
    if not isinstance(data, dict) or data.get("kind") != KIND:
        raise ValueError("That isn't a rules file from Budget Tracker.")
    if data.get("version") != VERSION:
        raise ValueError("That rules file is from another version of the app.")
    items = data.get("rules")
    if not isinstance(items, list):
        raise ValueError("That rules file has no rules in it.")
    out = []
    for item in items:
        if not (isinstance(item, dict) and isinstance(item.get("words"), str) and isinstance(item.get("category"), str)):
            raise ValueError("That rules file is damaged.")
        out.append({"words": item["words"][:80], "category": item["category"][:64],
                    "right": _count(item.get("right")), "wrong": _count(item.get("wrong"))})
    return out


def _count(value: object) -> int:
    return min(max(value, 0), 1000) if isinstance(value, int) and not isinstance(value, bool) else 0


def same_account(source: str, target: str) -> Optional[str]:
    """Why `target` can't take `source`'s rules, or None if it can."""
    from app.security.user_registry import ADMIN_USERNAME, registry
    if target == source:
        return "That's the profile the rules are from."
    account = registry.account_for_tenant(source)
    if target == ADMIN_USERNAME or not account:
        return "Rules can only be copied to a profile in the same account."
    if target not in {u["username"] for u in registry.tenants_for_account(account)}:  # trashed ones aren't
        return "Rules can only be copied to a profile in the same account."
    return None
