"""Where the money goes: spending per merchant, for the Dashboard.

Categories say what it was for, merchants say where. A merchant is the words of
a description without its numbers (app/imports/memory.words), so
"UPI/4471/ZOMATO LTD" and "UPI/9921/ZOMATO LTD" are one. Only spending counts:
no income, transfers or set-aside categories such as SIP."""
from collections import Counter, defaultdict
from datetime import date as date_type
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dashboard.calculations import _where
from app.imports.memory import words
from app.models import Category, Transaction, TransactionType

LIMIT = 10
SHORT = 40  # a description up to this long, the same every time, is shown as it is
# How the money moved, not where: left out of a merchant's name.
CHANNEL = {"upi", "neft", "imps", "rtgs", "pos", "ach", "nach", "ecom", "txn", "ref", "payment", "to", "by",
           "ybl", "okaxis", "okhdfcbank", "okicici", "oksbi", "paytm", "apl", "ibl", "axl"}


def merchant_key(description: str) -> str:
    """One merchant whatever the reference number or the way it was paid."""
    return " ".join(dict.fromkeys(w for w in words(description).split() if w not in CHANNEL)) \
        or description.strip().lower()


def merchant_name(key: str, names: Counter) -> str:
    """As written, when it was written one short way every time; else its words."""
    common = names.most_common(1)[0][0]
    return common if len(names) == 1 and len(common) <= SHORT else key.title()


def merchants(session: Session, date_from: Optional[date_type], date_to: Optional[date_type],
              by: str = "money", limit: int = LIMIT) -> dict:
    stmt = _where(select(Transaction.date, Transaction.description, Transaction.amount, Category.name)
                  .join(Category), date_from, date_to)
    rows = session.execute(stmt.where(Transaction.transaction_type == TransactionType.expense,
                                      Category.counts_as_expense.is_(True)))
    groups: dict[str, dict] = defaultdict(lambda: {"total": 0.0, "visits": 0, "names": Counter(),
                                                   "categories": Counter(), "last": None})
    spent = 0.0
    for r in rows:
        # Without channel words and repeats, so "UPI/123/ZOMATO" and a card's "ZOMATO" are one.
        g = groups[merchant_key(r.description)]
        g["total"] += r.amount
        g["visits"] += 1
        g["names"][r.description.strip()] += 1
        g["categories"][r.name] += r.amount
        g["last"] = max(g["last"] or r.date, r.date)
        spent += r.amount

    items = [{
        "key": key, "merchant": merchant_name(key, g["names"]), "total": round(g["total"], 2), "visits": g["visits"],
        "average": round(g["total"] / g["visits"], 2), "share": round(g["total"] / spent, 4) if spent else 0.0,
        "category": g["categories"].most_common(1)[0][0], "last": g["last"].isoformat(),
    } for key, g in groups.items()]
    items.sort(key=(lambda i: (-i["visits"], -i["total"])) if by == "visits" else (lambda i: (-i["total"], -i["visits"])))
    return {"items": items[:limit], "merchants": len(items), "spent": round(spent, 2)}
