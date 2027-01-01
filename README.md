# Budget Tracker

A personal budget tracker that runs on your own computer. A local SQLite
database is the source of truth, and Google Sheets is an optional mirror you can
edit too. An Android app shows the same dashboard on your phone.

[Try the demo](https://sagnik-das-03.github.io/budget-tracker/demo/) in your browser, with made-up data, or
[watch a one-minute tour](https://sagnik-das-03.github.io/budget-tracker/demo.webm).

- **Never loses data**: every write lands in SQLite first; Sheets sync retries.
- **Never depends on row numbers**: each transaction has a permanent
  `TXN-YYYY-NNNNNN` ID, and sync finds rows by it.
- **Conflicts are shown, never silently overwritten**: you pick "Keep app" or
  "Keep Sheets".
- **One process, one port**: FastAPI serves the API and the built React app at
  `http://127.0.0.1:8000`.

| | |
|---|---|
| [Install it](#install-it) | [Everyday use](#everyday-use) |
| [The phone app](docs/phone.md) | [Connecting Google Sheets](backend/docs/service_account_setup.md) |
| [Design notes and limits](docs/design.md) | [For developers](#for-developers) |
| [The command line](docs/cli.md) | [Google sign-in](docs/plans/google-sign-in.md) |
| [How the numbers are worked out](docs/formulas.md) | [Settings in .env](docs/settings.md) |
| [Every API endpoint](docs/api.md) | |

## Screenshots

Made-up data from the demo account (taken with `scripts/screenshots.py`).

![The Dashboard: what is left this month, the month-end forecast and what needs attention](docs/screenshots/dashboard.png)

| Transactions | Recurring |
|---|---|
| ![Transactions with filters and totals](docs/screenshots/transactions.png) | ![Bills, savings and income that repeat](docs/screenshots/recurring.png) |

| Dark mode | On a phone |
|---|---|
| ![The Dashboard in dark mode](docs/screenshots/dashboard-dark.png) | <img src="docs/screenshots/phone-dashboard.png" width="190" alt="The Dashboard on a phone"> <img src="docs/screenshots/phone-transactions.png" width="190" alt="Transactions on a phone, with the amount in view"> |

## Features

**The Dashboard**
- What is left this month after savings, where the income went, and what needs
  attention: budgets, bills not paid yet.
- Envelopes: each category's goal is a percent of your monthly budget (the
  median income of the last 6 full months), so goals follow your income, or a
  fixed amount (rent, a SIP) that stays the same. All goals together stay
  within the monthly budget. Each shows what's left and what's safe to spend
  a day, and all of them together show one net, overspending taken off
  ("₹3,100 under" or "₹1,250 over"); what was left unspent is
  tracked month by month. A chart shows where each month's income went:
  spending, savings, investments and what was left, as amounts, as each part's
  share of income, as a trend line per part, or as a table with averages.
  *Envelope sets* fill in every goal at once: from what you actually spend
  (your usual month of the last 6), from another profile of your account, or
  from a set you saved. You see the goals before they replace yours.
- A forecast for the end of the month, with how close it usually is.
- Yearly payments (insurance, a subscription paid once a year) as a fund: found
  in your payments or added by you, with what to set aside each month so the
  money is there when it's due.
- Save-up targets on the Dashboard (a laptop by June): what to put aside each
  month until then, and how far along you should be by now.
- Unusual spending in *Needs attention*: "Blinkit cost ₹2,687 on December 21,
  about 4× its usual ₹678" ([how](docs/design.md#unusual-spending)).
- Every day from green to red in a calendar that zooms from a year to a week.
- One table for the categories: spent, budget, change and what is usual. Or the
  same as a bar, pie, donut or sunburst chart.
- Why this month is different: "₹8,000 less spent than in the same days of last
  month, mostly Shopping, Transport and Food-Order", each name opening its rows.
- Income and savings rate by month, zooming out to three years or all of them.
- Account balances, once you type in what the bank shows: now, at each month's
  end, and per profile on *All profiles* ([balances](docs/design.md#account-balances)).
- Merchants: where the money goes, by money or by visits, with the average and
  share. "UPI/4471/ZOMATO LTD" and "UPI/9921/ZOMATO LTD" count as one merchant.
- Your own figures as formulas, such as `income - savings - investment`, with
  suggestions that skip the ones you already have
  ([groups and KPIs](docs/design.md#category-groups--custom-kpis)).
- Every page shows a month, a quarter, a year, a financial year (April to
  March) or all time. One switch hides every amount, charts included.

**Transactions**
- Search by words in any order and by amount (`450`, `>500`, `500-1000`), filter,
  sort, save a view. Undo a delete or an edit from the note that follows it,
  or later from the Trash.
- Import bank statements: CSV, Excel, PDF, PhonePe statements and Indian Bank
  `.txt` files. Most banks' PDFs are read by their columns and checked against
  the balance column: one that doesn't add up is refused, never read wrong. The next statement from the same bank starts on the same account, with
  categories you picked before, even when the reference numbers differ. Rows
  already in the app are left unticked, and an import is kept in the profile
  while you review it, page by page.
- Compare any two periods.
- A tool in `tools.bat` blanks out names and numbers in a statement before you
  share it.
- One transaction can be split into parts with their own categories, and put
  back as one ([split transactions](docs/design.md#split-transactions)).
- Rename many at once: tick the rows and give them one name. It can be
  remembered, so rows added later with the old name (other numbers or dates
  in it are fine) get the new one too, typed in, imported or from the phone;
  Settings, Categories lists what is remembered.
- Bank descriptions are shown short, with the full text on hover or tap.

**Recurring**
- Bills, subscriptions, SIPs and salary are found by themselves, with price
  changes and what hasn't come yet. A calendar shows them on their days, this
  month and the next eleven, and the bills are ranked by what they cost a year.
- A payment that is due can be added in one tap.

**Profiles**
- Every profile is its own database, with its own Google Sheet, key and currency.
  One account can own several, and see them side by side without adding them up.
- Each profile has a colour that tints the app, and tags. A new profile can
  start with demo data. A deleted profile goes to a trash in Account settings
  and can be restored.
- Each browser tab keeps its own profile and its own login, and a profile can be
  opened in a new tab.
- Money moved between two of your profiles can be marked as a transfer: it shows
  as moved out of one and into the other, not as spending and income, with
  suggestions and the reason for each
  ([transfers](docs/design.md#transfers-between-profiles)).
- *All profiles* adds the profiles up (income, spent, kept, money moved between
  them, net worth) and lists what needs a look in any of them: payments due in
  a week or late, budgets used up, a failed sync, phone entries waiting, a
  profile with nothing new for 10 days
  ([how](docs/design.md#all-profiles-needs-attention)).
- The words that pick a category can be copied to another profile: only the
  words and category names go, never a transaction or an amount.

**Google Sheets sync** (optional)
- Two-way sync per profile, with report tabs: one for the current month, one per
  year for the months before it, and summaries. Conflicts are shown and you
  pick which side wins.
- It syncs soon after a change and every hour, and can be turned off per profile.
- Each account reaches Google with a service account key, or by signing in
  with Google, which makes the Sheets in your own Drive
  ([Google sign-in](docs/plans/google-sign-in.md)).
- **Sync and close** (*All profiles*) sends and fetches every profile's Sheet
  before the app stops, and says how each one went.

**Logins and safety**
- A password per account, optional **two-step login** with an authenticator
  app, and a list of where you're logged in to sign a device out.
- On Windows the Google keys are locked to your Windows login, so a copied data
  folder can't open them.
- Wi-Fi sharing, off by default, is one switch on the Admin page.
- `admin` only manages accounts and has no money data of its own. It can set a
  daily backup of the whole app to a drive like a USB stick, locked with a key
  only you hold if you want, and see how fast the app, the Sheets sync and the
  AI answered over the last week, and what failed, on this computer and on a
  linked phone. **Report a problem** there writes a GitHub issue with those
  failures, names hidden, for you to read and send.

**On your phone**
- An Android app hosts the same dashboard, view-only, for any device on your
  Wi-Fi ([phone guide](docs/phone.md)). Every page fits a phone's screen, in
  light or dark mode.
- Link it by scanning a QR code on the desktop; one desktop can link several
  phones. The link is encrypted with the Noise protocol, and a phone sees only
  the accounts linked to it.
- Note an expense, income or a transfer between two of your profiles with one
  line of quick add, a favourite, a home-screen widget, or one tap on a payment
  that is due. The words the desktop has learned go to the phone, so it guesses
  categories the same way. It counts once you accept it on the desktop.
- Ask the desktop to change a transaction's category, description, amount or
  date, or to delete it. Nothing changes until you say yes on the desktop.
- A morning reminder for bills due today or tomorrow.
- What you note reaches the desktop over the Wi-Fi, through a Sheet of its own
  when the two aren't on the same Wi-Fi, or as a sealed file sent any way you
  like (WhatsApp, mail, Bluetooth).
- The app is signed and updates itself from GitHub.

**AI that stays on your computer** (optional)
- Ask questions about your money, quick add, and categories filled in. Small
  local models, no cloud and no API key. The numbers are always computed by
  Python, never by the model, and it
  [learns from a 👎](docs/design.md#how-the-self-learning-feedback-loop-works).
- Each profile teaches it its own words. What it learned can be shared, and the
  models can be picked on the Admin page.

**On Windows**
- A setup file installs it with nothing else needed, and the app updates itself.
- It can start with Windows, hidden, and keeps running.
- A command line and a `tools.bat` menu for passwords, demo data, backups and
  more ([command line](docs/cli.md)).

## Install it

**On Windows 10 or 11, nothing else needed:** download
[BudgetTracker-Setup.exe](https://github.com/Sagnik-Das-03/budget-tracker/releases/latest/download/BudgetTracker-Setup.exe),
open it, type your name. [What to expect, updating and removing it](docs/install.md).

## Set it up from the code

For changing the app, or for the local AI. It needs Python 3.13 and Node.js.

1. Double-click `run.bat` (repo root). It builds the frontend (`npm install` +
   `npm run build`), creates a Python 3.13 virtual environment for the
   backend, installs dependencies, creates `backend/.env` from
   `backend/.env.example` (first run only), and opens
   http://127.0.0.1:8000 in your browser.
2. Type your name on the welcome screen. That makes your account and a first
   profile, *Personal*, and opens the Dashboard - no Google account needed yet.
   There is no password until you set one in Account settings, which also lists
   where you're logged in, so you can sign a browser or device out. There you can
   also turn on **two-step login**: after the password, a 6-digit code from an
   authenticator app on your phone (any app that scans TOTP QR codes), also asked
   before linking a phone. With it on, *Forgot password?* on the login screen of
   this computer sets a new password with a code; keep the recovery codes it
   shows for a lost phone. Admin has the same on its *Admin password* tab. More accounts are
   added on the `admin` profile ([why it's apart](docs/design.md#profiles-accounts-and-admin)).
3. When you're ready to turn on sync, follow [Connecting Google Sheets](backend/docs/service_account_setup.md)
   (about 5 minutes) to get a service account key, then upload it and set
   your spreadsheet ID from **Settings -> Google Sheets sync**, from inside
   your own profile (not `admin`, which has no Settings page). No restart or
   `.env` edit needed - it's saved straight into that profile. Or have admin
   make the account with **Sign in with Google** instead: you sign in once on
   Account settings and each profile gets a Sheet in your Drive
   ([Google sign-in](docs/plans/google-sign-in.md)).
4. **To open it on other devices** on your Wi-Fi (off by default): log in as
   `admin`, open **Admin -> Wi-Fi sharing**, switch it on and restart (the
   installed app has a **Restart now** button). They log in with their
   account, each into its own profile; the profile open on this computer stays
   as it is. An account needs a password of its own for this (not the setup
   one), and too many wrong tries make a device wait. The address to open,
   with a QR code for a phone, is on that Admin tab, and in the `run.bat`
   window once the app is ready.
5. **To have it always running**: double-click `tools.bat`, choose *1 Start with
   Windows* and then *on*.
   It then starts hidden whenever you log in to Windows, and starts again by
   itself if it ever stops. Why it stopped goes to
   `backend/data/logs/keeper-<day>.log`, and what the app prints to
   `app-<day>.log`, one file a day, kept for 30 days.
   When a new version lands on `master` in this folder (a release merged and
   pulled), it restarts the app on it by itself, half a minute later. It only
   follows `master`: with another branch checked out it keeps what runs.
   `run.bat` still works: it rebuilds the website and just opens the app.
   Choose *off* there to stop it and keep it stopped.
6. **To stop**: close the console window or press Ctrl+C in it. `run.bat`
   then asks whether to clear `backend/.venv` and `frontend/node_modules` to
   free disk space. Say no to keep the next start quick; say yes and it
   reinstalls both. `.env` and everything in `data/` are untouched either way.

### With Docker instead

```
docker compose up --build
```
`backend/.env` is optional (copy `backend/.env.example` to change settings).
Google keys are set in the app and kept, encrypted, with your data in
`backend/data/`, which stays when the container is removed. It answers on this
computer only; see the comment in `docker-compose.yml` to open it to your
Wi-Fi. The image builds and starts (checked 2026-12-28).

**For development**, one container that picks up what you save, with its own
data inside Docker (the `demo` account and made-up data, no Google settings;
never `backend/data/`):

```
py scripts/docker_dev.py up       build, start, print the address (passwords: in .env)
py scripts/docker_dev.py check    prove a saved file reaches the container
py scripts/docker_dev.py logs     follow what it prints
py scripts/docker_dev.py down     stop it (its data stays)
py scripts/docker_dev.py reset    stop it and throw its data away
```
Python changes restart the backend, page changes show in the browser at once.
`up` removes older images of the copy, so one stays.

## Everyday use

- **In the browser**: the pages are in the menu on the left, with the profile
  switcher at its bottom. Ask and Sync logs open from the top right and stay open
  while you change pages. Figures and cards on the Dashboard can be dragged into
  another order.
- **CLI** (needs `backend/.venv`, which `run.bat` creates - run these from a
  *second* terminal):
  ```
  cd budget-tracker/backend
  .venv\Scripts\activate
  python -m app.cli add-transaction -d "Coffee" -a 150 -t Expense -c Shopping
  python -m app.cli list --year 2026 --month 9
  python -m app.cli dashboard --range this_month
  python -m app.cli sync-now
  python -m app.cli category add "Pets" --color "#e87ba4"
  python -m app.cli category list
  ```
  All commands, password reset included: [the command line](docs/cli.md).
- **AI training**: open **AI training** and press **Start training**. Each round teaches the
  profile which words mean which category, so that searches, Ask and quick add know
  them at once. The admin can train any profile from the same page.
- **Demo data**: in `tools.bat`, choose *3 Fill demo profiles* to fill the `demo` account's profiles
  with made-up transactions up to today. It skips days that have some, and never
  touches other accounts.
- Categories, accounts, budgets and the savings goal are in **Settings**.
  Budget goals are typed as a percent of the monthly budget or as an amount
  (saved as its percent), or locked to a fixed amount that doesn't follow income
  (amounts until there are 3 months of history). Together they can't plan more
  than the monthly budget: a goal that would is refused with how much it can be,
  and the bar of goals by kind shows what is Unallocated. They can start from your history: your
  typical month of the last 6 full months for each category, rounded up (the median, a month without any counting
  as zero, for categories with spending in at least 4 of them).

## For developers

### How it fits together

```mermaid
flowchart LR
    subgraph Browser
        FE["React + Vite SPA<br/>route guards: RequireAdmin /<br/>RequireNonAdmin (App.tsx)"]
        LS[("localStorage<br/>namespaced by active username<br/>chart types, page sizes, widths, ...")]
    end

    subgraph Backend["FastAPI backend — one process, :8000"]
        API["REST/JSON API<br/>(app/api/*)"]
        CALC["dashboard/calculations.py<br/>every number shown anywhere"]
        LLMR["LLM router<br/>(app/llm)<br/>on-demand load + status<br/>knows the active username"]
        SYNC["sync engine + scheduler<br/>(app/sync)<br/>per-user spreadsheet + credentials cache"]
    end

    REG[("users_registry.yaml<br/>accounts, profiles → db file,<br/>password hashes")]
    DB[("SQLite<br/>ONE active user's file<br/>+ chat history + that user's<br/>own spreadsheet_id setting")]
    CREDS[("data/keys/credentials/&lt;username&gt;.enc<br/>per-profile service account key, encrypted<br/>(or the account's Google sign-in)")]
    SHEETS[("Google Sheets<br/>THAT user's own spreadsheet<br/>human-editable mirror")]
    MODELS[["Local models<br/>.litertlm files picked on the Admin page<br/>via LiteRT-LM"]]

    FE <-->|HTTP JSON| API
    FE <-.->|read/write, key namespaced| LS
    API --> CALC
    API -->|"1. extract query (JSON)<br/>2. Python computes exact answer<br/>3. phrase in words"| LLMR
    API <--> DB
    API -.->|"create/delete user (admin-gated)<br/>switch active user"| REG
    REG -.->|"resolves at startup / on switch<br/>old engine disposed after new is live"| DB
    CALC --> DB
    LLMR --> MODELS
    SYNC -.->|"reload_for_active_user on switch"| DB
    SYNC -.->|"that profile's own key"| CREDS
    SYNC <-->|two-way, ID-based| SHEETS
    SYNC <--> DB
```

The app has a full, interactive guide: log in as `admin` and open **Docs**. It
shows the code as a map, which files to open for common changes, every flow step
by step, and the database. Its schema and row counts are read live from your own
files, so they are always current; that is why the tables aren't listed here.

### Project layout

```
budget-tracker/
  run.bat              starts everything: builds the frontend, runs the backend
  tools.bat            a menu for everything else, each item one script below
  scripts/
    autostart.bat      starts the app hidden with Windows and keeps it running
    sync_now.bat       one sync from the command line
    load_demo.bat      fills the demo account's profiles
    install_phone.bat  builds the signed phone app and installs it over USB
    release.py         a new version: checks, tags master, builds and checks the phone app, publishes
    release_phone.bat  attaches the signed phone app to a tag's GitHub release
    release_windows.bat  has GitHub make the setup file and attach it to a tag's release
    docker_dev.py      a development copy in Docker with the demo account (see above)
    screenshots.py     the README's pictures, from a throwaway copy with made-up data
    phone_test.py      the test phone app, for trying the phone without a real account
    build_site.py      the website and its demo (site/, published by GitHub Pages)
  backend/
    app/
      main.py          puts the app together; start here (cli.py: the same from a command line)
      core/            settings from .env, what desktop and phone show, opening the database
      models/          the database's tables, one file per subject
      schemas/         what the API takes and returns
      api/             the JSON API, the only thing the frontend talks to
      repositories/    reading and saving transactions, categories, budgets, ...
      dashboard/       every number shown anywhere: figures, forecast, recurring, KPIs
      money/           amounts and currencies
      security/        logins, profiles and their database files, encrypted keys
      sync/, sheets/   two-way sync and the report tabs; all calls to Google
      imports/         bank files, a profile's backup, demo data
      llm/             the local AI, rules first
      phone_link/      linking a phone, and the transactions queued on it
    data/              your databases, accounts and encrypted keys (never committed)
    tests/
  frontend/src/        pages/, components/, lib/ (React, TypeScript, Tailwind)
  android/             the phone app: hosts the same backend and frontend, view-only
  installer/           the Windows setup file (Inno Setup) and its test on a clean Windows
  site/                the website: landing page, privacy and terms
  docs/                phone guide, design notes, command line, plans/ for the bigger features
```

### Working on the frontend

With the backend running, in a second terminal:
```
cd budget-tracker/frontend
npm run dev
```
It has its own port (usually 5173), shows changes at once and passes `/api/*` on
to the backend. `run.bat` doesn't use it: that serves the built app.

### Tests

```
cd backend
pip install -r requirements-dev.txt
pip install --no-deps -r requirements-nodeps.txt
python -m pytest
```
They use temporary databases and a fake Google Sheets: no network, no keys.
`python -m pytest e2e -n0` clicks through the app in Chrome (build the website
first), on a throwaway copy with made-up data in the demo account.
They run in parallel, one per CPU (`backend/pytest.ini`); add `-n0` to run them
one after another. Lint: `ruff check backend/app backend/tests backend/scripts scripts installer`
from the repo folder (what it checks: `ruff.toml`). CI uses the same versions.

### Docs that follow the code

The docs are checked by the backend tests, so a change that leaves them stale
fails in its own pull request:

- `docs/formulas.md`, `docs/api.md` and `docs/settings.md` are written from the
  code (`backend/scripts/formulas_doc.py`, `reference_doc.py`). The tests write
  them again and fail when they changed: commit the new files.
- Every file, `.env` setting, endpoint (`POST /api/...`) and `module.function()`
  named in the README, `docs/` and the code explorer must still exist, and the
  layout above must list every folder of `backend/app`
  (`tests/test_docs_match_code.py`). No AI model is named anywhere.
- New endpoints need a docstring: it is their line in `docs/api.md`.
- The code explorer's figures and file tree are counted from the code when the
  website is built (`frontend/vite.config.ts`), and live in the running app.

### Comparing local AI models

`backend/scripts/bench_llm.py` ranks the models added on the Admin page on a small
hand-labeled test set. It needs the model files, takes a while, and never touches
your data. Stop the app first, so that no model is in memory twice.
```
cd backend
.venv\Scripts\activate
python -m scripts.bench_llm        # or: --tasks categorize, --models <key>,<key>
```

`python -m scripts.grade_search` grades Ask AI on the Transactions page the same way:
sentences with the filters they should become, on made-up transactions.

### Python version

`run.bat` uses Python 3.13 (`py -3.13`) in its own environment, whatever else is
installed.

## Licence

Copyright (C) 2026 Sagnik Das

GNU General Public License v3.0 or later: see [LICENSE](LICENSE). Anyone may
use, change and share the code; a copy that is handed out, changed or not,
comes with its source under the same licence. The code only: your data and
Google Sheets are never in this repo. Versions up to v1.70 were released
under MIT and stay so for whoever has them.
