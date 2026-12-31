# The command line

Everything here runs on the computer that holds the app, from a terminal. The
app's own window is not needed, and most of it works while the app runs.

## The tools menu

Double-click `tools.bat` in the `budget-tracker` folder. Each choice runs one
script from `scripts\`, which can also be run on its own.

| Choice | Script | What it does |
|---|---|---|
| 1 Start with Windows | `scripts\autostart.bat` | Turns starting at login on or off, or shows whether it is on. |
| 2 Sync now | `scripts\sync_now.bat` | One sync with the Google Sheet, without opening the app. |
| 3 Fill demo profiles | `scripts\load_demo.bat` | Fills the demo account's profiles with made-up transactions up to today. |
| 6 Redact a statement | `scripts\redact.bat` | A masked copy of a bank statement, safe to share for a new parser. |
| 4 Install on the phone | `scripts\install_phone.bat` | Builds the phone app and installs it over USB, keeping its data. |
| 5 Publish to GitHub (phone) | `scripts\release_phone.bat` | Builds, checks and publishes the phone app for the version tag this commit has (`scripts/release.py`). |
| 7 Publish to GitHub (Windows) | `scripts\release_windows.bat` | Has GitHub make the setup file for the tagged version and attach it. |

## Getting started

The commands need `backend/.venv`, which `run.bat` creates the first time.
Open a terminal (a second one, if the app runs in the first):

```
cd budget-tracker\backend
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
| `python -m app.cli reset-password Asha` | Sets a new password for the account `Asha` without the old one. It asks for the new one twice and never shows it. With two-step login on, *Forgot password?* on the login screen of this computer does the same with a code from the app. |
| `python -m app.cli reset-password admin` | The same for admin, when the admin password is forgotten. A profile logs in with its account's password, so reset the account instead. |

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

## The data folder

Everything the app keeps is in `backend/data/` (installed: `%LOCALAPPDATA%\BudgetTracker\data`):

| Folder | What's in it |
|---|---|
| `profiles/` | One SQLite database per profile. |
| `state/` | The list of accounts and profiles (`users_registry.yaml`), backup settings and the app's other small files. |
| `keys/` | Secrets: the key that locks each profile's Google key, the Google keys themselves, the login secret, the phone link. Never share or sync this folder. |
| `run/` | Only while the app runs: which process is which. |
| `logs/` | One file a day, kept for 30 days. |

An older folder, with everything loose in `data/`, is sorted into these the first
time a newer version starts. Files are only moved, not changed, and if one can't
move, everything goes back and it's tried again at the next start
(`app/core/paths.py`).

## If the profile list is lost

The list of accounts and profiles is `backend/data/state/users_registry.yaml`. Each
profile's database keeps its own entry too, so if that file is deleted or
broken, the app writes it again from the databases the next time it starts
(a broken file is kept as `users_registry.yaml.broken`). Nothing to run.
Losing the whole `data` folder still needs a backup of the folder.

## Putting a backup back

The daily backup (Admin page) writes one day per folder, or one locked
`.age` file per day once backups have a key. Close the app first, then from
`backend`:

| Command | What it does |
|---|---|
| `python -m app.backup restore "E:\BudgetTracker backups\2026-12-26"` | Puts that day back. What was there moves to `data-before-restore-…` first. |
| `python -m app.backup restore "E:\BudgetTracker backups\2026-12-27.age"` | The same for a locked day or a downloaded copy. It asks for the backup key (`AGE-SECRET-KEY-1…`) and doesn't show it as you paste. |
| `… restore "<file>.age" --key-file key.txt` | Reads the key from the file the Admin page gave you instead. |

A locked file is in the standard age format, so the `age` tool opens it too,
without this app: `age -d -i key.txt 2026-12-27.age > backup.zip`.
Without the key nothing opens it: keep the key somewhere other than the backup drive.

Every test run proves a restore works (`backend/tests/test_backup_round_trip.py`):
two profiles filled with made-up data are backed up locked, put back into an
empty folder as on a new computer, and every table, every other file and the
totals must come back the same.

## For developers

From `budget-tracker\backend`, with `.venv` active, after
`pip install -r requirements-dev.txt` and
`pip install --no-deps -r requirements-nodeps.txt` once:

