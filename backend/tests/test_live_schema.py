from sqlalchemy import text

from app.api.schema import live_schema


def test_live_schema_lists_every_table_with_columns_rows_and_links(session):
    out = live_schema(session=session)
    tables = {t["name"]: t for t in out["tables"]}
    assert {"transactions", "categories", "accounts", "category_groups", "kpi_definitions"} <= set(tables)
    assert all(t["in_code"] for t in tables.values())

    txn_cols = {c["name"]: c for c in tables["transactions"]["columns"]}
    assert txn_cols["id"]["primary_key"] and txn_cols["category_id"]["foreign_key"]
    assert tables["categories"]["rows"] == len(session.execute(text("select id from categories")).all())

    edges = {(e["from"], e["column"], e["to"], e["kind"]) for e in out["edges"]}
    assert ("transactions", "category_id", "categories", "fk") in edges
    assert ("transactions", "account_id", "accounts", "fk") in edges
    assert ("categories", "group_id", "category_groups", "fk") in edges  # a fresh file has the real constraint
    assert ("transactions", "period_key", "monthly_periods", "value") in edges


def test_columns_left_over_from_older_versions_are_flagged(session):
    session.execute(text("ALTER TABLE categories ADD COLUMN is_investment BOOLEAN"))
    cols = {c["name"]: c for c in next(t for t in live_schema(session=session)["tables"] if t["name"] == "categories")["columns"]}
    assert cols["is_investment"]["in_code"] is False
    assert cols["name"]["in_code"] is True
