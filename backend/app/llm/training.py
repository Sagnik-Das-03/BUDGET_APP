"""Training rounds: the app finds out which words mean which category here.

A round has four steps. The model writes everyday words for a few categories,
so the right answer is known. Then it is asked about each word again without
being told, and the rule gets a point for or against. All rules are weighed
against the profile's transactions. Last, the user is asked about the words
that stayed unsure; without an answer the next round starts anyway, and they
stay unused.

The model itself doesn't change. What grows is the list of rules
(app/llm/rules.py), which answers at once where the model takes seconds."""
import json
import logging
import random
import threading
import time
from datetime import date, timedelta
from typing import Callable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import session_for
from app.llm.config import ModelCantLoad
from app.llm import search
from app.llm.rules import USED_FROM, Rules, key, weight, words
from app.models import AiRound, AiRule, Category, Transaction
from app.repositories.categories import CategoryRepository

logger = logging.getLogger("budget_tracker.training")

CATEGORIES_A_ROUND = 3
WORDS_EACH = 4
ANSWER_SECONDS = 60
MAX_ROUNDS = 5

# Writes words for a category (name, what it has, words it knows already).
Writer = Callable[[str, list[str], list[str]], list[str]]
# Which category these words belong to, or None.
Checker = Callable[[Session, str], Optional[str]]


def understood(session: Session, text: str, category: str) -> bool:
    """Whether a search finds these words now, without the model."""
    found = search.parse(session, text, date.today(), lambda _: None)
    return found.category == [category] and not found.category_exclude


