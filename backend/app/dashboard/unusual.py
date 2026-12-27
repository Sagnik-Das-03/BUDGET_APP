"""Spending far above what it usually costs, for Needs attention on the Dashboard.

A row is compared with earlier rows of the same merchant: the same words in the
description, so "UPI/4471/ZOMATO LTD" and "UPI/9921/ZOMATO LTD" are one merchant
(app/imports/memory.words). Without enough of those it is compared with its
category instead, more strictly, since a category holds all kinds of amounts.
"Usual" is the median of the last year, so one big earlier bill doesn't raise it.

Only spending counts: no income, transfers, or set-aside categories such as SIP.
A plain rule rather than the AI, so it is quick enough for every Dashboard load."""
import json
from collections import defaultdict
from datetime import date as date_type, timedelta
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dashboard.calculations import _where
from app.imports.memory import words
from app.models import Category, Transaction, TransactionType
from app.repositories.app_settings import AppSettingRepository

LOOK_BACK_DAYS = 365
MIN_SEEN = 3          # earlier rows needed before anything counts as usual
MERCHANT_MULTIPLE = 2.5
CATEGORY_MULTIPLE = 3.0
# And at least this share of a typical month's spending above usual, so ₹20 tea
# that became ₹200 isn't news. A share rather than a sum: profiles can keep
# other currencies, where 300 would be far too much (or too little).
MIN_GAP_SHARE = 0.01
LIMIT = 5
DISMISSED_KEY = "unusual_dismissed"
KEEP_DISMISSED = 200


def _spending(session: Session, start: date_type, end: date_type):
    stmt = _where(select(Transaction.transaction_id, Transaction.date, Transaction.description, Transaction.amount,
                         Category.name).join(Category), start, end)
    return session.execute(stmt.where(Transaction.transaction_type == TransactionType.expense,
                                      Category.counts_as_expense.is_(True)))


def dismissed(session: Session) -> list[str]:
    raw = AppSettingRepository(session).get(DISMISSED_KEY)
    try:
        return list(json.loads(raw)) if raw else []
    except ValueError:
        return []


def dismiss(session: Session, transaction_id: str) -> None:
    """"Fine": this one isn't shown again."""
    ids = [i for i in dismissed(session) if i != transaction_id] + [transaction_id]
    AppSettingRepository(session).set(DISMISSED_KEY, json.dumps(ids[-KEEP_DISMISSED:]))


def unusual(session: Session, start: date_type, end: date_type) -> list[dict]:
    """Rows from start to end where amount >= MERCHANT_MULTIPLE x usual for its
    merchant (CATEGORY_MULTIPLE x for its category, with under MIN_SEEN earlier
    rows of the merchant), and amount - usual >= MIN_GAP_SHARE x the median
    month's spending. Usual: the median of the LOOK_BACK_DAYS before start.
    The LIMIT most unusual (largest multiple) first."""
    by_merchant: dict[str, list[float]] = defaultdict(list)
    by_category: dict[str, list[float]] = defaultdict(list)
    by_month: dict[str, float] = defaultdict(float)
    for t in _spending(session, start - timedelta(days=LOOK_BACK_DAYS), start - timedelta(days=1)):
        if w := words(t.description):
            by_merchant[w].append(t.amount)
        by_category[t.name].append(t.amount)
        by_month[t.date.strftime("%Y-%m")] += t.amount
    min_gap = MIN_GAP_SHARE * median(by_month.values()) if by_month else 0.0

    hidden = set(dismissed(session))
    found = []
    for t in _spending(session, start, end):
        if t.transaction_id in hidden:
            continue
        seen = by_merchant.get(words(t.description), [])
        compared, multiple_needed = "merchant", MERCHANT_MULTIPLE
        if len(seen) < MIN_SEEN:
            seen, compared, multiple_needed = by_category.get(t.name, []), "category", CATEGORY_MULTIPLE
        if len(seen) < MIN_SEEN:
            continue
        usual = median(seen)
        if usual > 0 and t.amount >= multiple_needed * usual and t.amount - usual >= min_gap:
            found.append({
                "transaction_id": t.transaction_id, "date": t.date.isoformat(), "description": t.description,
                "category": t.name, "amount": round(t.amount, 2), "usual": round(usual, 2),
                "multiple": round(t.amount / usual, 1), "compared_with": compared, "seen": len(seen),
            })
    found.sort(key=lambda f: -f["multiple"])
    return found[:LIMIT]
