"""Whole-tenant data export/import - a portable backup independent of Google
Sheets sync entirely (no spreadsheet id, no credentials, nothing sync-
related), so a tenant's own transactions/categories/budgets/savings goal can
be pulled out and re-created elsewhere (a fresh profile, a different
machine, after a reset) without touching Sheets at all. Categories/accounts
are referenced by NAME, not database id, since ids aren't meaningful across
two different tenants' databases.

Deliberately narrower than "everything in this tenant's database": no chat
history (AskCorrection/ChatThread/ChatMessage - conversation data, not
financial data), no SyncLog/SyncMeta/MonthlyPeriod (sync bookkeeping,
regenerated automatically from the imported transactions' own dates).
Saved views ARE included (just name + the same filters JSON the
Transactions page saves) so a reusable filter travels along with the data
it filters - matched and upserted by name on import (see
SavedViewRepository.upsert), same as every other named thing here, rather
than by id, which means nothing portable across two different tenants'
databases. Soft-deleted transactions are excluded - an export reflects
what you'd currently see in the app, not its trash."""
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import SavedView, SavingsGoal, TransactionSource, TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.budgets import BudgetRepository
from app.repositories.categories import CategoryRepository
from app.repositories.saved_views import SavedViewRepository
from app.repositories.savings_goal import SavingsGoalRepository
from app.repositories.transactions import TransactionRepository

EXPORT_FORMAT = "budget_tracker_export"
EXPORT_VERSION = 1


def export_tenant_data(session: Session, tenant_username: str) -> dict[str, Any]:
    cat_repo = CategoryRepository(session)
    acct_repo = AccountRepository(session)
    budget_repo = BudgetRepository(session)
    tx_repo = TransactionRepository(session)

    categories = cat_repo.list(include_inactive=True)
    accounts = acct_repo.list(include_inactive=True)
    transactions = tx_repo.filter()  # excludes soft-deleted by default

    return {
        "format": EXPORT_FORMAT,
        "version": EXPORT_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "tenant_username": tenant_username,
        "categories": [
            {
                "name": c.name, "color_hex": c.color_hex, "is_active": c.is_active,
                "counts_as_expense": c.counts_as_expense, "is_essential": c.is_essential,
            }
            for c in categories
        ],
        "accounts": [
            {"name": a.name, "account_type": a.account_type, "is_active": a.is_active}
            for a in accounts
        ],
        "budgets": [
            {"category": b.category.name, "period_key": b.period_key, "goal_amount": b.goal_amount}
            for b in budget_repo.list()
        ],
        "savings_goals": [
            {"period_key": g.period_key, "goal_amount": g.goal_amount}
            for g in session.scalars(select(SavingsGoal))
        ],
        "saved_views": [
            {"name": v.name, "filters": v.filters}
            for v in session.scalars(select(SavedView))
        ],
        "transactions": [
            {
                "transaction_id": t.transaction_id, "date": t.date.isoformat(), "description": t.description,
                "amount": t.amount, "transaction_type": t.transaction_type.value, "category": t.category.name,
                "account": t.account.name, "notes": t.notes,
            }
            for t in transactions
        ],
    }


class TenantImportError(Exception):
    pass


def import_tenant_data(session: Session, data: dict[str, Any]) -> dict[str, int]:
    if data.get("format") != EXPORT_FORMAT:
        raise TenantImportError("This doesn't look like a Budget Tracker export file.")
    if data.get("version", 0) > EXPORT_VERSION:
        raise TenantImportError(f"This export (version {data['version']}) is newer than this app supports - update first.")

    cat_repo = CategoryRepository(session)
    acct_repo = AccountRepository(session)
    budget_repo = BudgetRepository(session)
    goal_repo = SavingsGoalRepository(session)
    view_repo = SavedViewRepository(session)
    tx_repo = TransactionRepository(session)

    for c in data.get("categories", []):
        cat = cat_repo.get_or_create(c["name"], color_hex=c.get("color_hex", "#898781"))
        cat_repo.set_color(cat.id, c.get("color_hex", cat.color_hex))
        cat_repo.set_counts_as_expense(cat.id, bool(c.get("counts_as_expense", True)))
        cat_repo.set_is_essential(cat.id, bool(c.get("is_essential", True)))
        if not c.get("is_active", True):
            cat_repo.deactivate(cat.id)

    for a in data.get("accounts", []):
        acct_repo.get_or_create(a["name"], a.get("account_type", "General"))

    for b in data.get("budgets", []):
        cat = cat_repo.get_or_create(b["category"])
        budget_repo.set_goal(cat, b["goal_amount"], b.get("period_key"))

    for g in data.get("savings_goals", []):
        goal_repo.set_goal(g["goal_amount"], g.get("period_key"))

    created = 0
    skipped_existing = 0
    for t in data.get("transactions", []):
        if tx_repo.get_by_transaction_id(t["transaction_id"]) is not None:
            skipped_existing += 1
            continue
        category = cat_repo.get_or_create(t["category"])
        account = acct_repo.get_or_create(t["account"])
        tx_repo.create(
            transaction_id=t["transaction_id"],
            date=datetime.fromisoformat(t["date"]).date(),
            description=t["description"], amount=t["amount"],
            transaction_type=TransactionType(t["transaction_type"]),
            category=category, account=account, notes=t.get("notes"),
            source=TransactionSource.legacy_import,
        )
        created += 1

    session.commit()
    return {
        "categories": len(data.get("categories", [])), "accounts": len(data.get("accounts", [])),
        "budgets": len(data.get("budgets", [])), "savings_goals": len(data.get("savings_goals", [])),
        "transactions_created": created, "transactions_skipped_existing": skipped_existing,
    }