class Trainer:
    """One training at a time; its progress is in `state` for the page."""

    def __init__(self):
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = False
        self._db_file: Optional[str] = None
        self.state: dict = {"running": False}

    def state_for(self, db_file: str) -> dict:
        if self._db_file == db_file:
            return self.state
        return {"running": False, "elsewhere": self.state["running"]}

    def start(self, db_file: str, rounds: int, write: Writer, check: Checker) -> bool:
        with self._lock:
            if self.state["running"]:
                return False
            self._stop, self._db_file = False, db_file
            self._wake.clear()
            self.state = {"running": True, "round": 1, "rounds": rounds, "step": "write", "words": [], "log": [], "answer_by": None, "error": None}
        threading.Thread(target=self._run, args=(rounds, write, check), daemon=True, name="ai-training").start()
        return True

    def _log(self, text: str, good: Optional[bool] = None) -> None:
        """One line of what is happening, for the page."""
        self.state["log"] = [*self.state.get("log", []), {"at": time.time(), "text": text, "good": good}][-40:]

    def stop(self) -> None:
        self._stop = True
        self._wake.set()

    def go_on(self) -> None:
        """Don't wait for more answers."""
        self._wake.set()

    def answered(self, db_file: str, text: str, category: Optional[str]) -> None:
        if self._db_file != db_file:
            return
        for word in self.state.get("words", []):
            if key(word["text"]) == key(text):
                word["state"], word["answer"] = "answered", category
                self._log(f"You: {word['text']} means {category or 'none of them'}", True)
        if self.state.get("step") == "ask" and not self._open_questions():
            self._wake.set()

    def _open_questions(self) -> list[dict]:
        return [w for w in self.state["words"] if w["state"] == "unsure"]

    def _run(self, rounds: int, write: Writer, check: Checker) -> None:
        try:
            for number in range(1, rounds + 1):
                if self._stop:
                    break
                with session_for(self._db_file) as session:
                    self.round(session, number, write, check)
                if number < rounds or self._open_questions():
                    self._ask()
        except Exception as e:
            logger.exception("training stopped")
            self.state["error"] = str(e)[:300]
        finally:
            self.state.update(running=False, step=None, answer_by=None)

    def _ask(self) -> None:
        if self._stop or not self._open_questions():
            return
        self._wake.clear()
        self._log(f"Waiting for you: {len(self._open_questions())} to settle")
        self.state.update(step="ask", answer_by=time.time() + ANSWER_SECONDS)
        self._wake.wait(ANSWER_SECONDS)
        self.state["answer_by"] = None

    def round(self, session: Session, number: int, write: Writer, check: Checker) -> None:
        started = time.monotonic()
        rules = Rules(session)
        self.state.update(round=number, step="write", words=[])
        asked: list[dict] = []
        for category, examples in self._pick(session):
            if self._stop:
                return
            known = [r.phrase for r, c in rules.all() if c.id == category.id]
            seen = {w["key"] for w in asked}
            self._log(f"Writing words for {category.name}, like {', '.join(examples[:3])}")
            try:
                written = write(category.name, examples, known)
            except ModelCantLoad:
                raise  # no category will do better: the round stops with the reason
            except Exception:  # one bad answer isn't worth the round
                logger.exception("no words for %s", category.name)
                self._log(f"The model's words for {category.name} couldn't be read, so it is skipped", False)
                continue
            mine = 0
            given = set(key(" ".join(examples)).split())
            for text in written:
                if mine == WORDS_EACH:
                    break
                text = " ".join(text.split())[:40]
                k = key(text)
                if not k or k in seen or set(k.split()) <= given or len(words(text)) > 3 or not any(len(w) > 2 for w in k.split()):
                    continue
                seen.add(k)
                mine += 1
                word = {"text": text, "key": k, "group": category.name, "meant": category.name, "state": "written", "answer": None}
                asked.append(word)
                self.state["words"] = list(asked)

        if not asked:
            raise RuntimeError("the model wrote no usable words. Try again.")
        by_name = {c.name: c for c in CategoryRepository(session).choosable()}
        before = 0
        self.state["step"] = "check"
        for word in asked:
            if self._stop:
                return
            if understood(session, word["text"], word["meant"]):
                before += 1
                word["state"] = "known"
                self._log(f"{word['text']}: understood already", True)
                continue
            found = search.parse(session, word["text"], date.today(), lambda _: None)
            if not found.used_model:
                word["state"] = "known"  # its own name for something, so there is nothing to learn
                word["other"] = ", ".join(found.category) or found.search
                self._log(f"{word['text']}: already finds {word['other']}", True)
                before += 1
                continue
            word["state"] = "checking"
            asked_at = time.monotonic()
            says = check(session, word["text"])
            agrees = says == word["meant"]
            rules.learn(word["text"], by_name[word["meant"]], right=2 if agrees else 1, wrong=0 if agrees else 1)
            if says and not agrees and says in by_name:
                rules.learn(word["text"], by_name[says], right=1, wrong=1)
            word["state"], word["other"] = ("learned", None) if agrees else ("unsure", says)
            self._log(f"{word['text']}: written for {word['meant']}, the second look says {says or 'none'} ({time.monotonic() - asked_at:.0f} s)", agrees)
            session.commit()

        self.state["step"] = "weigh"
        self._log(f"Weighing {len(rules.all())} rules against the transactions")
        rules.weigh_with_transactions()
        session.commit()
        used = rules.used(USED_FROM)
        for word in asked:  # the transactions may have settled it
            if word["state"] == "unsure" and word["key"] in used:
                word["state"] = "learned"
                word["meant"] = used[word["key"]]
        after = sum(w["state"] in ("known", "learned") for w in asked)
        self._log(f"Round {number}: understood {before} of {len(asked)} before, {after} now", True)
        session.add(AiRound(words=len(asked), before=before, after=after, seconds=round(time.monotonic() - started, 1),
                            detail=json.dumps([{k: w.get(k) for k in ("text", "meant", "state", "other")} for w in asked])))
        session.commit()

    def _pick(self, session: Session) -> list[tuple[Category, list[str]]]:
        """Categories in use, those with the fewest rules first."""
        since = date.today() - timedelta(days=365)
        active = {c.id: c for c in CategoryRepository(session).choosable()}
        counts = dict(session.execute(select(Transaction.category_id, func.count()).where(
            Transaction.deleted_at.is_(None), Transaction.date >= since).group_by(Transaction.category_id)).all())
        learned = dict(session.execute(select(AiRule.category_id, func.count()).group_by(AiRule.category_id)).all())
        candidates = [active[i] for i, n in counts.items() if n > 1 and i in active and active[i].name.lower() != "other"]
        random.shuffle(candidates)
        candidates.sort(key=lambda c: learned.get(c.id, 0))
        return [(c, list(session.scalars(select(Transaction.description).where(
            Transaction.category_id == c.id, Transaction.deleted_at.is_(None), Transaction.date >= since,
        ).group_by(Transaction.description).order_by(func.count().desc()).limit(6)))) for c in candidates[:CATEGORIES_A_ROUND]]


trainer = Trainer()


def overview(session: Session, db_file: str) -> dict:
    """Everything the training page shows."""
    rules = [{
        "id": r.id, "phrase": r.text, "category": c.name, "color": c.color_hex, "weight": round(weight(r), 2), "used": weight(r) >= USED_FROM,
        "said": r.said, "uses": r.uses, "model": [r.model_right, r.model_wrong], "transactions": [r.data_right, r.data_wrong],
    } for r, c in Rules(session).all()]
    rounds = list(session.scalars(select(AiRound).order_by(AiRound.id.desc()).limit(30)))[::-1]
    return {
        "state": {**trainer.state_for(db_file), "now": time.time()},
        "categories": [c.name for c in CategoryRepository(session).choosable()],
        "rules": sorted(rules, key=lambda r: (-r["weight"], r["phrase"])),
        "rounds": [{"id": r.id, "at": r.created_at, "words": r.words, "before": r.before, "after": r.after, "seconds": r.seconds} for r in rounds],
    }
