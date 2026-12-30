"""Bulk rename (app/money/renames.py): ticked rows get one new name, and with
`remember` later rows with any of their old names get it too."""
from datetime import date

from app.api import imports as imports_api, transactions as tx_api
from app.core import db
from app.imports.export_import import export_tenant_data, import_tenant_data
from app.imports.statements.common import ParsedRow, ParseResult
from app.models import RenameRule, SyncStatus
from app.repositories.transactions import TransactionRepository
from tests.test_api_wiring import PROFILE, call, home  # noqa: F401  (fixture)


def tx(method, path, body=None):
    return call(tx_api.router, method, f"/api/transactions{path}", body)


def _add(description, amount=803.0, day="2026-11-25", kind="Income", category="Income") -> dict:
    status, body = tx("POST", "", {"date": day, "description": description, "amount": amount,
                                   "transaction_type": kind, "category": category})
    assert status == 200
    return body


def _row(tid):
    with db.session_for(f"{PROFILE}.db") as s:
        t = TransactionRepository(s).get_by_transaction_id(tid)
        return t.description, t.sync_status


def test_ticked_rows_get_the_new_name_and_sync_it(home):  # noqa: F811
    a, b = _add("INTERES T CREDIT"), _add("INT.CREDIT 30-11-2026")
    other = _add("Chai")
    status, body = tx("POST", "/bulk_rename", {"transaction_ids": [a["transaction_id"], b["transaction_id"]],
                                                "description": "  Interest credit "})
    assert (status, body) == (200, {"renamed": 2, "remembered": 0, "rules": []})
    assert _row(a["transaction_id"]) == ("Interest credit", SyncStatus.pending)  # goes to the Sheet
    assert _row(b["transaction_id"])[0] == "Interest credit"
    assert _row(other["transaction_id"])[0] == "Chai"
    assert tx("GET", "/rename_rules") == (200, [])  # not remembered unless asked
    assert _add("INTERES T CREDIT")["description"] == "INTERES T CREDIT"


def test_remembered_names_go_to_later_rows_whatever_their_numbers(home):  # noqa: F811
    first = _add("UPI-SWIGGY-12345-PAYMENT", amount=300, kind="Expense", category="Food-Order")
    status, body = tx("POST", "/bulk_rename", {"transaction_ids": [first["transaction_id"]], "description": "Swiggy",
                                                "remember": True})
    assert body == {"renamed": 1, "remembered": 1, "rules": [1]}
    # Typed in, and added several at once, with a new reference number.
    assert _add("UPI-SWIGGY-67890-PAYMENT", amount=250, kind="Expense", category="Food-Order")["description"] == "Swiggy"
    status, made = tx("POST", "/bulk", {"transactions": [
        {"date": "2026-12-02", "description": "upi swiggy 555 payment", "amount": 99, "transaction_type": "Expense", "category": "Food-Order"},
        {"date": "2026-12-02", "description": "UPI-ZOMATO-1-PAYMENT", "amount": 99, "transaction_type": "Expense", "category": "Food-Order"}]})
    assert [m["description"] for m in made] == ["Swiggy", "UPI-ZOMATO-1-PAYMENT"]
    assert tx("GET", "/rename_rules")[1] == [{"id": 1, "example": "UPI-SWIGGY-12345-PAYMENT", "description": "Swiggy"}]


def test_imported_rows_come_renamed_and_are_filed_by_the_new_name(home):  # noqa: F811
    first = _add("INTERES T CREDIT")
    tx("POST", "/bulk_rename", {"transaction_ids": [first["transaction_id"]], "description": "Interest credit", "remember": True})
    status, body = call(imports_api.router, "POST", "/api/imports/commit", {"kind": "csv", "rows": [
        {"date": "2026-12-25", "description": "INTERES T CREDIT", "amount": 810, "transaction_type": "Income",
         "category": "Income", "account": None}]})
    assert status == 200
    assert _row(body["transaction_ids"][0])[0] == "Interest credit"
    # The statement's preview shows the new name before anything is added.
    result = ParseResult(rows=[ParsedRow("r1", date(2026, 12, 26), "INTERES T CREDIT", 815, "Income", "Other")],
                         skipped_rows=0, detected_columns={})
    with db.session_for(f"{PROFILE}.db") as s:
        events = list(imports_api._stream_preview(result, s, "statement.csv"))
    assert '"description": "Interest credit"' in events[-1]


def test_a_rule_that_gave_an_old_name_follows_the_newer_one(home):  # noqa: F811
    first = _add("INTERES T CREDIT")
    tx("POST", "/bulk_rename", {"transaction_ids": [first["transaction_id"]], "description": "Interest", "remember": True})
    tx("POST", "/bulk_rename", {"transaction_ids": [first["transaction_id"]], "description": "Interest credit", "remember": True})
    assert _add("INTERES T CREDIT")["description"] == "Interest credit"
    assert _add("Interest")["description"] == "Interest credit"


def test_no_rule_from_a_name_that_is_only_numbers(home):  # noqa: F811
    first = _add("UPI/1234/5678", kind="Expense", category="Other")
    status, body = tx("POST", "/bulk_rename", {"transaction_ids": [first["transaction_id"]], "description": "Milk",
                                                "remember": True})
    assert body == {"renamed": 1, "remembered": 0, "rules": []}
    assert _add("UPI/9999/0000", kind="Expense", category="Other")["description"] == "UPI/9999/0000"


def test_a_forgotten_rule_stops_renaming_and_renamed_rows_stay(home):  # noqa: F811
    first = _add("INTERES T CREDIT")
    tx("POST", "/bulk_rename", {"transaction_ids": [first["transaction_id"]], "description": "Interest credit", "remember": True})
    (rule,) = tx("GET", "/rename_rules")[1]
    assert tx("DELETE", f"/rename_rules/{rule['id']}") == (200, [])
    assert tx("DELETE", f"/rename_rules/{rule['id']}") == (404, {"detail": "That rule is already gone."})
    assert _add("INTERES T CREDIT")["description"] == "INTERES T CREDIT"
    assert _row(first["transaction_id"])[0] == "Interest credit"


def test_deleted_rows_and_a_blank_name_are_left_alone(home):  # noqa: F811
    gone, kept = _add("Old name"), _add("Old name")
    tx("DELETE", f"/{gone['transaction_id']}")
    status, body = tx("POST", "/bulk_rename", {"transaction_ids": [gone["transaction_id"], kept["transaction_id"], "TXN-NOPE"],
                                                "description": "New name"})
    assert body == {"renamed": 1, "remembered": 0, "rules": []}
    assert _row(gone["transaction_id"])[0] == "Old name"
    assert tx("POST", "/bulk_rename", {"transaction_ids": [kept["transaction_id"]], "description": "   "}) == \
        (422, {"detail": "Type the new name."})


def test_rules_go_with_an_export_and_come_back(home):  # noqa: F811
    first = _add("INTERES T CREDIT")
    tx("POST", "/bulk_rename", {"transaction_ids": [first["transaction_id"]], "description": "Interest credit", "remember": True})
    with db.session_for(f"{PROFILE}.db") as s:
        data = export_tenant_data(s, PROFILE)
        assert data["rename_rules"] == [{"match": "interes t credit", "example": "INTERES T CREDIT", "description": "Interest credit"}]
        s.query(RenameRule).delete()
        s.commit()
        import_tenant_data(s, data)
    assert _add("INTERES T CREDIT")["description"] == "Interest credit"
