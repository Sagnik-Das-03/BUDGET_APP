"""Grades "Ask AI" on the Transactions page: sentences with the filters they
should become, run through the real code and model on made-up transactions.
A sentence counts as right only if it finds exactly the right transactions.

    python -m scripts.grade_search              both sets
    python -m scripts.grade_search fresh        only the one not used for tuning

PRACTICE is for improving the prompt and the rules. Don't tune on FRESH: its
grade says how the search does on sentences nobody prepared it for. Needs the
model files and about 4 GB of free memory; never opens a real profile.
"""
import sys
import tempfile
import time
from calendar import monthrange
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import create_engine  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.api.llm import search_parse  # noqa: E402
from app.imports.demo_data import seed_demo_data  # noqa: E402
from app.models import Base, TransactionType  # noqa: E402
from app.repositories.accounts import AccountRepository  # noqa: E402
from app.repositories.categories import CategoryRepository  # noqa: E402
from app.repositories.transactions import TransactionRepository  # noqa: E402
from app.schemas import SearchParseIn  # noqa: E402

TODAY = date.today()


def month(back: int) -> dict:
    """The whole month, so many months ago."""
    first = TODAY.replace(day=1)
    for _ in range(back):
        first = (first - timedelta(days=1)).replace(day=1)
    return {"date_from": first, "date_to": first.replace(day=monthrange(first.year, first.month)[1])}


def named(number: int, year: int | None = None) -> dict:
    """June: this year's, or last year's if it hasn't come yet."""
    year = year or (TODAY.year if number <= TODAY.month else TODAY.year - 1)
    return {"date_from": date(year, number, 1), "date_to": date(year, number, monthrange(year, number)[1])}


def year(y: int) -> dict:
    return {"date_from": date(y, 1, 1), "date_to": date(y, 12, 31)}


def days(n: int) -> dict:
    return {"date_from": TODAY - timedelta(days=n - 1), "date_to": TODAY}


def months_back(n: int) -> dict:
    """The last n months, counted back from today."""
    total = TODAY.year * 12 + TODAY.month - 1 - n
    y, m = divmod(total, 12)
    return {"date_from": date(y, m + 1, min(TODAY.day, monthrange(y, m + 1)[1])) + timedelta(days=1), "date_to": TODAY}


MONDAY = TODAY - timedelta(days=TODAY.weekday())
Y = TODAY.year

# What it should find. More than one: any of them is fine.
PRACTICE = [
    ("zomato last month", dict(search="zomato", **month(1))),
    ("food this year", dict(category=["Food-Order"], **year(Y))),
    ("shopping over 2000", dict(category=["Shopping"], amount_min=2000)),
    ("cab rides below 300 this year", dict(search="cab ride", amount_max=300, **year(Y))),
    ("rent in June", dict(category=["RENT"], **named(6))),
    ("income excluding salary this year", dict(type="Income", not_search="salary", **year(Y))),
    ("expenses above 10k", dict(type="Expense", amount_min=10000)),
    ("netflix", dict(search="netflix")),
    ("everything except rent last month", dict(category=["RENT"], category_exclude=True, **month(1))),
    ("between 500 and 1000 last month", dict(amount_min=500, amount_max=1000, **month(1))),
    ("last 3 months groceries from blinkit", dict(search="blinkit", **months_back(3))),
    ("subscriptions", dict(category=["Subscriptions"])),
    ("what did I spend yesterday", dict(type="Expense", date_from=TODAY - timedelta(days=1), date_to=TODAY - timedelta(days=1))),
    ("credit card shopping this month", dict(category=["Shopping"], account=["Credit Card"], **month(0))),
    (f"travel in {Y - 1}", dict(category=["Travel"], **year(Y - 1))),
    ("biggest purchases over 1 lakh", dict(amount_min=100000), dict(type="Expense", amount_min=100000)),
    ("salary", dict(search="salary")),
    ("food and transport last month", dict(category=["Food-Order", "Transport"], **month(1))),
    ("swiggy under 400", dict(search="swiggy", amount_max=400)),
    ("last year", dict(**year(Y - 1))),
    ("sip since march", dict(category=["SIP"], date_from=named(3)["date_from"])),
    ("amazon orders last 30 days", dict(search="amazon order", **days(30))),
    ("gifts", dict(category=["Gift"])),
    ("coffee this week", dict(search="coffee", date_from=MONDAY, date_to=TODAY)),
]

