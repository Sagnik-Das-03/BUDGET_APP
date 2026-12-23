"""An import remembers, for the next statement of the same kind, the account
it went into and the category each kind of description ended up in."""
import json
from datetime import date

from app.api.imports import _stream_preview, commit_rows
from app.imports import memory
from app.imports.statements import read_statement
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.schemas import ImportCommitIn

HDFC = b"""Date,Narration,Withdrawal Amt.,Deposit Amt.
01/12/2026,UPI/4471882/ZOMATO LTD/zomato@hdfc,450.00,
02/12/2026,UPI/5512/RAVI KUMAR/ravi@okaxis,1200.00,
"""
HDFC_NEXT = b"""Date,Narration,Withdrawal Amt.,Deposit Amt.
03/01/2027,UPI/9921003/ZOMATO LTD/zomato@hdfc,380.00,
"""
OTHER_BANK = b"""Txn Date,Description,Debit,Credit
04/01/2027,UPI/1/SOMETHING NEW,100.00,
"""


def preview(session, content):
    *_, done = (json.loads(line) for line in _stream_preview(read_statement("statement.csv", content), session))
    assert done["type"] == "done"
    return done


def test_words_leave_out_reference_numbers():
    assert memory.words("UPI/4471882/ZOMATO LTD/zomato@hdfc") == memory.words("UPI/9921003/ZOMATO LTD/zomato@hdfc")
    assert memory.words("UPI/1/RAVI KUMAR") != memory.words("UPI/1/ASHA RAO")


def test_the_next_statement_starts_where_the_last_one_ended(session):
    AccountRepository(session).ensure_default()
    CategoryRepository(session).ensure_defaults()
    AccountRepository(session).resolve("HDFC Savings")
    session.commit()

    first = preview(session, HDFC)
    assert first["kind"] == "csv:date|narration|withdrawal amt.|deposit amt." and first["account"] is None
    rows = [{"date": r["date"], "description": r["description"], "amount": r["amount"],
             "transaction_type": r["transaction_type"], "account": "HDFC Savings",
             "category": "Food-Order" if "ZOMATO" in r["description"] else "Other"} for r in first["rows"]]
    commit_rows(ImportCommitIn(rows=rows, kind=first["kind"]), session)

    nxt = preview(session, HDFC_NEXT)
    assert nxt["account"] == "HDFC Savings"  # remembered for this kind of statement
    assert [r["category_guess"] for r in nxt["rows"]] == ["Food-Order"]  # another reference, same words
    assert preview(session, OTHER_BANK)["account"] is None  # another kind of statement


def test_a_transfer_or_a_removed_account_is_not_remembered(session):
    AccountRepository(session).ensure_default()
    cats = CategoryRepository(session)
    cats.ensure_defaults()
    TransactionRepository(session).create(
        date=date(2026, 12, 1), description="UPI/1/ZOMATO LTD/zomato@hdfc", amount=450,
        transaction_type=TransactionType.expense, category=cats.transfer_category(),
        account=AccountRepository(session).resolve(None))
    memory.remember_account(session, "csv:x", "Gone account")
    session.commit()
    assert memory.categories_by_words(session) == {}
    assert memory.account_for(session, "csv:x") is None


def test_the_latest_category_wins_and_channel_words_alone_are_not_remembered(session):
    AccountRepository(session).ensure_default()
    cats = CategoryRepository(session)
    cats.ensure_defaults()
    add = lambda day, description, category: TransactionRepository(session).create(  # noqa: E731
        date=day, description=description, amount=100, transaction_type=TransactionType.expense,
        category=cats.add(category), account=AccountRepository(session).resolve(None))
    add(date(2026, 11, 3), "UPI/1/ZOMATO LTD", "Food-Order")
    add(date(2026, 12, 3), "UPI/2/ZOMATO LTD", "Snacks")  # recategorised later: this one wins
    add(date(2026, 12, 4), "NEFT/884213", "RENT")  # who it went to isn't in it
    session.commit()
    assert memory.categories_by_words(session) == {("Expense", "upi zomato ltd"): "Snacks"}


def test_the_preview_route_picks_the_reader_from_the_file_name(session):
    import io

    import pytest
    from fastapi import HTTPException, UploadFile
    from fastapi.responses import StreamingResponse

    from app.api.imports import preview as preview_route

    upload = lambda name, content: UploadFile(file=io.BytesIO(content), filename=name)
    assert isinstance(preview_route(upload("hdfc.csv", HDFC), session), StreamingResponse)
    # The same bytes named .txt go to the Indian Bank reader, which finds no dated rows.
    with pytest.raises(HTTPException) as err:
        preview_route(upload("hdfc.txt", HDFC), session)
    assert err.value.status_code == 400 and "dated transaction rows" in err.value.detail
