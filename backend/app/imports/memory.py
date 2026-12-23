"""What an import remembers for the next statement of the same kind: the
account it went into, and the category each kind of description ended up in.

A statement's kind is its bank's PDF layout, or a CSV's column headings, so an
Indian Bank PDF and an HDFC CSV are remembered apart. Descriptions are matched
on their words alone: "UPI/4471/ZOMATO LTD" and "UPI/9921/ZOMATO LTD" differ
only in the reference number, which every statement changes."""
import re
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Category, Transaction
from app.repositories.accounts import AccountRepository
from app.repositories.app_settings import AppSettingRepository

ACCOUNT_KEY = "import_account:"
_WORD = re.compile(r"[a-z]{2,}")
# How the money moved, not who it went to: "NEFT/884213" says nothing about
# whether it was rent or a loan, so words like these alone aren't remembered.
CHANNEL = frozenset({"upi", "neft", "imps", "rtgs", "dr", "cr", "txn", "ref", "to", "by", "from", "payment", "transfer"})


def words(description: str) -> str:
    """A description without its numbers, punctuation and single letters."""
    return " ".join(_WORD.findall((description or "").lower()))


def account_for(session: Session, kind: str) -> Optional[str]:
    """The account the last statement of this kind went into, if it still exists."""
    if not kind:
        return None
    name = AppSettingRepository(session).get(ACCOUNT_KEY + kind)
    return name if name and any(a.name == name for a in AccountRepository(session).list()) else None


def remember_account(session: Session, kind: str, account: Optional[str]) -> None:
    if kind and account:
        AppSettingRepository(session).set(ACCOUNT_KEY + kind, account)


def categories_by_words(session: Session) -> dict[tuple[str, str], str]:
    """{(type, words): category} from every transaction, the latest winning.
    Built once per import: asking the database row by row was slow with years
    of transactions. A transfer is never remembered for a new row."""
    out: dict[tuple[str, str], str] = {}
    for description, kind, category in session.execute(
        select(Transaction.description, Transaction.transaction_type, Category.name)
        .join(Category, Transaction.category_id == Category.id)
        .where(Transaction.deleted_at.is_(None), Category.is_transfer.is_(False))
        .order_by(Transaction.date.desc(), Transaction.id.desc())
    ):
        key = words(description)
        if any(w not in CHANNEL for w in key.split()):
            out.setdefault((kind.value if hasattr(kind, "value") else str(kind), key), category)
    return out
