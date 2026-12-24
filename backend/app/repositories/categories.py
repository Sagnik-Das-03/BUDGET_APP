from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Category
from app.repositories.category_groups import EXPENSE, INVESTMENT, SAVINGS, CategoryGroupRepository
from typing import Optional

# Default seed set - includes the expansion agreed on during setup (Transport/Utilities
# split out of the old catch-all "Subscriptions" bucket) and the savings/expense split
# agreed on afterward: SIP and Savings are money that's still yours (invested, or sent
# to family as pooled household savings) so they're excluded from the Expenses/Net
# Savings KPI; Gift is for one-way support payments that behave like a real expense.
#
# Colors: an 11-hue modern categorical set (validated with the dataviz skill's
# validate_palette.js against both the light #fcfcfb and dark #1c1b19 chart
# surfaces - passes lightness band, chroma floor, adjacent CVD separation and
# contrast as one set in both modes; the CVD check WARNs on one pair in the 6-8
# floor band, which is legal here since every category name is always shown as
# a direct label next to its swatch). "Other" is deliberately excluded from that
# set and kept as neutral muted ink, same precedent as the chart palette's "goal"
# color - a catch-all bucket doesn't need to compete for hue distinctiveness.
#
# Travel (#16A34A, a true green ~142° hue) was added later for flight/train/
# intercity-bus bookings, split out of Transport (kept for everyday local
# transport - autos, cabs) - see scripts/reclassify_travel.py for the one-off
# move of existing transactions. It sits in the widest open hue gap in the
# original 11 (between SIP's lime ~83° and Savings' teal ~175°) but was
# picked by hand, not re-run through validate_palette.js - eyeball it in both
# themes and adjust via Settings if it reads too close to a neighbor.
#
# is_essential is a starting guess (fixed/unavoidable obligation vs flexible
# spending), not a judgment the app can verify - Rent/Utilities/Transport
# default essential, everything else (including the Other catch-all)
# defaults discretionary. Change any of it anytime via Settings; it's
# independent of counts_as_expense, which is why SIP/Savings still need a
# value here even though the split only ever looks at real expenses.
# (name, color, group key, is_essential) - the group decides counts_as_expense.
DEFAULT_CATEGORIES = [
    ("Income", "#3B82F6", EXPENSE, True),
    ("Subscriptions", "#8B5CF6", EXPENSE, False),
    ("Quick-Commerce", "#0891B2", EXPENSE, False),
    ("Shopping", "#D97706", EXPENSE, False),
    ("Food-Order", "#EC4899", EXPENSE, False),
    ("SIP", "#65A30D", INVESTMENT, True),
    ("Savings", "#0D9488", SAVINGS, True),
    ("Gift", "#D946EF", EXPENSE, False),
    ("RENT", "#F43F5E", EXPENSE, True),
    ("Transport", "#6366F1", EXPENSE, True),
    ("Utilities", "#EA580C", EXPENSE, True),
    ("Travel", "#16A34A", EXPENSE, False),
    ("Other", "#898781", EXPENSE, False),
]

# The built-in Transfer category (Category.is_transfer): money moved between
# two profiles of one account. Neutral slate, no group: it is never spending,
# income or saving.
TRANSFER = "Transfer"
TRANSFER_COLOR = "#64748B"


