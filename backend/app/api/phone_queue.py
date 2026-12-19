"""On the phone: its queue, and the door the linked desktop knocks on. The
queue is the one thing this otherwise read-only server lets anyone add to."""
from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.account_view import logged_in_account
from app.phone_link import entry, host, queue
from app.phone_link.wire import Refused
from app.schemas import TransactionIn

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
    link = host.status()
    return {
        "link": {"desktop": link["desktop"], "nearby": link["nearby"], "seconds_left": link["seconds_left"]},
        "profiles": entry.profiles(account),
        "items": [{"id": i["id"], "profile": i["profile"], "state": i["state"], "created_at": i["created_at"],
                   **i["transaction"]} for i in queue.items_for(account)],
    }


@router.get("/category")
def category(
    profile: str, description: str = Query(max_length=255), transaction_type: Literal["Income", "Expense"] = "Expense",
    account: str = Depends(logged_in_account),
):
    """What that profile usually files this under, or ""."""
    try:
        return {"category": entry.usual_category(account, profile, description, transaction_type)}
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@router.get("")
def show(account: str = Depends(logged_in_account)):
    return _view(account)


@router.post("")
def add(payload: QueueIn, account: str = Depends(logged_in_account)):
    try:
        entry.add(account, payload.profile, payload.transaction)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except OverflowError as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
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
    try:
        host.switch_on() if payload.on else host.switch_off()
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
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
