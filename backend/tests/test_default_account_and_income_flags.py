from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.category_groups import CategoryGroupRepository


def test_default_account_is_found_by_flag_not_name(session):
    accounts = AccountRepository(session)
    primary = accounts.default()
    assert primary.name == "Primary" and primary.is_default

    primary.name = "SBI Savings"  # renaming must not make a blank account recreate "Primary"
    session.flush()
    assert accounts.resolve(None).id == primary.id
    assert accounts.resolve("   ").id == primary.id
    assert accounts.get_by_name("Primary") is None


def test_resolve_uses_a_named_account_when_given(session):
    accounts = AccountRepository(session)
    cash = accounts.resolve("Cash")
    assert cash.name == "Cash" and not cash.is_default


def test_set_default_moves_the_flag(session):
    accounts = AccountRepository(session)
    cash = accounts.get_or_create("Cash")
    accounts.set_default(cash)
    assert accounts.default().id == cash.id
    assert accounts.get_by_name("Primary").is_default is False


def test_income_category_is_found_by_flag_and_survives_a_rename(session):
    cats = CategoryRepository(session)
    income = cats.income_category()
    assert income is not None and income.name == "Income"
    income.name = "Salary & Income"
    session.flush()
    cats.ensure_defaults()  # must not re-create or re-flag a category called "Income"
    assert cats.income_category().name == "Salary & Income"
    assert sum(1 for c in cats.list() if c.is_income) == 1


def test_income_category_is_not_counted_in_a_spending_group(session):
    counts = CategoryGroupRepository(session).category_counts()
    expense = CategoryGroupRepository(session).get_by_key("expense")
    income = CategoryRepository(session).income_category()
    assert income.group_id == expense.id
    in_expense = [c for c in CategoryRepository(session).list() if c.group_id == expense.id and not c.is_income]
    assert counts[expense.id] == len(in_expense)