| Command | What it does |
|---|---|
| `python -m pytest` | All backend tests, in parallel (one per CPU). Add `-n0` to run them one after another, or a file such as `tests/test_release.py` to run only that. |
| `python -m pytest e2e -n0` | The click-through tests: the app in Chrome, on a throwaway copy with made-up data in the demo account. Build the website first (`cd frontend`, `npm run build`). |
| `python scripts/formulas_doc.py` | Writes `docs/formulas.md` again from the code. The tests do it too, and fail when it changed. |
| `python scripts/reference_doc.py` | Writes `docs/api.md` (every endpoint) and `docs/settings.md` (every `.env` setting) again from the code. The tests do it too, and fail when they changed. |
| `python -m scripts.load_demo` | Fills the demo profiles (as tools.bat 3). `--dry-run` only shows what it would add. |
| `python -m scripts.grade_search` | Grades *Ask AI* on made-up transactions. `fresh` runs only the set not used for tuning. Needs an AI model. |
| `python -m scripts.bench_llm` | Compares the AI models on a labelled test set. `--models <key>,<key>` (the models folder's subfolders), `--tasks categorize`. Stop the app first. |

From `budget-tracker`, with `backend\.venv` still active (ruff and Playwright are in it):

| Command | What it does |
|---|---|
| `ruff check backend/app backend/tests backend/scripts scripts installer` | Lint: real mistakes only (`ruff.toml`). |
| `python scripts/type_check.py` (from `backend`, with its venv) | Types with pyright: errors already known are listed in `type-check-known.txt`, a new one fails. `--write` after fixing known ones. |
| `cd frontend && npx tsc -b && npx oxlint && npx vitest run` | Frontend types, lint and tests. |
| `cd frontend && npm run test:coverage` | The frontend tests with coverage. Below the floor in `vite.config.ts` it fails, as on GitHub. |
| `python scripts/build_site.py site-out` | The website (landing page, demo, code explorer) into `site-out`, as GitHub Pages publishes it. |
| `python scripts/record_video.py site-out` | The landing page's tour video (`demo.webm`), recorded from the demo in `site-out`. |
| `python scripts/check_site.py site-out` | Checks the built website in a browser: the demo's pages, adding, editing, deleting and the video. |
| `py scripts/copy_data_out.py [--install]` | Copies this code folder's data, settings and models to the installed app's folder, every file checked, nothing here changed; `--install` then installs the newest release. See [Installing](install.md). |
| `py scripts/docker_dev.py up` (`check`, `logs`, `down`, `reset`) | A development copy in one Docker container that picks up saved files: demo account, made-up data, its own data inside Docker. `up` prints the address; the demo and admin passwords are in `.env` (which git ignores), never printed. |
| `python scripts/screenshots.py <folder> [page ...]` | Screenshots from a throwaway copy with made-up data. `--compare master` takes before and after pictures, as a pull request's check does. |
| `py -3.13 -I scripts/check_secrets.py master HEAD` | Fails if the change adds a key, a private file or private data. |

GitHub runs the same checks on every pull request.

## Releasing a version

From `budget-tracker`, on `master`, with the notes in a file:

| Command | What it does |
|---|---|
| `py -3.13 scripts/release.py v1.64 --notes notes.md` | Checks first: on master, nothing uncommitted, the same as GitHub, the next version, notes not empty. Then tags, builds the phone app, checks its signature and version, and publishes it. GitHub then makes the Windows setup file and adds it. |
| `py -3.13 scripts/release.py v1.64 --notes notes.md --dry-run` | Everything but publishing: the checks, then the signed phone app built and checked as v1.64 (tagged here only while it builds, then untagged). Nothing is pushed or published. |
| `… --dry-run --windows` | Also starts the Windows setup file's check on GitHub on master: built, installed, updated and removed on a clean Windows, attached to no release. |
| `py -3.13 scripts/release.py` | Publishes the phone app again for the tag this commit already has (tools.bat 5). |
| `py -3.13 installer/build.py` | What the setup file installs, into `installer/out/app` (GitHub does this; for trying it here). |
