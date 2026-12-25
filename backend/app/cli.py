from datetime import date as date_type

import typer

from app.core.config import settings
from app.core.db import init_db, session_scope
from app.dashboard import calculations as calc
from app.models import TransactionType
from app.repositories.accounts import AccountRepository
from app.repositories.categories import CategoryRepository
from app.repositories.transactions import TransactionRepository
from app.sync import scheduler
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


@app.command("reset-password")
def reset_password(name: str = typer.Argument(..., help="The account, profile or admin to give a new password"),
                   profile: bool = typer.Option(False, "--profile", help="A profile, where an account has the same name")):
    """Sets a new password for a forgotten one, admin's included, without the
    old one. Run on this computer: being able to run it is the check. The
    new password is asked for twice, never shown, and never in the command
    line (so not in the shell history)."""
    is_account = registry.get_account(name) is not None and not profile
    if not is_account and not registry.exists(name):
        typer.echo(f"No account or profile is called {name!r}.")
        raise typer.Exit(1)
    if not is_account and registry.account_for_tenant(name):
        typer.echo(f"{name!r} logs in with its account's password: reset {registry.account_for_tenant(name)!r} instead.")
        raise typer.Exit(1)
    password = typer.prompt("New password", hide_input=True, confirmation_prompt=True)
    if len(password) < 4:
        typer.echo("At least 4 characters, as in Settings.")
        raise typer.Exit(1)
    if is_account:
        registry.set_account_password(name, password)
    else:
        registry.set_password(name, password)
    typer.echo(f"New password set for {'account' if is_account else 'profile'} {name!r}.")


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
