"""What each tab of a profile's Google Sheet holds, for the live schema page.
app/sync/reports.py writes these tabs; tests/test_sheet_schema.py fails when a
table here is no longer what it writes."""
from app.sheets.mapping import HEADERS
from app.sync.periods import PERIOD_RE, YEAR_RE
from app.core.utils import month_label_for

# Where the app keeps each column of the Transactions tab.
STORED_IN = {
    "Transaction ID": "transactions.transaction_id", "Date": "transactions.date", "Description": "transactions.description",
    "Category": "categories.name", "Account": "accounts.name", "Amount": "transactions.amount",
    "Type": "transactions.transaction_type", "Month": "transactions.period_key", "Notes": "transactions.notes",
    "Deleted": "transactions.deleted_at",
}
_MONEY = ["Income", "Expenses", "Investments", "Savings", "Net Savings", "Savings Rate"]
_LIST = ("Transactions", ["Date", "Description", "Category", "Type", "Amount"])
_TREND = ["Income", "Expenses", "Net Savings"]

# kind -> (what it is for, its tables as (title, columns))
KINDS: dict[str, tuple[str, list[tuple[str, list[str]]]]] = {
    "transactions": ("Your data. The only tab you can edit: changes are merged on the next sync.", [("Transactions", HEADERS)]),
    "dashboard": ("The main figures, with charts.", [
        ("Figures", ["Metric", "This Month", "This Year", "All Time"]), ("Monthly Trend", ["Month", *_TREND]),
        ("Category Breakdown (All Time)", ["Category", "Total"]), ("Budget Goal vs Actual (with budgets)", ["Category", "Goal", "Actual"])]),
    "config": ("Settings that only the app's database has otherwise. The phone reads them here.", [
        ("Category Groups", ["Key", "Name", "Color", "Counts As Expense"]),
        ("Categories", ["Category", "Color", "Counts As Expense", "Is Essential", "Group", "Transfer"]),
        ("KPIs", ["Name", "Formula", "Format", "Description"]), ("Budgets", ["Category", "Period", "Goal Amount", "Goal Percent"]),
        ("Savings Goal", ["Period", "Goal Amount"]), ("Saved Views", ["Name", "Filters (JSON)"])]),
    "yearly": ("One row per year.", [("Years", ["Year", *_TREND])]),
    "monthly": ("One row per month.", [("Months", ["Month", *_MONEY])]),
    "weekly": ("The last 26 weeks.", [("Weeks", ["Week", *_TREND])]),
    "month": ("The current month.", [("Summary", _MONEY), ("Category Breakdown", ["Category", "Total"]), _LIST]),
    "year": ("The months of a year before the current one.", [
        ("Months", ["Month", *_MONEY]), ("Categories by Month", ["Category", "one per month", "Total"]), _LIST]),
    "view": ("One of your saved views.", [(t, ["Period", "Income", "Expenses", "Net"]) for t in ("Monthly", "Yearly", "Weekly (last 26)")]),
    "other": ("Not one of the app's tabs. It is left alone.", []),
}
_FIXED = {"Transactions": "transactions", "Dashboard": "dashboard", "Config": "config", "Yearly Summary": "yearly",
          "Monthly Breakdown": "monthly", "Weekly Summary": "weekly"}


def kind_of(title: str, top: list[list[str]], note: str) -> str:
    """`top`: the tab's first rows. `note`: what the app writes in A2 of each tab of its own."""
    if title == "Transactions":
        return "transactions"
    if not (len(top) > 1 and top[1][:1] == [note]):
        return "other"
    if title in _FIXED:
        return _FIXED[title]
    if PERIOD_RE.match(title) and top[0][:1] == [month_label_for(title)]:
        return "month"
    return "year" if YEAR_RE.match(title) and top[0][0].startswith(title) else "view"


def describe(title: str, rows: int, cols: int, top: list[list[str]], note: str) -> dict:
    """Column names only, never what is in the rows."""
    kind = kind_of(title, top, note)
    about, tables = KINDS[kind]
    out = {"title": title, "kind": kind, "about": about, "rows": rows, "cols": cols,
           "tables": [{"title": t, "columns": [{"name": c} for c in columns]} for t, columns in tables]}
    if kind == "transactions":
        # As they really are: someone may have renamed, moved or added one.
        there = [str(c).strip() for c in (top[0] if top else [])]
        out["tables"][0]["columns"] = [
            {"name": c, "stored_in": STORED_IN[c], "ok": there[i:i + 1] == [c]} for i, c in enumerate(HEADERS)
        ] + [{"name": c, "stored_in": None, "ok": False, "extra": True} for c in there[len(HEADERS):] if c]
    return out
