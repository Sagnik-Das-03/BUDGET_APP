"""Keeps the demo account's profiles filled with made-up transactions up to
today, so their charts have no holes. Double-click load_demo.bat, or from backend/:

    python -m scripts.load_demo             add what is missing
    python -m scripts.load_demo --dry-run   only show what would be added

Each hole (and the days since the last transaction) is filled by replaying
that profile's own last months, so salary, rent and the size of a normal day
carry on as before. An empty profile gets a year of sample data.

Only touches profiles of the `demo` account, never changes or removes what is
there, and adds nothing when run again. If a profile has a Google Sheet, the
next sync sends the new transactions there.
"""
import random
import sys
from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session, joinedload  # noqa: E402

from app.core.db import session_for  # noqa: E402
from app.imports.demo_data import seed_demo_data  # noqa: E402
from app.models import Transaction  # noqa: E402
from app.repositories.transactions import TransactionRepository  # noqa: E402
from app.security.user_registry import registry  # noqa: E402
from app.core.utils import next_transaction_id  # noqa: E402

ACCOUNT = "demo"
HOLE_DAYS = 10  # shorter quiet stretches are normal
MONTHS_TO_REPLAY = 6
DAY = timedelta(days=1)


def holes(days: set[date], today: date) -> list[tuple[date, date]]:
    """First and last day of each stretch without transactions."""
    known = sorted(d for d in days if d <= today)
    found = [(a + DAY, b - DAY) for a, b in zip(known, known[1:]) if (b - a).days > HOLE_DAYS]
    if known and known[-1] < today:
        found.append((known[-1] + DAY, today))
    return found


def _month(d: date) -> date:
    return d.replace(day=1)


def _key(t: Transaction) -> tuple:
    # Without digits: the sample rent is called "Rent (03/08)" in August.
    return "".join(c for c in t.description if not c.isdigit()), t.transaction_type


def replay(history: list[Transaction], start: date, end: date, seed: str) -> list[tuple[date, str, float, Transaction]]:
    """What to add from start to end: date, description, amount, and the
    earlier transaction it was copied from."""
    by_month = defaultdict(list)
    for t in history:
        if t.date < _month(start):
            by_month[_month(t.date)].append(t)
    months = sorted(by_month)[-MONTHS_TO_REPLAY:]
    if not months:
        return []

    seen, amounts, per_month = Counter(), defaultdict(list), defaultdict(Counter)
    for m in months:
        for t in sorted(by_month[m], key=lambda t: t.date):
            seen[_key(t)] += 1
            amounts[_key(t)].append(t.amount)
            per_month[_key(t)][m] += 1
    monthly = {k for k, c in per_month.items() if max(c.values()) == 1 and len(c) > len(months) / 2}
    there = {(_key(t), _month(t.date)) for t in history}

    rng = random.Random(seed)
    added, target, step = [], _month(start), 0
    while target <= end:
        for t in by_month[months[-1 - step % len(months)]]:
            key = _key(t)
            day = target.replace(day=min(t.date.day, monthrange(target.year, target.month)[1]))
            if not start <= day <= end or (key in monthly and (key, target) in there):
                continue
            if seen[key] == 1 and len(months) > 1:
                continue  # a laptop isn't bought every month
            latest = amounts[key][-2:]
            fixed = key in monthly and len(set(latest)) == 1
            amount = latest[-1] if fixed else round(t.amount * rng.uniform(0.85, 1.15), 2)
            added.append((day, t.description.replace(f"/{t.date.month:02d})", f"/{target.month:02d})"), amount, t))
        target, step = _month(target + timedelta(days=32)), step + 1
    return sorted(added, key=lambda a: a[0])


def fill(session: Session, name: str, today: date) -> list[tuple[date, date, int]]:
    """Fills one profile and returns the stretches filled, without committing."""
    everything = list(session.scalars(select(Transaction).options(
        joinedload(Transaction.category), joinedload(Transaction.account))))
    if not everything:
        seed_demo_data(session, today=today)
        days = list(session.scalars(select(Transaction.date)))
        return [(min(days), max(days), len(days))]

    repo = TransactionRepository(session)
    ids = repo.all_transaction_ids()
    history = [t for t in everything if t.deleted_at is None]
    numbers: dict[int, int] = {}
    filled = []
    # Days with only deleted transactions count as filled, so those stay gone.
    for start, end in holes({t.date for t in everything}, today):
        new = replay(history, start, end, f"{name}:{start}")
        for day, description, amount, like in new:
            if day.year not in numbers:
                numbers[day.year] = int(next_transaction_id(ids, day.year).rsplit("-", 1)[1])
            history.append(repo.create(
                date=day, description=description, amount=amount, transaction_type=like.transaction_type,
                category=like.category, account=like.account, transaction_id=f"TXN-{day.year}-{numbers[day.year]:06d}",
            ))
            numbers[day.year] += 1
        if new:
            filled.append((start, end, len(new)))
    return filled


def run(dry_run: bool = False, today: date | None = None) -> dict[str, list[tuple[date, date, int]]]:
    result = {}
    for profile in registry.tenants_for_account(ACCOUNT):
        with session_for(profile["db_file"]) as session:
            result[profile["username"]] = fill(session, profile["username"], today or date.today())
            if dry_run:
                session.rollback()
            else:
                session.commit()
    return result


if __name__ == "__main__":
    dry = "--dry-run" in sys.argv[1:]
    profiles = run(dry)
    if not profiles:
        sys.exit(f"There is no profile in the '{ACCOUNT}' account.")
    for profile_name, stretches in profiles.items():
        print(profile_name)
        for first, last, count in stretches:
            print(f"  {first} to {last}: {count} transactions {'would be ' if dry else ''}added")
        if not stretches:
            print("  already filled up to today")
