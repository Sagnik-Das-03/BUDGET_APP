from datetime import date as date_type

import typer

from app.core.config import settings
from app.core.db import init_db, session_scope
from app.dashboard import calculations as calc
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.sheets.adapter import GoogleSheetsService
from app.sync import scheduler
from app.sync.reports import apply_password_resets_from_backup, restore_registry_from_backup
from app.security.user_registry import registry
from app.core.utils import period_key_for

app = typer.Typer(help="Budget Tracker CLI")
category_app = typer.Typer(help="Manage categories")
app.add_typer(category_app, name="category")


def _bootstrap():
    init_db()


@app.command("add-transaction")
def add_transaction(
    description: str = typer.Option(..., "--description", "-d"),
    amount: float = typer.Option(..., "--amount", "-a"),
    type: str = typer.Option("Expense", "--type", "-t"),
    category: str = typer.Option("Other", "--category", "-c"),
    account: str = typer.Option(None, "--account", help="defaults to the default account"),
    date: str = typer.Option(None, "--date", help="YYYY-MM-DD, defaults to today"),
    notes: str = typer.Option(None, "--notes"),
):
    _bootstrap()
    d = date_type.fromisoformat(date) if date else date_type.today()
    with session_scope() as session:
        cat = CategoryRepository(session).add(category)
        acct = AccountRepository(session).resolve(account)
        txn = TransactionRepository(session).create(
            date=d, description=description, amount=amount, transaction_type=TransactionType(type),
            category=cat, account=acct, notes=notes,
        )
        typer.echo(f"Created {txn.transaction_id}: {d} {description} {amount} ({type}, {category})")


@app.command("list")
def list_transactions(year: int = None, month: int = None, limit: int = 50):
    _bootstrap()
    with session_scope() as session:
        rows = TransactionRepository(session).filter(year=year, month=month)[:limit]
        for t in rows:
            ttype = t.transaction_type.value if hasattr(t.transaction_type, "value") else t.transaction_type
            typer.echo(f"{t.transaction_id}  {t.date}  {t.description[:40]:<40}  {t.category.name:<16}  {ttype:<8}  {t.amount:>10.2f}")


@app.command("dashboard")
def dashboard_cmd(range: str = "this_month"):
    _bootstrap()
    with session_scope() as session:
        range_fn = {
            "this_week": calc.range_this_week, "this_month": calc.range_this_month,
            "this_year": calc.range_this_year,
        }.get(range)
        d_from, d_to = range_fn() if range_fn else (None, None)
        s = calc.totals(session, d_from, d_to)
        typer.echo(f"Income:    {s['income']:>12,.2f}")
        typer.echo(f"Expenses:  {s['expenses']:>12,.2f}")
        typer.echo(f"Investments: {s['sip']:>10,.2f}")
        typer.echo(f"Savings:   {s['cash_savings']:>12,.2f}")
        typer.echo(f"Net:       {s['net']:>12,.2f}")
        typer.echo(f"Savings %: {s['savings_rate'] * 100:>11.1f}%")
        typer.echo("\nBy category:")
        for row in calc.by_category(session, d_from, d_to):
            typer.echo(f"  {row['category']:<16} {row['total']:>12,.2f}")


@app.command("sync-now")
def sync_now():
    _bootstrap()
    # run_once() reads the active user's spreadsheet id/credentials from the
    # scheduler module's own cache, which only gets populated by starting the
    # scheduler (app/main.py's startup) or reloading it explicitly - neither
    # of which happens in a one-shot CLI invocation. Without this, run_once()
    # always sees the cache's empty defaults and reports "not configured",
    # even for a user who's fully set up and syncing fine through the app.
    scheduler.reload_for_active_user()
    result = scheduler.run_once()
    typer.echo(result)


@app.command("set-lan-password")
def set_lan_password(
    username: str = typer.Option(..., "--username", "-u"),
    password: str = typer.Option(..., "--password", "-p", prompt=True, hide_input=True, confirmation_prompt=True),
):
    """Sets (or changes) the hashed LAN-wide HTTP Basic Auth credentials -
    see app/security/auth.py and app/security/user_registry.py's get_lan_auth/set_lan_auth.
    Replaces editing AUTH_USERNAME/AUTH_PASSWORD in .env directly, so this
    credential is never stored in plaintext anywhere on disk. Run with no
    --password to be prompted (and not echoed) instead of putting it on the
    command line, where shell history would keep a plaintext copy."""
    _bootstrap()
    registry.set_lan_auth(username, password)
    typer.echo(f"LAN auth credentials set for username {username!r}.")