FRESH = [
    ("spotify payments this year", dict(search="spotify", **year(Y))),
    ("food orders more than 500 last month", dict(category=["Food-Order"], amount_min=500, **month(1))),
    ("how much did i spend on travel this year", dict(category=["Travel"], **year(Y))),
    ("money received in August", dict(type="Income", **named(8))),
    ("bills for utilities in the last 6 months", dict(category=["Utilities"], **months_back(6))),
    ("show me fuel", dict(search="fuel")),
    ("not food, last month", dict(category=["Food-Order"], category_exclude=True, **month(1))),
    ("laptop", dict(search="laptop")),
    ("anything over ₹20,000 this year", dict(amount_min=20000, **year(Y))),
    ("metro card", dict(search="metro card")),
    ("instamart less than 1000 since september", dict(search="instamart", amount_max=1000, date_from=named(9)["date_from"])),
    (f"savings {named(10)['date_from']:%B %Y}", dict(category=["Savings"], **named(10))),
    ("paid by credit card last month", dict(account=["Credit Card"], **month(1)), dict(account=["Credit Card"], type="Expense", **month(1))),
    ("transport between 200 and 400", dict(category=["Transport"], amount_min=200, amount_max=400)),
    ("lunch with team", dict(search="lunch with team")),
    ("quick commerce last week", dict(category=["Quick-Commerce"], date_from=MONDAY - timedelta(days=7), date_to=MONDAY - timedelta(days=1))),
    ("expenses excluding rent and sip this month", dict(type="Expense", category=["RENT", "SIP"], category_exclude=True, **month(0))),
    ("annual bonus", dict(search="annual bonus")),
    ("zepto or groceries last 2 months", dict(search="zepto", **months_back(2)), dict(category=["Quick-Commerce"], **months_back(2))),
    ("flights", dict(search="flight")),
    ("at least 5k on shopping", dict(category=["Shopping"], amount_min=5000)),
    ("all income", dict(type="Income")),
    ("cloud storage this month", dict(search="cloud storage", **month(0))),
    ("clothes", dict(search="cloth")),
]


def made_up(session: Session) -> None:
    seed_demo_data(session, months_back=24)
    session.flush()
    cats = {c.name: c for c in CategoryRepository(session).list()}
    for days_ago, what, amount, category in (
        (1, "Coffee", 180, "Food-Order"), (0, "Coffee", 220, "Food-Order"), (400, "Motorbike", 135000, "Shopping"),
        (TODAY.day + 3, "Zomato order", 410, "Food-Order"), (TODAY.day + 9, "Zepto grocery run", 560, "Quick-Commerce"),
    ):
        TransactionRepository(session).create(
            date=TODAY - timedelta(days=days_ago), description=what, amount=amount, transaction_type=TransactionType.expense,
            category=cats[category], account=AccountRepository(session).default())
    card = AccountRepository(session).resolve("Credit Card")
    for i, t in enumerate(TransactionRepository(session).filter()):
        if i % 3 == 0:
            t.account_id = card.id
    session.commit()


def found(session: Session, f: dict) -> set[str]:
    f = {k: v for k, v in f.items() if v not in (None, "", [])}
    cats = {c.name: c.id for c in CategoryRepository(session).list()}
    accounts = {a.name: a.id for a in AccountRepository(session).list()}
    low, high = f.get("amount_min"), f.get("amount_max")
    rows = TransactionRepository(session).filter(
        category_ids=[cats[c] for c in f.get("category", [])] or None, category_exclude=f.get("category_exclude", False),
        account_ids=[accounts[a] for a in f.get("account", [])] or None, account_exclude=f.get("account_exclude", False),
        transaction_type=f.get("type"), search=f.get("search"), date_from=f.get("date_from"), date_to=f.get("date_to"),
        year=int(f["year"]) if f.get("year") else None, month=int(f["month"]) if f.get("month") else None,
    )
    return {t.transaction_id for t in rows if (low is None or t.amount >= low) and (high is None or t.amount <= high)
            and not (f.get("not_search") and f["not_search"] in t.description.lower())}


def grade(session: Session, name: str, cases: list[tuple]) -> None:
    right, took = 0, []
    print(f"\n{name}")
    for sentence, *answers in cases:
        started = time.monotonic()
        try:
            out = search_parse(SearchParseIn(text=sentence), session)
            got = {k: getattr(out, k) for k in type(out).__annotations__}
            ids = found(session, got)
        except Exception as e:
            got, ids = {"error": str(getattr(e, "detail", e))[:90]}, None
        took.append(time.monotonic() - started)
        wanted = [found(session, a) for a in answers]
        assert all(wanted), f"finds nothing, so it can't be graded: {sentence}"
        ok = ids in wanted
        right += ok
        print(f"  {'ok   ' if ok else 'WRONG'} {took[-1]:5.1f}s  {sentence}")
        if not ok:
            print(f"                 gave {({k: str(v) if isinstance(v, date) else v for k, v in got.items() if v})}")
    print(f"  {right} of {len(cases)} right ({right / len(cases):.0%}), {sorted(took)[len(took) // 2]:.1f}s for a typical one")


if __name__ == "__main__":
    chosen = [s for s in ("practice", "fresh") if not sys.argv[1:] or s in sys.argv[1:]]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        engine = create_engine(f"sqlite:///{Path(folder) / 'made-up.db'}")
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            made_up(db)
            for s in chosen:
                grade(db, s.upper(), {"practice": PRACTICE, "fresh": FRESH}[s])
        engine.dispose()
