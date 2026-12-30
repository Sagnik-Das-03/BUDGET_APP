"""What both ways of noting something down on the phone share: the Queue page
and the quick add form. No web framework here: that form has to open fast."""
from calendar import monthrange
from datetime import date
from typing import Optional

from app.money import currency
from app.core.pydantic_compat import model_to_dict
from app.core.db import session_for
from app.dashboard import recurring
from app.phone_link import changes, queue, words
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
                "categories": [{"name": c.name, "is_income": c.is_income} for c in CategoryRepository(session).choosable()],
                "accounts": [a.name for a in AccountRepository(session).list()],
            })
    return out


def _profile(account: str, name: str) -> dict:
    user = next((u for u in registry.tenants_for_account(account) if u["username"] == name), None)
    if not user:
        raise LookupError("That isn't one of your profiles.")
    return user


def usual_category(account: str, profile: str, description: str, transaction_type: str) -> str:
    """What it was filed under before here, or else what the desktop learned
    its words mean (words.py)."""
    with session_for(_profile(account, profile)["db_file"]) as session:
        found = TransactionRepository(session).remembered_category(description, transaction_type)
        if found:
            return found
        categories = {c.name: c.is_income for c in CategoryRepository(session).choosable()}
    return words.guess(profile, description, categories, transaction_type == "Income") or ""


def already_there(item: dict) -> int:
    """How many of this queued transaction its profile on the phone has. For
    an edit or a delete: 1 once the profile shows it made."""
    t = item["transaction"]
    try:
        user = _profile(item["account"], item["profile"])
    except LookupError:
        return 0
    with session_for(user["db_file"]) as session:
        if changes.of(t) is not None:
            return int(changes.landed(session, changes.of(t)))
        found = TransactionRepository(session).find_duplicates(
            date=date.fromisoformat(t["date"]), amount=t["amount"], transaction_type=t["transaction_type"])
        return sum(f.description == t["description"] for f in found)


def _due(account: str, today: date) -> list[tuple[dict, recurring.Series]]:
    """Repeating payments of the account's profiles that are due by today and
    not in the profile yet, nor queued or put off this month."""
    month = today.strftime("%Y-%m")
    queued = {(i["profile"], i["transaction"]["description"]) for i in queue.items_for(account)
              if changes.of(i["transaction"]) is None and i["transaction"]["date"][:7] == month
              and i["state"] != "declined"}
    put_off = queue.skipped(account, month)
    last_day = monthrange(today.year, today.month)[1]
    out = []
    for user in registry.tenants_for_account(account):
        with session_for(user["db_file"]) as session:
            series = recurring.find(recurring.load(session, today=today), today, recurring.ignored(session))
        for s in series:
            if (s.status == "due" and today.day >= min(s.day, last_day) and (user["username"], s.name) not in queued
                    and f"{user['username']}|{s.key}" not in put_off):
                out.append((user, s))
    return out


def due(account: str, today: Optional[date] = None) -> list[dict]:
    return [{"profile": user["username"], "key": s.key, "description": s.name, "amount": round(s.amount, 2),
             "category": s.last.category, "transaction_type": "Income" if s.last.kind == "income" else "Expense",
             "day": s.day} for user, s in _due(account, today or date.today())]


def answer_due(account: str, profile: str, key: str, add_it: bool, today: Optional[date] = None) -> None:
    """Queues it as it usually is, dated today, or puts it off until next
    month. Looked up again here: what the page sent is only which one."""
    today = today or date.today()
    found = next((s for user, s in _due(account, today) if user["username"] == profile and s.key == key), None)
    if not found:
        raise LookupError("That one isn't due any more.")
    if not add_it:
        queue.skip(account, today.strftime("%Y-%m"), f"{profile}|{key}")
        return
    add(account, profile, TransactionIn(
        date=today, description=found.name, amount=round(found.amount, 2), category=found.last.category,
        transaction_type="Income" if found.last.kind == "income" else "Expense"))


TRANSFER = "Transfer"  # what a transfer shows on the phone until the desktop makes it one


def add(account: str, profile: str, t: TransactionIn, to_profile: Optional[str] = None) -> None:
    """LookupError, ValueError (not valid) or OverflowError (the queue is full).
    With `to_profile`, money moved from `profile` to that one: the desktop
    makes both sides when it is accepted there."""
    user = _profile(account, profile)
    transaction = {**model_to_dict(t), "date": t.date.isoformat()}
    if to_profile is not None:
        _profile(account, to_profile)
        if to_profile == profile:
            raise ValueError("Choose another profile to move it to.")
        transaction.update(category=TRANSFER, transaction_type="Expense", to_profile=to_profile)
    elif not t.category.strip():
        raise ValueError("Choose a category.")
    if not t.amount < 1e12 or len(t.notes or "") > 1000:
        raise ValueError("That amount or note is too long.")
    queue.add(account, profile, user.get("spreadsheet_id") or "", transaction)


def change(account: str, profile: str, transaction_id: str, after: Optional[dict] = None) -> None:
    """Queues an edit (`after`: date, description, amount, category) or, with
    no `after`, a delete, for the desktop to ask about. What the phone shows
    now goes with it, so the desktop can tell if it was changed there since.
    LookupError, ValueError (not valid, or a transfer or split) or OverflowError."""
    user = _profile(account, profile)
    if any(changes.of(i["transaction"]) and changes.of(i["transaction"])["transaction_id"] == transaction_id
           and i["profile"] == profile and i["state"] in queue.OPEN for i in queue.items_for(account)):
        raise ValueError("A change to this one is already waiting for the desktop.")
    with session_for(user["db_file"]) as session:
        try:
            current = changes.fields(changes.row(session, transaction_id))
        except changes.ChangeError as e:
            raise ValueError(str(e)) from e
    raw = {"kind": "edit" if after is not None else "delete", "transaction_id": transaction_id, "before": current}
    if after is not None:
        raw["after"] = after
    made = changes.checked(raw)
    if made is None:
        raise ValueError("Nothing changed, or something isn't valid." if after is not None else "That can't be deleted.")
    queue.add(account, profile, user.get("spreadsheet_id") or "", {"change": made})
