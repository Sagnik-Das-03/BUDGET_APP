"""Runs the Android host's real server.py on this machine, against an
in-memory stand-in for Google Sheets - used by test_android_host.py, and by
hand to look at the phone's UI without a phone:

    python tests/android_host.py 8123 <empty folder>     LAN password: lan

Its own process on purpose: the phone's settings (BUDGET_TRACKER_HOME,
read-only mode) are read once, when app.core.config is first imported."""
import json
import os
import sys
import threading
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = "manifest"


def _transactions(seed: int) -> list[list[str]]:
    from app.sheets import mapping
    rows = [mapping.HEADERS]
    today = date.today()
    samples = [("Salary", "Salary", "Income", 85000), ("Groceries", "Food", "Expense", 2350),
               ("Electricity bill", "Utilities", "Expense", 1840), ("Metro card", "Travel", "Expense", 500),
               ("Mutual fund", "SIP", "Expense", 10000), ("Dinner out", "Food", "Expense", 1260)]
    for i in range(60):
        desc, cat, kind, amount = samples[i % len(samples)]
        d = today - timedelta(days=i * 5)
        rows.append(mapping.to_row(
            transaction_id=f"TXN-{d.year}-{i + 1:06d}", date=d, description=f"{desc} {seed}", category=cat,
            account="Primary", amount=amount + seed * i, transaction_type=kind,
            period_key=f"{d.year:04d}-{d.month:02d}", notes="", deleted=i == 7,
        ))
    return rows


def _txn_id(i: int) -> str:
    """The id _transactions gives its row i."""
    d = date.today() - timedelta(days=i * 5)
    return f"TXN-{d.year}-{i + 1:06d}"


def tabs(with_accounts: bool = True) -> dict:
    from app.security.user_registry import _hash_password
    asha, ravi, admin = (_hash_password(p) for p in ("asha-pw", "ravi-pw", "admin-pw"))
    viewers = [["Name", "Spreadsheet ID", "Password Hash", "Account"],
               ["Asha-HDFC", "s1", asha, "Asha"], ["Asha-SBI", "s2", asha, "Asha"], ["Ravi", "s3", ravi]]
    if not with_accounts:
        viewers = [row[:3] for row in viewers]
    return {
        (MANIFEST, "Viewers"): viewers,
        # What the desktop picked for each profile in Settings; Ravi's row is
        # from an older desktop, without those columns.
        (MANIFEST, "Registry Backup"): [["Username", "DB File", "Password Hash", "Spreadsheet ID", "Color", "Tags"],
                                        ["admin", "admin.db", admin, ""],
                                        ["Asha-HDFC", "a1.db", "", "s1", "#9b59b6", '["family", "salary"]'],
                                        ["Asha-SBI", "a2.db", "", "s2", "", ""], ["Ravi", "r.db", "", "s3"]],
        **{(f"s{i}", "Transactions"): _transactions(i) for i in (1, 2, 3)},
        # Asha chose dollars for one profile, chart colours, a balance and a
        # transfer to her other profile; the others' desktop is older and says nothing.
        **{(f"s{i}", "Config"): [["App Configuration"], ["note"], ["Currency", "USD"], [],
                                 ["Chart Colors"], ["Key", "Color"], ["income", "#112233"], ["nonsense", "#445566"], [],
                                 ["Unusual Dismissed"], ["Transaction ID"], [_txn_id(2)], [],
                                 ["Balance Checks"], ["Account", "Date", "Balance"],
                                 ["Primary", (date.today() - timedelta(days=40)).isoformat(), "$12,000.00"], [],
                                 ["Transfer Links"], ["Transaction ID", "Other Profile", "Other Transaction ID"],
                                 [_txn_id(1), "Asha-SBI", "TXN-OTHER"], [],
                                 ["Dismissed Recurring Income"], ["Amount", "Period"], ["85000", "2026-01"], [],
                                 ["Savings Goal (blank Period = recurring monthly default)"], ["Period", "Goal Amount"], ["", "$1,500.00"]]
           for i in (1,)},
    }


class FakeSheets:
    def __init__(self, data: dict):
        self.data = data

    def get_rows(self, spreadsheet_id: str, tab: str) -> list[list[str]]:
        return [list(r) for r in self.data.get((spreadsheet_id, tab), [])]


def _phone_screen() -> None:
    """Stands in for the phone app's Desktop card, typed instead of tapped:
    on, off, unlink, yes (the numbers match), status.
    quick {"account", "profile", "transaction"} fills in the quick add form."""
    from app.phone_link import host
    actions = {"on": host.switch_on, "off": host.switch_off, "unlink": host.unlink, "status": lambda: None,
               "yes": lambda: host.confirm(host.status()["code"])}
    for line in sys.stdin:
        if line.startswith("quick "):
            import quick_add
            form = json.loads(line[6:])
            try:
                quick_add.add(form["account"], form["profile"], json.dumps(form["transaction"]))
                error = ""
            except Exception as e:
                error = str(e)
            print("SCREEN " + json.dumps({"error": error, "profiles": json.loads(quick_add.profiles_json(form["account"]))}), flush=True)
        if line.strip() in actions:
            actions[line.strip()]()
            print("SCREEN " + host.status_json(), flush=True)


def readers(*profiles: str) -> dict:
    """Reader keys, as the linked desktop sends them: made up, never Google's."""
    key = json.dumps({"type": "service_account", "private_key": "made-up", "client_email": "reader@example.invalid"})
    return {"list": key, "profiles": {name: key for name in profiles or ("Asha-HDFC", "Asha-SBI", "Ravi")}}


def main(port: int, home: str) -> None:
    os.environ["BUDGET_TRACKER_HOME"] = home
    os.environ["READ_ONLY_MODE"] = "true"
    os.environ["VIEWER_MANIFEST_SPREADSHEET_ID"] = MANIFEST
    os.environ["BUDGET_TRACKER_FRONTEND_DIST"] = str(ROOT / "frontend" / "dist")
    # backend/app first: the phone's folder holds its own (possibly older) copy.
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "android" / "app" / "src" / "main" / "python")]
    sys.dont_write_bytecode = True  # the phone folder is bundled as-is
    import server
    import viewers
    fake = FakeSheets(tabs())
    viewers.GoogleSheetsService = lambda key_text: fake
    viewers.Readers.take(readers())
    viewers.refresh_all()
    threading.Thread(target=_phone_screen, daemon=True).start()
    server.start_server(host="127.0.0.1", port=port)


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])
