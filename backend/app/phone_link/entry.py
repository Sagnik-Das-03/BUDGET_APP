"""What both ways of noting something down on the phone share: the Queue page
and the quick add form. No web framework here: that form has to open fast."""
from datetime import date

from app.money import currency
from app.core.pydantic_compat import model_to_dict
from app.core.db import session_for
from app.phone_link import queue
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import TransactionIn
from app.security.user_registry import registry


def profiles(account: str) -> list[dict]:
    out = []
    for user in registry.tenants_for_account(account):
        with session_for(user["db_file"]) as session:
            out.append({
                "name": user["username"],
                "currency": currency.get(session).shown,
                "categories": [{"name": c.name, "is_income": c.is_income} for c in CategoryRepository(session).list()],
                "accounts": [a.name for a in AccountRepository(session).list()],
            })
    return out


def _profile(account: str, name: str) -> dict:
    user = next((u for u in registry.tenants_for_account(account) if u["username"] == name), None)
    if not user:
        raise LookupError("That isn't one of your profiles.")
    return user


def usual_category(account: str, profile: str, description: str, transaction_type: str) -> str:
    with session_for(_profile(account, profile)["db_file"]) as session:
        return TransactionRepository(session).remembered_category(description, transaction_type) or ""


def already_there(item: dict) -> int:
    """How many of this queued transaction its profile on the phone has."""
    t = item["transaction"]
    try:
        user = _profile(item["account"], item["profile"])
    except LookupError:
        return 0
    with session_for(user["db_file"]) as session:
        found = TransactionRepository(session).find_duplicates(
            date=date.fromisoformat(t["date"]), amount=t["amount"], transaction_type=t["transaction_type"])
        return sum(f.description == t["description"] for f in found)


def add(account: str, profile: str, t: TransactionIn) -> None:
    """LookupError, ValueError (not valid) or OverflowError (the queue is full)."""
    user = _profile(account, profile)
    if not t.category.strip():
        raise ValueError("Choose a category.")
    if not t.amount < 1e12 or len(t.notes or "") > 1000:
        raise ValueError("That amount or note is too long.")
    queue.add(account, profile, user.get("spreadsheet_id") or "", {**model_to_dict(t), "date": t.date.isoformat()})