@app.command("clear-lan-password")
def clear_lan_password():
    """Turns LAN-wide HTTP Basic Auth back off entirely (same as never
    having set it) - for recovering from a forgotten password, since
    unlike a tenant/account password there's no separate admin-reset path
    for this one; it gates the whole server, admin included."""
    _bootstrap()
    registry.clear_lan_auth()
    typer.echo("LAN auth credentials cleared - the server is open again.")


@app.command("restore-registry")
def restore_registry():
    """Disaster recovery for a lost/corrupted backend/data/users_registry.yaml:
    re-adds any user missing from it using the "Registry Backup" tab
    (see app/sync/reports.py's regenerate_registry_backup/
    restore_registry_from_backup) - reattaches their ORIGINAL .db file
    (which survives on disk even when the registry listing it is gone)
    rather than creating a new empty one. Never touches an entry that
    already exists, so this is always safe to re-run."""
    if not settings.viewer_manifest_spreadsheet_id:
        typer.echo("VIEWER_MANIFEST_SPREADSHEET_ID is not set in .env - nothing to restore from.")
        raise typer.Exit(1)
    if not settings.google_service_account_key_path:
        typer.echo("GOOGLE_SERVICE_ACCOUNT_KEY_PATH is not set in .env - can't read the backup.")
        raise typer.Exit(1)
    sheets = GoogleSheetsService(settings.google_service_account_key_path)
    restored = restore_registry_from_backup(sheets, settings.viewer_manifest_spreadsheet_id)
    if restored:
        typer.echo(f"Restored {len(restored)} user(s): {', '.join(restored)}")
    else:
        typer.echo("Nothing to restore - every backed-up user is already in the registry.")


@app.command("reset-passwords")
def reset_passwords():
    """Password reset via Sheets, not a local file edit: clear a user's
    Password Hash cell in the "Registry Backup" tab by hand (in Google
    Sheets), then run this - it clears that same password locally, putting
    the profile back to the open "no password set" state so a fresh one can
    be set from Settings. Only acts where the Sheet cell is blank AND the
    local registry still has a password for that user, so this is always
    safe to re-run (nothing left to reset = no-op)."""
    if not settings.viewer_manifest_spreadsheet_id:
        typer.echo("VIEWER_MANIFEST_SPREADSHEET_ID is not set in .env - nothing to read resets from.")
        raise typer.Exit(1)
    if not settings.google_service_account_key_path:
        typer.echo("GOOGLE_SERVICE_ACCOUNT_KEY_PATH is not set in .env - can't read the backup.")
        raise typer.Exit(1)
    sheets = GoogleSheetsService(settings.google_service_account_key_path)
    reset = apply_password_resets_from_backup(sheets, settings.viewer_manifest_spreadsheet_id)
    if reset:
        typer.echo(f"Reset {len(reset)} user(s): {', '.join(reset)} - set a new password for them in Settings.")
    else:
        typer.echo("Nothing to reset - no blank Password Hash cell matches a user who still has one locally.")


@app.command("import-legacy")
def import_legacy(xlsx_path: str = typer.Argument(..., help="Path to the legacy Excel workbook")):
    from scripts.seed_from_existing_xlsx import run_seed
    _bootstrap()
    run_seed(xlsx_path)


@category_app.command("add")
def category_add(name: str, color: str = "#898781"):
    _bootstrap()
    with session_scope() as session:
        cat = CategoryRepository(session).add(name, color)
        typer.echo(f"Category ready: {cat.name} ({cat.color_hex})")


@category_app.command("list")
def category_list():
    _bootstrap()
    with session_scope() as session:
        for c in CategoryRepository(session).list():
            typer.echo(f"{c.id:<4} {c.name:<20} {c.color_hex}")


@category_app.command("deactivate")
def category_deactivate(category_id: int):
    _bootstrap()
    with session_scope() as session:
        cat = CategoryRepository(session).deactivate(category_id)
        typer.echo(f"Deactivated {cat.name}" if cat else "Not found")


if __name__ == "__main__":
    app()
