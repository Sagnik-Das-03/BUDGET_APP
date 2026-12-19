from datetime import date

from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.app_settings import AppSettingRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository


def test_category_add_and_deactivate(session):
    repo = CategoryRepository(session)
    cat = repo.add("Pets", "#123456")
    assert cat.name == "Pets"
    assert cat in repo.list()

    repo.deactivate(cat.id)
    assert cat not in repo.list()
    assert cat in repo.list(include_inactive=True)


def test_category_set_color(session):
    repo = CategoryRepository(session)
    cat = repo.add("Pets", "#123456")

    updated = repo.set_color(cat.id, "#ABCDEF")
    assert updated.color_hex == "#ABCDEF"
    assert repo.get_by_name("Pets").color_hex == "#ABCDEF"
    assert repo.set_color(999999, "#000000") is None  # unknown id


def test_app_setting_get_set_clear_roundtrip(session):
    repo = AppSettingRepository(session)
    assert repo.get("palette.income") is None

    repo.set("palette.income", "#111111")
    assert repo.get("palette.income") == "#111111"

    repo.set("palette.income", "#222222")  # overwrite, not duplicate
    assert repo.get("palette.income") == "#222222"

    assert repo.clear("palette.income") is True
    assert repo.get("palette.income") is None
    assert repo.clear("palette.income") is False  # already gone


def test_transaction_create_update_soft_delete(session):
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    category = cat_repo.get_by_name("Shopping")
    account = acct_repo.get_or_create("Primary")

    txn = tx_repo.create(
        date=date(2026, 9, 1), description="Test purchase", amount=100.0,
        transaction_type=TransactionType.expense, category=category, account=account,
    )
    assert txn.transaction_id.startswith("TXN-2026-")
    assert txn.sync_status.value == "pending"

    updated = tx_repo.update(txn.transaction_id, amount=150.0)
    assert updated.amount == 150.0
    assert updated.content_hash != txn.last_synced_hash  # never synced yet

    tx_repo.soft_delete(txn.transaction_id)
    assert tx_repo.get_by_transaction_id(txn.transaction_id).deleted_at is not None
    assert txn.transaction_id not in [t.transaction_id for t in tx_repo.filter()]


def test_update_category_and_account_reflects_immediately_on_the_returned_object(session):
    """Regression test: update() used to only reassign category_id/account_id,
    leaving the ORM's already-loaded txn.category/txn.account relationship
    objects stale for the rest of the same session - so the content_hash
    computed a few lines later (and any response built from the returned
    object without a fresh reload) would silently keep showing the OLD
    category/account even though the FK column itself was correct in the DB."""
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    old_category, old_account = cat_repo.get_by_name("Utilities"), acct_repo.get_or_create("Primary")
    new_category = cat_repo.get_by_name("Shopping")
    new_account = acct_repo.get_or_create("Secondary")

    txn = tx_repo.create(
        date=date(2026, 9, 1), description="Table and Chair Bought", amount=2750.0,
        transaction_type=TransactionType.expense, category=old_category, account=old_account,
    )

    updated = tx_repo.update(txn.transaction_id, category=new_category, account=new_account)

    assert updated.category.name == "Shopping"
    assert updated.account.name == "Secondary"
    # Re-fetching independently must agree with what update() returned - if the
    # content_hash above were computed from stale relationship data, this
    # would diverge from a hash computed on a clean reload of the same row.
    refetched = tx_repo.get_by_transaction_id(txn.transaction_id)
    assert refetched.category.name == "Shopping"
    assert refetched.account.name == "Secondary"
    assert refetched.content_hash == updated.content_hash


def test_bulk_soft_delete_deletes_matching_ids_and_counts_only_those(session):
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    category, account = cat_repo.get_by_name("Shopping"), acct_repo.get_or_create("Primary")

    t1 = tx_repo.create(date=date(2026, 9, 1), description="A", amount=10, transaction_type=TransactionType.expense,
                         category=category, account=account)
    t2 = tx_repo.create(date=date(2026, 9, 2), description="B", amount=20, transaction_type=TransactionType.expense,
                         category=category, account=account)
    t3 = tx_repo.create(date=date(2026, 9, 3), description="C", amount=30, transaction_type=TransactionType.expense,
                         category=category, account=account)

    count = tx_repo.bulk_soft_delete([t1.transaction_id, t3.transaction_id, "TXN-2026-999999"])

    assert count == 2  # the bogus id doesn't count
    active_ids = [t.transaction_id for t in tx_repo.filter()]
    assert t1.transaction_id not in active_ids
    assert t3.transaction_id not in active_ids
    assert t2.transaction_id in active_ids  # untouched


