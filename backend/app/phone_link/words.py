"""What each profile's words mean (app/llm/rules.py), taken to the phone by the
link so quick add can guess a category the phone has never seen: "petrol" is
Transport. The phone has no model and no training rounds of its own.

Only the meaning travels, as in app/llm/rules_share.py: the words and the
category's name, never a transaction or an amount. Only the profiles of the
accounts on that link, inside its encryption, and only when the phone doesn't
hold them already (it answers with a hash, like the reader keys)."""
import hashlib
import json
from typing import Optional

from app.core import paths
from app.phone_link.store import JsonFile

MAX_PER_PROFILE = 2000
_file = JsonFile(paths.PHONE_WORDS, {"profiles": {}})


# ---------- the desktop ----------

def for_phone(profiles: list[dict]) -> dict[str, list[list[str]]]:
    """profile -> [[words, category], ...], for these registry entries."""
    from app.core.db import session_for
    from app.llm import rules_share
    out = {}
    for user in profiles:
        with session_for(user["db_file"]) as session:
            rules = rules_share.shared(session)[:MAX_PER_PROFILE]
        out[user["username"]] = [[r["words"], r["category"]] for r in rules]
    return out


def words_hash(words) -> str:
    return hashlib.sha256(json.dumps(words, sort_keys=True).encode()).hexdigest()


# ---------- the phone ----------

def take(sent: object) -> None:
    """Keeps what the desktop sent, in place of what was there: a profile or
    an account taken off the link takes its words with it."""
    kept = {}
    for profile, rules in (sent.items() if isinstance(sent, dict) else ()):
        if isinstance(profile, str) and isinstance(rules, list):
            kept[profile] = [[r[0][:80], r[1][:64]] for r in rules[:MAX_PER_PROFILE]
                             if isinstance(r, list) and len(r) == 2 and all(isinstance(x, str) for x in r)]
    if kept != held():
        _file.write({"profiles": kept})


def held() -> dict:
    return _file.read()["profiles"]


def held_hash() -> str:
    return words_hash(held())


def forget() -> None:
    _file.path.unlink(missing_ok=True)


def guess(profile: str, description: str, categories: dict[str, bool], is_income: bool) -> Optional[str]:
    """The category of the longest learned phrase in the description, among
    `categories` (name -> is income) of the right kind."""
    from app.llm.rules import key
    padded = f" {key(description)} "
    found = [(len(phrase), category) for words, category in held().get(profile, [])
             if (phrase := key(words)) and f" {phrase} " in padded and categories.get(category) == is_income]
    return max(found)[1] if found else None
