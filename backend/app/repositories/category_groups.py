import re
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Category, CategoryGroup

EXPENSE, SAVINGS, INVESTMENT = "expense", "savings", "investment"

# (key, name, color, counts_as_expense)
BUILT_IN_GROUPS = [
    (EXPENSE, "Expenses", "#E6261F", True),
    (SAVINGS, "Savings", "#0D9488", False),
    (INVESTMENT, "Investments", "#65A30D", False),
]

# Starter custom groups, created once per profile and then entirely the
# user's (rename, recolor, delete) - tracked by a flag so a deleted one
# doesn't come back on the next restart. (name, color, counts_as_expense)
STARTER_GROUPS = [
    ("EMI", "#7C3AED", True),
    ("Insurance", "#0EA5E9", True),
]
_STARTERS_SEEDED_KEY = "category_groups_seeded"

# Names custom KPI formulas already use for the period totals, so a group's
# key can never shadow one (see app/dashboard/kpi_formula.py and api/kpis.py).
RESERVED_KEYS = {"income", "expenses", "net"}


def key_for(name: str, taken: set[str]) -> str:
    """"Loan EMI" -> "loan_emi": a valid formula variable name, unique among
    existing keys and the reserved totals."""
    base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "group"
    if base[0].isdigit():
        base = "g_" + base
    if base in RESERVED_KEYS:
        base += "_group"
    key, n = base, 2
    while key in taken:
        key, n = f"{base}_{n}", n + 1
    return key


class CategoryGroupRepository:
    def __init__(self, session: Session):
        self.session = session

    def list(self) -> list[CategoryGroup]:
        return list(self.session.scalars(select(CategoryGroup).order_by(CategoryGroup.built_in.desc(), CategoryGroup.id)))

    def get(self, group_id: int) -> Optional[CategoryGroup]:
        return self.session.get(CategoryGroup, group_id)

    def get_by_key(self, key: str) -> Optional[CategoryGroup]:
        return self.session.scalar(select(CategoryGroup).where(CategoryGroup.key == key))

    def category_counts(self) -> dict[int, int]:
        rows = self.session.execute(
            select(Category.group_id, func.count(Category.id))
            .where(Category.is_active.is_(True), Category.is_income.is_(False), Category.is_transfer.is_(False))  # neither is money going out
            .group_by(Category.group_id)
        )
        return {gid: n for gid, n in rows if gid is not None}

    def ensure_built_ins(self) -> None:
        for key, name, color, counts in BUILT_IN_GROUPS:
            group = self.get_by_key(key)
            if group is None:
                self.session.add(CategoryGroup(key=key, name=name, color_hex=color, counts_as_expense=counts, built_in=True))
            elif group.counts_as_expense != counts or not group.built_in:
                # The three built-ins' meaning is fixed; only their name and color are yours to change.
                group.counts_as_expense, group.built_in = counts, True
        self.session.flush()

    def seed_starters(self) -> None:
        from app.repositories.app_settings import AppSettingRepository

        settings = AppSettingRepository(self.session)
        if settings.get(_STARTERS_SEEDED_KEY):
            return
        existing = {g.name.lower() for g in self.list()}
        for name, color, counts in STARTER_GROUPS:
            if name.lower() not in existing:
                self.create(name, color, counts)
        settings.set(_STARTERS_SEEDED_KEY, "1")

    def create(self, name: str, color_hex: str = "#898781", counts_as_expense: bool = False,
               key: Optional[str] = None) -> CategoryGroup:
        taken = {g.key for g in self.list()}
        group = CategoryGroup(
            key=key if key and key not in taken else key_for(name, taken),
            name=name.strip(), color_hex=color_hex, counts_as_expense=counts_as_expense, built_in=False,
        )
        self.session.add(group)
        self.session.flush()
        return group

    def update(self, group: CategoryGroup, *, name: Optional[str] = None, color_hex: Optional[str] = None,
               counts_as_expense: Optional[bool] = None) -> CategoryGroup:
        if name is not None:
            group.name = name.strip()
        if color_hex is not None:
            group.color_hex = color_hex
        if counts_as_expense is not None and not group.built_in and counts_as_expense != group.counts_as_expense:
            group.counts_as_expense = counts_as_expense
            for cat in self.session.scalars(select(Category).where(Category.group_id == group.id)):
                cat.counts_as_expense = counts_as_expense
        self.session.flush()
        return group

    def delete(self, group: CategoryGroup) -> None:
        """Only a custom group with no categories left in it - the caller
        checks both and says why, so nothing is ever silently regrouped."""
        self.session.delete(group)
        self.session.flush()

    def assign(self, category: Category, group: CategoryGroup) -> None:
        category.group_id = group.id
        category.counts_as_expense = group.counts_as_expense
        self.session.flush()
