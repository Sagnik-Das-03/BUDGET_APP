"""On the desktop: the linked phones, and what they sent that waits for a yes."""
from typing import Optional

from fastapi import APIRouter, Body, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.api.account_view import logged_in_account
from app.phone_link import desktop, inbox, inbox_sheet, wire
from app.security import one_login, two_step
from app.api.two_step import require_code
from app.phone_link.wire import Refused

router = APIRouter(prefix="/api/phone_inbox", tags=["phone inbox"])


class AddressIn(BaseModel):
    address: str = Field(default="", max_length=15)
    code: str = Field(default="", max_length=32)  # two-step login, when the account has it on


class TwoStepIn(BaseModel):
    code: str = Field(default="", max_length=32)


class Decision(BaseModel):
    id: str
    add: bool
    category: Optional[str] = Field(default=None, max_length=64)


class DecisionsIn(BaseModel):
    decisions: list[Decision]


class InboxSheetIn(BaseModel):
    link: str = Field(default="", max_length=300)


class AutoIn(BaseModel):
    on: bool


# Which linked phone (its link id, from `phones`); none: the first one.
PhoneId = Body(default=None, embed=True, max_length=64)


def _view(account: str) -> dict:
    """Each phone's news (status) and this account's place on it (phone_view), side by side."""
    news, mine = desktop.status(), desktop.phone_view(account)
    by_id = {p["id"]: p for p in news["phones"]}
    return {**news, **mine, "phones": [{**by_id.get(p["id"], {}), **p} for p in mine["phones"]],
            **inbox.waiting_for(account)}


def _try(action, *args):
    try:
        return action(*args)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    except (OSError, Refused) as e:
        raise HTTPException(502, "The phone didn't answer. Check that its app is still looking for a desktop.") from e


@router.get("")
def show(account: str = Depends(logged_in_account)):
    return _view(account)


@router.post("/search")
def search(account: str = Depends(logged_in_account)):
    _try(desktop.start_session)
    return _view(account)


@router.post("/stop")
def stop(account: str = Depends(logged_in_account)):
    desktop.stop_session()
    return _view(account)


@router.post("/file")
async def import_file(file: UploadFile = File(...), account: str = Depends(logged_in_account)):
    """A queue the phone sent as a file: by mail, WhatsApp or Bluetooth."""
    data = await file.read(wire.FILE_LIMIT + 1)
    try:
        result = desktop.import_file(data)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    except Refused as e:
        raise HTTPException(422, "This isn't a queue file from your linked phone, or it was changed on the way."
                            if str(e) != "from another phone" else
                            "This file is from another phone, or from before the phone was linked again.") from e
    return {**result, "inbox": _view(account)}


@router.post("/decide")
def decide(payload: DecisionsIn, account: str = Depends(logged_in_account)):
    result = desktop.decide(account, [(d.id, d.add, d.category) for d in payload.decisions])
    return {**result, "inbox": _view(account)}


# ---------- linking ----------

@router.post("/link/look")
def look(payload: AddressIn, account: str = Depends(logged_in_account)):
    return _try(desktop.look_for_new, payload.address.strip())


@router.post("/link/start")
def link_start(payload: AddressIn, account: str = Depends(logged_in_account)):
    require_code(two_step.account(account), payload.code)  # a phone gets to see every profile
    _try(desktop.start_linking, payload.address, account)
    return _view(account)


@router.post("/link/confirm")
def link_confirm(account: str = Depends(logged_in_account)):
    """`phone`, in the answer, is still empty while the phone hasn't confirmed."""
    _try(desktop.finish_linking)
    return _view(account)


@router.post("/link/qr")
def link_qr(payload: TwoStepIn = TwoStepIn(), account: str = Depends(logged_in_account)):
    """`text` goes in the QR code; `code` is the number the phone will show."""
    require_code(two_step.account(account), payload.code)
    return _try(desktop.start_qr, account)


class CodeIn(BaseModel):
    code: str = Field(max_length=12)


@router.post("/link/qr/confirm")
def link_qr_confirm(payload: CodeIn, account: str = Depends(logged_in_account)):
    _try(desktop.finish_qr, payload.code)
    return _view(account)


@router.post("/link/cancel")
def link_cancel(account: str = Depends(logged_in_account)):
    desktop.cancel_linking()
    return _view(account)


@router.post("/link/account")
def add_my_account(phone: Optional[str] = PhoneId, account: str = Depends(logged_in_account)):
    """Puts the logged-in account on that phone. Only itself."""
    _try(desktop.add_account, account, phone)
    return _view(account)


@router.delete("/link/account")
def remove_my_account(phone: Optional[str] = PhoneId, account: str = Depends(logged_in_account)):
    desktop.remove_account(account, phone)
    return _view(account)


@router.post("/unlink")
def unlink(phone: Optional[str] = PhoneId, account: str = Depends(logged_in_account)):
    """With other accounts on that phone, only takes this account off it.
    `phone_told`: False when the phone wasn't reached; it keeps its profiles
    until it's unlinked in its own app."""
    told = desktop.unlink(account, phone)
    return {**_view(account), "phone_told": told}


# ---------- the phone inbox Sheet (app/phone_link/inbox_sheet.py) ----------

def _here() -> None:
    if one_login.other_device():
        raise HTTPException(403, "The phone inbox Sheet is set up on the computer itself.")


@router.get("/sheet")
def inbox_sheet_status(account: str = Depends(logged_in_account)):
    return inbox_sheet.settings_for(account)


@router.post("/sheet")
def inbox_sheet_set(payload: InboxSheetIn, account: str = Depends(logged_in_account)):
    """Sign in with Google: makes it. A service account key: the link of the one made by hand."""
    _here()
    try:
        if payload.link.strip():
            inbox_sheet.link_sheet(account, payload.link)
        else:
            inbox_sheet.make_sheet(account)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    return inbox_sheet.settings_for(account)


@router.delete("/sheet")
def inbox_sheet_remove(account: str = Depends(logged_in_account)):
    """Stops reading it; the Sheet itself stays in Google Drive."""
    _here()
    inbox_sheet.unlink(account)
    return inbox_sheet.settings_for(account)


@router.post("/sheet/auto")
def inbox_sheet_auto(payload: AutoIn, account: str = Depends(logged_in_account)):
    _here()
    return inbox_sheet.set_auto(account, payload.on)


@router.post("/sheet/check")
def inbox_sheet_check(account: str = Depends(logged_in_account)):
    """Reads it now instead of within the minute."""
    try:
        result = inbox_sheet.poll(account)
    except Exception:
        raise HTTPException(502, "Couldn't read the inbox Sheet. Check the connection and that it's still shared.") from None
    return {**result, **inbox_sheet.settings_for(account), "inbox": _view(account)}
