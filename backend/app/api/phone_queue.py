"""On the phone: its queue, and the door the linked desktop knocks on. The
queue is the one thing this otherwise read-only server lets anyone add to."""
import hashlib
import json
from datetime import datetime
from pathlib import Path
from datetime import date as date_type
from typing import Literal, Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field

from app.api.account_view import logged_in_account
from app.core import paths
from app.core.pydantic_compat import model_to_dict
from app.phone_link import entry, host, queue
from app.phone_link.wire import Refused
from app.schemas import TransactionIn

router = APIRouter(prefix="/api/phone_queue", tags=["phone queue"])
# Without a login: the desktop proves itself by the key it was linked
# with, and everything else is refused (see phone_link/host.py).
link_router = APIRouter(tags=["phone queue"])


class QueueIn(BaseModel):
    profile: str
    transaction: TransactionIn


class ChangeFieldsIn(BaseModel):
    date: date_type
    description: str = Field(min_length=1, max_length=255)
    amount: float
    category: str = Field(min_length=1, max_length=64)


class ChangeIn(BaseModel):
    """An edit (`after`) or, without it, a delete."""
    profile: str = Field(max_length=64)
    transaction_id: str = Field(min_length=1, max_length=64)
    after: Optional[ChangeFieldsIn] = None


class SearchIn(BaseModel):
    on: bool


class DueIn(BaseModel):
    profile: str
    key: str = Field(max_length=400)
    add: bool


def _view(account: str) -> dict:
    queue.settle_filed(account, entry.already_there)
    link = host.status()
    return {
        "link": {"desktop": link["desktop"], "nearby": link["nearby"], "seconds_left": link["seconds_left"]},
        # The desktop set up an inbox Sheet: Send goes over the internet, no Wi-Fi needed.
        "inbox": queue.has_inbox(account),
        "profiles": entry.profiles(account),
        "due": entry.due(account),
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


@router.post("/change")
def change(payload: ChangeIn, account: str = Depends(logged_in_account)):
    """Asks the desktop to change or delete a transaction (phone_link/changes.py)."""
    after = None
    if payload.after is not None:
        after = {**model_to_dict(payload.after), "date": payload.after.date.isoformat()}
    try:
        entry.change(account, payload.profile, payload.transaction_id, after)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except OverflowError as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return _view(account)


@router.post("/due")
def answer_due(payload: DueIn, account: str = Depends(logged_in_account)):
    """A repeating payment that is due: queue it, or not this month."""
    try:
        entry.answer_due(account, payload.profile, payload.key, payload.add)
    except LookupError as e:
        raise HTTPException(409, str(e)) from e
    except OverflowError as e:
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
    try:
        host.switch_on() if payload.on else host.switch_off()
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return _view(account)


@router.post("/file")
def make_file(account: str = Depends(logged_in_account)):
    """Seals the queue for the linked desktop. GET /file hands it over: a
    download is what the phone app turns into its share menu."""
    try:
        data = host.queue_file(account)
    except LookupError as e:
        raise HTTPException(409, str(e)) from e
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    name = f"budget-queue-{datetime.now():%Y-%m-%d-%H%M}.btq"
    _outbox(account).write_bytes(json.dumps({"name": name, "data": data.decode()}).encode())
    return {"name": name, **_view(account)}


@router.get("/file")
def get_file(account: str = Depends(logged_in_account)):
    path = _outbox(account)
    if not path.exists():
        raise HTTPException(404, "Make the file first.")
    saved = json.loads(path.read_bytes())
    return Response(saved["data"].encode(), media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{saved["name"]}"'})


def _outbox(account: str) -> Path:
    """The last file made, one per account. It is sealed, so it may wait here."""
    folder = paths.QUEUE_FILES
    folder.mkdir(parents=True, exist_ok=True)
    return folder / f"{hashlib.sha256(account.encode()).hexdigest()[:16]}.json"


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
