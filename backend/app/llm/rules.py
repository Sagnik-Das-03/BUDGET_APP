"""What this profile's words mean: "petrol" is Transport. Learned by the
training rounds (app/llm/training.py), from searches, and from the user's
answers, and used by every AI feature before the model is asked, because a
rule answers at once and the model takes about ten seconds.

Each rule keeps the evidence for and against it, and its weight is worked out
from that, so a rule that stops being right stops being used."""
import re
from typing import Optional

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.models import AiRule, Category, Transaction

USED_FROM = 0.6  # the weight from which a rule is used
SURE_FROM = 0.75  # enough to overrule the model

FILLER = set("""a about all am an any anything are at by did do does every everything find for from get give gave got had has have how i in is it
 list made make many me money much my of on only out paid pay payment payments please pull see show some something than that the them there these
 thing things this to total transaction transactions txn txns up was we were what whats when where which with you biggest highest largest smallest
 lowest top latest recent bill bills amount amounts amounting costing cost costs item items stuff related""".split())


def words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def stem(word: str) -> str:
    """Enough to see that "rides" is "ride" and "gifts" is "gift"."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def key(text: str) -> str:
    """The same for every way of writing it: "Eating out" and "eating"."""
    return " ".join(stem(w) for w in words(text) if w not in FILLER)


def weight(rule: AiRule) -> float:
    """0 to 1. The user's word is final; a transaction counts twice as much as
    the model, up to five of them."""
    if rule.said is not None:
        return 1.0 if rule.said else 0.0
    right = 1 + rule.model_right + 2 * min(rule.data_right, 5)
    wrong = 1 + rule.model_wrong + 2 * min(rule.data_wrong, 5)
    return right / (right + wrong)


def starting_with(column, word: str):
    """Some word of the column starts with this one."""
    text = func.lower(column)
    return or_(text.startswith(word, autoescape=True), text.contains(f" {word}", autoescape=True))


class Rules:
    def __init__(self, session: Session):
        self.session = session

    def all(self) -> list[tuple[AiRule, Category]]:
        return [tuple(r) for r in self.session.execute(select(AiRule, Category).join(Category, AiRule.category_id == Category.id))]

    def used(self, least: float = USED_FROM) -> dict[str, str]:
        """phrase -> category, the heaviest where there are several."""
        best: dict[str, tuple[float, str]] = {}
        for rule, category in self.all():
            w = weight(rule)
            if w >= least and w > best.get(rule.phrase, (0, ""))[0]:
                best[rule.phrase] = (w, category.name)
        return {phrase: name for phrase, (_, name) in best.items()}

    def mentioned(self, text: str, least: float = SURE_FROM) -> dict[str, str]:
        """The rules whose phrase is in this text, longest phrase first."""
        padded = f" {key(text)} "
        found = {p: c for p, c in self.used(least).items() if f" {p} " in padded}
        return dict(sorted(found.items(), key=lambda f: -len(f[0])))

    def learn(self, text: str, category: Category, *, right: int = 0, wrong: int = 0) -> Optional[AiRule]:
        phrase = key(text)
        if not phrase or len(phrase) > 80:
            return None
        rule = self.session.scalar(select(AiRule).where(AiRule.phrase == phrase, AiRule.category_id == category.id))
        if not rule:
            rule = AiRule(phrase=phrase, text=text[:80], category_id=category.id, model_right=0, model_wrong=0, data_right=0, data_wrong=0, uses=0)
            self.session.add(rule)
        rule.model_right += right
        rule.model_wrong += wrong
        self.session.flush()
        return rule

    def said(self, text: str, category: Optional[Category]) -> None:
        """The user's answer: it means this category, or none of them."""
        phrase = key(text)
        if category:
            self.learn(text, category)
        for rule in self.session.scalars(select(AiRule).where(AiRule.phrase == phrase)):
            rule.said = bool(category) and rule.category_id == category.id
        self.session.flush()

    def not_this(self, text: str, category: Category) -> None:
        """The user: it doesn't mean this one. Other meanings stay."""
        self.learn(text, category).said = False
        self.session.flush()

    def count_use(self, phrases: list[str]) -> None:
        for rule in self.session.scalars(select(AiRule).where(AiRule.phrase.in_(phrases))):
            if weight(rule) >= USED_FROM:
                rule.uses += 1
        self.session.flush()

    def weigh_with_transactions(self) -> None:
        """Where do the transactions with these words really belong?"""
        for rule, _ in self.all():
            counts = dict(self.session.execute(
                select(Transaction.category_id, func.count()).where(
                    Transaction.deleted_at.is_(None), and_(*(starting_with(Transaction.description, w) for w in rule.phrase.split())),
                ).group_by(Transaction.category_id)).all())
            rule.data_right = counts.pop(rule.category_id, 0)
            rule.data_wrong = sum(counts.values())
        self.session.flush()
