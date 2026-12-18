"""On the phone: its queue, and the door the linked desktop knocks on. The
queue is the one thing this otherwise read-only server lets anyone add to."""
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel

from app._pydantic_compat import model_to_dict
from app.api.account_view import logged_in_account
from app.db import session_for
from app.phone_link import host, queue
from app.phone_link.wire import Refused
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import TransactionIn
from app.user_registry import registry

router = APIRouter(prefix="/api/phone_queue", tags=["phone queue"])
# Without the LAN password: the desktop proves itself by the key it was linked
# with, and everything else is refused (see phone_link/host.py).
link_router = APIRouter(tags=["phone queue"])


class QueueIn(BaseModel):
    profile: str
    transaction: TransactionIn


class SearchIn(BaseModel):
    on: bool


def _view(account: str) -> dict:
    profiles = []
    for user in registry.tenants_for_account(account):
        with session_for(user["db_file"]) as session:
            profiles.append({
                "name": user["username"],
                "categories": [{"name": c.name, "is_income": c.is_income} for c in CategoryRepository(session).list()],
                "accounts": [a.name for a in AccountRepository(session).list()],
            })
    link = host.status()
    return {
        "link": {"desktop": link["desktop"], "nearby": link["nearby"], "seconds_left": link["seconds_left"]},
        "profiles": profiles,
        "items": [{"id": i["id"], "profile": i["profile"], "state": i["state"], "created_at": i["created_at"],
                   **i["transaction"]} for i in queue.items_for(account)],
    }


def _profile(account: str, name: str) -> dict:
    user = next((u for u in registry.tenants_for_account(account) if u["username"] == name), None)
    if not user:
        raise HTTPException(404, "That isn't one of your profiles.")
    return user


@router.get("/category")
def category(
    profile: str, description: str = Query(max_length=255), transaction_type: Literal["Income", "Expense"] = "Expense",
    account: str = Depends(logged_in_account),
):
    """What that profile usually files this under, or ""."""
    with session_for(_profile(account, profile)["db_file"]) as session:
        return {"category": TransactionRepository(session).remembered_category(description, transaction_type) or ""}


@router.get("")
def show(account: str = Depends(logged_in_account)):
    return _view(account)


@router.post("")
def add(payload: QueueIn, account: str = Depends(logged_in_account)):
    user = _profile(account, payload.profile)
    t = payload.transaction
    if not t.category.strip():
        raise HTTPException(422, "Choose a category.")
    if not t.amount < 1e12 or len(t.notes or "") > 1000:
        raise HTTPException(422, "That amount or note is too long.")
    try:
        queue.add(account, payload.profile, user.get("spreadsheet_id") or "", {**model_to_dict(t), "date": t.date.isoformat()})
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return _view(account)


@router.post("/send")
def send(account: str = Depends(logged_in_account)):
    queue.send(account)
    return _view(account)


@router.post("/search")
def search(payload: SearchIn, account: str = Depends(logged_in_account)):
    """Switches being found on or off. Linking a new desktop is only done in
    the phone app itself: there it can't be anyone else on the Wi-Fi."""
    if not host.status()["desktop"]:
        raise HTTPException(409, "Link a desktop in the phone app first.")
    host.switch_on() if payload.on else host.switch_off()
    return _view(account)


@router.post("/{item_id}/remove")
def remove(item_id: str, account: str = Depends(logged_in_account)):
    if not queue.remove(account, item_id):
        raise HTTPException(409, "The desktop already has that one. Decline it there.")
    return _view(account)


@link_router.post("/api/link")
def link(message: dict = Body(...)):
    try:
        return host.handle(message)
    except Refused:
        raise HTTPException(403, "Refused") from None