class CategoryRepository:
    def __init__(self, session: Session):
        self.session = session

    def list(self, include_inactive: bool = False) -> list[Category]:
        stmt = select(Category).order_by(Category.name)
        if not include_inactive:
            stmt = stmt.where(Category.is_active.is_(True))
        return list(self.session.scalars(stmt))

    def choosable(self) -> "list[Category]":
        """What can be picked for a new or imported transaction, or guessed by
        the AI: everything but Transfer, which only "Mark as transfer" sets."""
        return [c for c in self.list() if not c.is_transfer]

    def get_by_name(self, name: str) -> Optional[Category]:
        return self.session.scalar(select(Category).where(Category.name == name))

    def get_or_create(self, name: str, color_hex: str = "#898781", is_essential: bool = True,
                       group_key: str = EXPENSE) -> Category:
        """A new category starts in group_key (Expenses unless told otherwise)
        - move it to Savings, Investments or your own group from Settings."""
        cat = self.get_by_name(name)
        if cat:
            return cat
        groups = CategoryGroupRepository(self.session)
        groups.ensure_built_ins()
        group = groups.get_by_key(group_key) or groups.get_by_key(EXPENSE)
        cat = Category(name=name, color_hex=color_hex, is_active=True, is_essential=is_essential,
                        group_id=group.id, counts_as_expense=group.counts_as_expense)
        self.session.add(cat)
        self.session.flush()
        return cat

    def add(self, name: str, color_hex: str = "#898781") -> Category:
        existing = self.get_by_name(name)
        if existing:
            if not existing.is_active:
                existing.is_active = True
            return existing
        return self.get_or_create(name, color_hex)

    def rename(self, category_id: int, new_name: str) -> Optional[Category]:
        cat = self.session.get(Category, category_id)
        if not cat:
            return None
        # Transfers and splits remember the category they came from by name: it
        # decides what still counts as saved, and what undoing puts back.
        from app.models import SplitLink, TransferLink
        old = cat.name
        cat.name = new_name
        self.session.execute(update(TransferLink).where(TransferLink.previous_category == old).values(previous_category=new_name))
        self.session.execute(update(SplitLink).where(SplitLink.original_category == old).values(original_category=new_name))
        self.session.flush()
        return cat

    def set_color(self, category_id: int, color_hex: str) -> Optional[Category]:
        cat = self.session.get(Category, category_id)
        if not cat:
            return None
        cat.color_hex = color_hex
        self.session.flush()
        return cat

    def set_counts_as_expense(self, category_id: int, counts_as_expense: bool) -> Optional[Category]:
        """Kept for callers that only know the old yes/no (older export
        bundles, older phone Config tabs): if the answer differs from the
        category's group, it moves to the built-in Expenses or Savings group."""
        cat = self.session.get(Category, category_id)
        if not cat:
            return None
        if cat.is_transfer:
            return cat  # never spending nor saving, and in no group
        if cat.counts_as_expense != counts_as_expense or cat.group_id is None:
            groups = CategoryGroupRepository(self.session)
            groups.ensure_built_ins()
            groups.assign(cat, groups.get_by_key(EXPENSE if counts_as_expense else SAVINGS))
        return cat

    def set_group(self, category_id: int, group_key: str) -> Optional[Category]:
        cat = self.session.get(Category, category_id)
        group = CategoryGroupRepository(self.session).get_by_key(group_key)
        if not cat or not group:
            return None
        if not cat.is_transfer:
            CategoryGroupRepository(self.session).assign(cat, group)
        return cat

    def set_is_essential(self, category_id: int, is_essential: bool) -> Optional[Category]:
        cat = self.session.get(Category, category_id)
        if not cat:
            return None
        cat.is_essential = is_essential
        self.session.flush()
        return cat

    def deactivate(self, category_id: int) -> Optional[Category]:
        cat = self.session.get(Category, category_id)
        if not cat:
            return None
        cat.is_active = False
        self.session.flush()
        return cat

    def ensure_defaults(self) -> None:
        """Seeds the built-in groups, the default categories and the starter
        KPIs, and puts every category into a group. A category with no group
        yet (one created before groups existed) is placed by its old flag:
        counts as expense -> Expenses; otherwise its default group if it's a
        default category (SIP -> Investments), else Savings. After that a
        category's group is entirely the user's - it's never reset on a later
        restart - and counts_as_expense is re-synced from the group, so the
        two can't drift apart. is_essential is likewise only set at creation."""
        from app.repositories.kpis import KpiRepository  # kpis -> app_settings; avoids import order issues

        groups = CategoryGroupRepository(self.session)
        groups.ensure_built_ins()
        groups.seed_starters()
        default_group ={name: key for name, _c, key, _e in DEFAULT_CATEGORIES}
        for name, color, group_key, is_essential in DEFAULT_CATEGORIES:
            self.get_or_create(name, color, is_essential, group_key)
        self.ensure_transfer()
        by_id = {g.id: g for g in groups.list()}
        for cat in self.session.scalars(select(Category).where(Category.is_transfer.is_(False))):
            group = by_id.get(cat.group_id)
            if group is None:
                key = EXPENSE if cat.counts_as_expense else default_group.get(cat.name, SAVINGS)
                if key == EXPENSE and not cat.counts_as_expense:
                    key = SAVINGS
                group = groups.get_by_key(key)
                cat.group_id = group.id
            if cat.counts_as_expense != group.counts_as_expense:
                cat.counts_as_expense = group.counts_as_expense
        # The income category is found by flag; a profile from before the flag
        # existed has its category named "Income" (the default seed) flagged once.
        if self.income_category() is None:
            seeded = self.get_by_name("Income")
            if seeded is not None:
                seeded.is_income = True
        self.session.flush()
        KpiRepository(self.session).seed_defaults()

    def ensure_transfer(self) -> Category:
        """The Transfer category, made once. A category already named
        Transfer (typed into a Sheet, say) becomes it rather than a second one."""
        cat = self.transfer_category()
        if cat is None:
            cat = self.get_by_name(TRANSFER)
            if cat is None:
                cat = Category(name=TRANSFER, color_hex=TRANSFER_COLOR, is_active=True, is_essential=False)
                self.session.add(cat)
            self.mark_transfer(cat)
        return cat

    def mark_transfer(self, cat: Category) -> None:
        cat.is_transfer, cat.group_id, cat.counts_as_expense, cat.is_income = True, None, False, False
        self.session.flush()

    def transfer_category(self) -> Optional[Category]:
        return self.session.scalar(select(Category).where(Category.is_transfer.is_(True)).order_by(Category.id))

    def income_category(self) -> Optional[Category]:
        return self.session.scalar(select(Category).where(Category.is_income.is_(True)).order_by(Category.id))
