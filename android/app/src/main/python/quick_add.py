"""The quick add form (QuickAddActivity.kt). It works without the server, so
nothing here imports it. The account was chosen inside the locked app."""
import env_setup  # noqa: F401 - side effect: sets env vars app.* reads, see its docstring

import json

from pydantic import ValidationError

from app.core.features import FEATURES
from app.phone_link import entry
from app.schemas import TransactionIn


def profiles_json(account: str) -> str:
    if not FEATURES["phone_queue"]:
        raise ValueError("The queue is switched off in this app.")
    return json.dumps(entry.profiles(account))


def usual_category(account: str, profile: str, description: str, transaction_type: str) -> str:
    return entry.usual_category(account, profile, description, transaction_type)


def add(account: str, profile: str, transaction_json: str, to_profile: str = "") -> None:
    """`to_profile`: money moved there from `profile` (a transfer)."""
    sent = json.loads(transaction_json)
    if to_profile:
        sent["category"] = entry.TRANSFER
    try:
        transaction = TransactionIn(**sent)
    except ValidationError:
        raise ValueError("Enter an amount and a description.") from None
    entry.add(account, profile, transaction, to_profile or None)