def test_delete_all_pending_hard_deletes_never_synced_rows(session):
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    category, account = cat_repo.get_by_name("Shopping"), acct_repo.get_or_create("Primary")

    txn = tx_repo.create(date=date(2026, 9, 1), description="Bad import row", amount=100.0,
                          transaction_type=TransactionType.expense, category=category, account=account)
    assert txn.last_synced_at is None  # never synced

    result = tx_repo.delete_all_pending()
    assert result == {"hard_deleted": 1, "soft_deleted": 0, "total": 1}
    # hard-deleted, not just soft-deleted - gone even from an include_deleted query
    assert tx_repo.get_by_transaction_id(txn.transaction_id) is None


def test_delete_all_pending_soft_deletes_previously_synced_rows(session):
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    category, account = cat_repo.get_by_name("Shopping"), acct_repo.get_or_create("Primary")

    txn = tx_repo.create(date=date(2026, 9, 1), description="Edited after syncing", amount=100.0,
                          transaction_type=TransactionType.expense, category=category, account=account)
    tx_repo.mark_synced(txn.transaction_id)
    tx_repo.update(txn.transaction_id, amount=150.0)  # edit -> back to pending, but now has last_synced_at
    assert txn.sync_status.value == "pending"
    assert txn.last_synced_at is not None

    result = tx_repo.delete_all_pending()
    assert result == {"hard_deleted": 0, "soft_deleted": 1, "total": 1}
    # soft-deleted so the deletion can still propagate to Sheets - row still exists, just marked deleted
    still_there = tx_repo.get_by_transaction_id(txn.transaction_id)
    assert still_there is not None
    assert still_there.deleted_at is not None


def test_delete_all_pending_ignores_synced_rows(session):
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    category, account = cat_repo.get_by_name("Shopping"), acct_repo.get_or_create("Primary")

    txn = tx_repo.create(date=date(2026, 9, 1), description="Already synced", amount=100.0,
                          transaction_type=TransactionType.expense, category=category, account=account)
    tx_repo.mark_synced(txn.transaction_id)

    result = tx_repo.delete_all_pending()
    assert result == {"hard_deleted": 0, "soft_deleted": 0, "total": 0}
    assert tx_repo.get_by_transaction_id(txn.transaction_id).deleted_at is None


def test_transaction_ids_increment_per_year(session):
    cat_repo, acct_repo, tx_repo = CategoryRepository(session), AccountRepository(session), TransactionRepository(session)
    category, account = cat_repo.get_by_name("Shopping"), acct_repo.get_or_create("Primary")

    t1 = tx_repo.create(date=date(2026, 1, 1), description="A", amount=10, transaction_type=TransactionType.expense,
                         category=category, account=account)
    t2 = tx_repo.create(date=date(2026, 1, 2), description="B", amount=20, transaction_type=TransactionType.expense,
                         category=category, account=account)
    t3 = tx_repo.create(date=date(2027, 1, 1), description="C", amount=30, transaction_type=TransactionType.expense,
                         category=category, account=account)

    assert t1.transaction_id == "TXN-2026-000001"
    assert t2.transaction_id == "TXN-2026-000002"
    assert t3.transaction_id == "TXN-2027-000001"  # new year restarts the sequence


def test_search_looks_everywhere_and_at_amounts(session):
    account = AccountRepository(session).get_or_create("HDFC Card")
    repo, categories = TransactionRepository(session), CategoryRepository(session)
    for description, amount, category, notes in [
        ("Zomato dinner", 450.50, "Food-Order", None), ("Zomato lunch", 900, "Food-Order", "with the team"),
        ("Order 450-B", 2000, "Shopping", None), ("100% juice", 80, "Quick-Commerce", None),
    ]:
        repo.create(date=date(2026, 12, 1), description=description, amount=amount, transaction_type=TransactionType.expense,
                    category=categories.get_by_name(category), account=account, notes=notes)

    def find(search):
        return sorted(t.description for t in repo.filter(search=search))
    assert find("dinner ZOMATO") == ["Zomato dinner"]
    assert find('"dinner zomato"') == [] and find('"zomato d"') == ["Zomato dinner"]
    assert find("team") == ["Zomato lunch"] and find("shopping") == ["Order 450-B"] and len(find("hdfc")) == 4
    assert find("450") == ["Order 450-B", "Zomato dinner"]
    assert find(">500") == find("> ₹500") == ["Order 450-B", "Zomato lunch"]
    assert find("zomato <=450.50") == ["Zomato dinner"] and find(">=2,000") == ["Order 450-B"]
    assert find("400-900") == ["Zomato dinner", "Zomato lunch"]
    assert find("zomato txns > 500") == find("zomato more than 0.5k transactions") == ["Zomato lunch"]
    assert find("zomato = 900") == find("zomato 500+") == ["Zomato lunch"] and find("txns") == []
    assert find("under 100") == ["100% juice"] and find("zomato > 450 < 900") == ["Zomato dinner"]
    assert find("100%") == ["100% juice"] and find("%") == ["100% juice"] and find("_") == []
    assert len(find("  ")) == 4 and find("450-b") == ["Order 450-B"]
