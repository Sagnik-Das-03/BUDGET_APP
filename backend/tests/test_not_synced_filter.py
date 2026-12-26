"""The Transactions page's "Not synced" filter: whatever isn't in the Sheet as it is here."""
from datetime import date

from app.models import SyncStatus
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.models import TransactionType


def test_not_synced_shows_waiting_failed_edited_and_conflicts_only(session):
    repo, food = TransactionRepository(session), CategoryRepository(session).add("Food")
    account = AccountRepository(session).resolve(None)
    made = {}
    for name in ("new", "synced", "edited", "failed", "conflict", "trashed"):
        made[name] = repo.create(date=date(2026, 11, 1), description=name, amount=10,
                                 transaction_type=TransactionType.expense, category=food, account=account)
    for name in ("synced", "edited", "trashed"):
        t = made[name]
        t.sync_status, t.last_synced_hash = SyncStatus.synced, t.content_hash
    made["edited"].content_hash = "changed since"  # saved the instant a sync ended
    made["failed"].sync_status = SyncStatus.error
    made["conflict"].sync_status = SyncStatus.conflict
    repo.soft_delete(made["trashed"].transaction_id)  # waits to go too, but it's in the Trash
    session.flush()
    assert sorted(t.description for t in repo.filter(not_synced=True)) == ["conflict", "edited", "failed", "new"]
    assert len(repo.filter()) == 5
