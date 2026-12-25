# The command line

Everything here runs on the computer that holds the app, from a terminal. The
app's own window is not needed, and most of it works while the app runs.

## Getting started

The commands need `backend/.venv`, which `run.bat` creates the first time.
Open a terminal (a second one, if the app runs in the first):

```
cd budget_tracker\backend
.venv\Scripts\activate
python -m app.cli --help
```

`--help` after any command lists its options, for example
`python -m app.cli add-transaction --help`.

**Which profile:** commands that read or change money data act on the
profile last opened in the app on this computer.

## Money

| Command | What it does |
|---|---|
| `python -m app.cli add-transaction -d "Coffee" -a 150` | Adds a transaction. Options: `-t Expense` or `-t Income` (default Expense), `-c Food` (category, default Other; made if it doesn't exist), `--account Cash`, `--date 2026-12-01` (default today), `--notes "..."`. |
| `python -m app.cli list` | The latest 50 transactions. Options: `--year 2026`, `--month 9`, `--limit 100`. |
| `python -m app.cli dashboard` | Income, spending, investments, savings, net and savings rate, then each category. `--range this_week`, `this_month` (default), `this_year`, or anything else for all time. |
| `python -m app.cli sync-now` | Syncs the profile with its Google Sheet once, as *Sync now* does. |

## Categories

| Command | What it does |
|---|---|
| `python -m app.cli category list` | Each active category with its number and colour. |
| `python -m app.cli category add "Pets" --color "#e87ba4"` | Adds a category (or keeps it if it exists). |
| `python -m app.cli category deactivate 12` | Hides category number 12 from the lists. Its transactions stay. |

## Passwords

| Command | What it does |
|---|---|
| `python -m app.cli reset-password Asha` | Sets a new password for the account `Asha` without the old one. It asks for the new one twice and never shows it. |
| `python -m app.cli reset-password admin` | The same for admin, when the admin password is forgotten. |
| `python -m app.cli reset-password Asha --profile` | A profile called `Asha` rather than the account of that name. A profile that belongs to an account logs in with the account's password, so reset the account instead. |

Being able to run this on the computer is the check: keep the computer locked.
A linked phone gets the new password with its next refresh.

## Old spreadsheet

| Command | What it does |
|---|---|
| `python -m app.cli import-legacy "C:\path\to\workbook.xlsx"` | Imports the Excel workbook used before this app, once. |

## Keeping the app running

*tools.bat > Start with Windows* starts the app at login and starts it again if
it stops. To control it by hand:

| Command | What it does |
|---|---|
| `python -m app.core.keeper status` | Whether it runs. |
| `python -m app.core.keeper stop` | Stops the app until the next login. |
| `python -m app.core.keeper` | Starts it again and keeps it running, in this terminal: closing the terminal stops it. Logging out and in again starts it in the background instead. |

Its logs are in `backend/data/logs/` (one file per day, kept for 30 days).

## If the profile list is lost

The list of accounts and profiles is `backend/data/users_registry.yaml`. Each
profile's database keeps its own entry too, so if that file is deleted or
broken, the app writes it again from the databases the next time it starts
(a broken file is kept as `users_registry.yaml.broken`). Nothing to run.
Losing the whole `data` folder still needs a backup of the folder.
