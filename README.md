# Budget Tracker

A long-term, extensible budget tracker with two-way Google Sheets sync. A local
SQLite database is the source of truth; Google Sheets is a synchronized,
human-editable mirror. See `../plans` (or ask Claude) for the full design
rationale - the short version:

- **Never loses data**: every write lands in SQLite first; Sheets sync is best-effort
  and retries with backoff.
- **Never depends on row numbers**: every transaction has a permanent `TXN-YYYY-NNNNNN`
  ID; sync always locates rows by scanning for that ID.
- **Works for any year, indefinitely**: months/weeks/years are derived from
  transaction dates, nothing is hard-coded to 2026.
- **Conflicts are surfaced, never silently overwritten**: the Conflicts page lets
  you pick "Keep App" or "Keep Sheets" per transaction.
- **Backend and frontend are separate**: `backend/` is a FastAPI JSON API
  (Python); `frontend/` is a React + Vite + TypeScript single-page app. FastAPI
  serves the frontend's built output directly, so it's still one process, one
  port (`http://127.0.0.1:8000`) day to day.

## Features

- **Two-way Google Sheets sync**, per user (see below) - your own spreadsheet
  stays a human-editable mirror of the SQLite source of truth, conflicts
  surfaced rather than silently overwritten.
- **Multi-user, fully isolated**: every profile is its own SQLite file, its
  own optional password, its own Sheets spreadsheet + credentials, and now its
  own remembered UI state (chart types, page sizes, drawer widths, KPI
  order) - switching profiles always shows that profile's own views, never
  whatever the previous one left on screen. See "Multi-user & admin" below.
- **A dedicated `admin` profile** for user management only - create, delete
  (with a real confirmation dialog), and see disk usage/transaction counts for
  every profile. It has no financial data of its own and its nav is
  restricted to the Admin page and the Docs, enforced by route guards, not
  just a hidden link.
- **"Ask your budget"**, a local-LLM chat that answers questions against your
  real transactions - never lets the model do arithmetic (Python computes the
  exact number, the model only phrases it), shows the actual matching rows it
  computed from, and knows which profile is asking. It also **learns from
  👎 feedback** within a session/profile: see "How the self-learning feedback
  loop works" below.
- **AI autocomplete/categorization** while entering transactions, and an
  AI-generated Dashboard insight/anomaly summary - all via small local models
  (Qwen3 via LiteRT-LM), no cloud calls, no API key required for these.
- **Category groups and custom KPIs**: every category belongs to a group
  (Expenses, Savings, Investments, plus EMI, Insurance and any you add in
  Settings), each group shows on the Dashboard by itself, and you can define your
  own figures as formulas such as `income - savings - investment`. See
  "Category groups & custom KPIs" below.
- **A currency per profile** (₹ unless you change it): Settings → Currency picks
  the symbol and digit grouping. Amounts are never converted, and All profiles
  shows each profile in its own. The Sheets report tabs and the phone
  follow with their next sync.
- **One look at the month**: the top card says what is left after savings and
  where the income went. Below it, what needs attention (budgets, bills not
  paid yet), then every other figure in one compact block.
- **Month-end forecast**: the Dashboard says where this month is heading - spent
  so far, bills still to come, everyday spending for the days left - and which
  budgets won't hold. It makes the same forecast for past months to say how
  close it usually is. No AI, only arithmetic (`app/dashboard/forecast.py`).
- **Recurring payments found by themselves**: bills, subscriptions, SIPs and
  salary, with their monthly and yearly cost, price changes and what hasn't
  come yet this month (`app/dashboard/recurring.py`).
- **Spending by day, green to red**: a calendar on the Dashboard and above the
  transactions list that zooms between a year, a month and a week. A day is
  compared with a usual one of your own, without the monthly bills
  (`app/dashboard/days.py`). Pressing a day shows its transactions. Below it are
  the highest and lowest day with everything counted, the highest without
  monthly bills, and how many had no spending.
- **One table for the categories**: spent, budget, change and what is usual, side
  by side, or the same as a bar, pie, donut or sunburst chart. Pressing a
  category shows its largest transactions.
- **Income and savings rate over the years**: opens on the last twelve months and
  zooms out to three years or all of them. Pressing a year opens its months,
  pressing a month its transactions.
- **Search that finds more**: words in any order, in the description, notes,
  category and account, and amounts (`450`, `>500`, `500-1000`).
- **Your whole account at once**: the All profiles page puts every profile
  an account owns side by side, with its figures and trend, and syncs them all
  with one button. Nothing is added together.
- **On your phone too**: an Android app hosts the same dashboard, view-only,
  for any device on your Wi-Fi, from this same codebase. Transactions queued
  there go to the desktop when you send them, and count once you accept them. See "Viewing your
  dashboard from your phone" below.
- **Runs entirely locally**: one process, one port, a local SQLite file as the
  source of truth. Google Sheets and the local LLM are both optional add-ons,
  not requirements to use the app.

## Architecture

An interactive guide ships with the app, for the admin profile only — open **Docs** in the sidebar while admin is active, or go to `/docs/index.html` on the running server. It's one page, [`frontend/public/docs/index.html`](frontend/public/docs/index.html), which Vite copies into every build, with a tab bar on top (each tab is linkable, e.g. `/docs/index.html#flows`):

- **Codebase:** *Repo map* (a clickable folder tree linked to a module diagram), *I want to…* (which files to open, in order, for common changes), *Feature lines* and *Rules*.
- **Data flow:** *Journey* (one transaction through write, sync and back to the UI), *Merge rules*, *Sync cycle*, *Flows* (every other flow step by step) and *Where state lives*.
- **Database:** *Accounts & profiles* draws the registry → Account → profile → database file → data → Google Sheet chain, readable top to bottom or bottom to top, from `GET /api/docs/registry`. *Profile live schema* reads any profile's database through `GET /api/schema` ([`backend/app/api/schema.py`](backend/app/api/schema.py)) and draws the tables as a graph. It shows row counts, keys and links, and flags anything the file and the code disagree on: a foreign key declared in code but missing from an older file, or a leftover column the code no longer uses.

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
    CREDS[("data/credentials/&lt;username&gt;.enc<br/>per-user service account key, encrypted<br/>(optional - falls back to .env)")]
    SHEETS[("Google Sheets<br/>THAT user's own spreadsheet<br/>human-editable mirror")]
    MODELS[["Local models<br/>Qwen3 0.6B / 4B-int4<br/>via LiteRT-LM"]]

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
    SYNC -.->|"falls back to shared .env key<br/>if this user has none"| CREDS
    SYNC <-->|two-way, ID-based| SHEETS
    SYNC <--> DB
```

Every write lands in SQLite first, through the API; the sync engine runs on a
background schedule (and on-demand via "Sync Now") to reconcile SQLite with
Sheets in both directions. The LLM router loads each local model once and
routes each AI feature (autocomplete, categorize, quick-add, the Dashboard's
AI-generated explanation, anomaly detection's summary, "ask your budget") to
whichever model is configured for it - a small model for per-keystroke tasks,
a larger one for anything that can afford to be slower. A model loads lazily
on first use unless it's in the small eagerly-loaded set (autocomplete/
categorize, warmed at startup); the Ask page instead calls `/api/llm/
model_status` and `/api/llm/warmup` itself the moment it opens, so it can show
an explicit "loading the model" state up front rather than the first real
question silently taking up to a minute.

"Ask your budget" never lets the model do arithmetic: a grammar-constrained
JSON call turns the question into a structured query (categories, an optional
keyword search against transaction descriptions, a date range, and an
aggregation - sum/count/avg/or a category breakdown), Python computes the
exact answer against `Transaction` directly, and only then does a second,
short LLM call phrase that already-computed number into a sentence. Each
question and its answer are saved as a `ChatMessage` under a `ChatThread` (the
Ask page's tabs), so history survives a reload; a thread also includes its
last few exchanges in the next question's prompt, so follow-ups like "what
about last month?" resolve correctly. Every answer also ships the actual
matching `Transaction` rows it computed from ("N matching transactions found"
in the UI) and a heuristic confidence label, so you can check the real
evidence instead of only trusting the sentence.

### How the "self-learning" feedback loop works

This is real feedback-driven behavior change, but it is **not** model
fine-tuning - retraining even a small quantized local model on a personal
machine isn't practical, and framing it as such would be misleading. What it
actually is: a small, inspectable, growing memory of confirmed mistakes that
gets fed back into future prompts.

1. Every answer has a 👍/👎. A 👎 can include a short note (e.g. "should have
   excluded transfers").
2. That feedback is saved on the `ChatMessage` itself (`feedback`,
   `feedback_note`), along with the exact structured query that was extracted
   for it (`query_json`) - so a correction has something concrete to point at,
   not just free text.
3. Every 👎 also creates an `AskCorrection` row (the question, what was
   extracted, and the note if one was given) - even a bare 👎 with no note,
   since that's still a real signal that this question got a wrong answer.
4. On the next few questions, the extraction prompt includes recent
   corrections **that have a note** verbatim, under a "known past mistakes -
   do not repeat these" heading - a note-less correction has nothing
   actionable to say, so it's skipped here even though the row exists.
5. The confidence heuristic shown under each answer checks (via word overlap,
   no embeddings) whether the current question closely resembles ANY past
   correction - noted or not - and marks it "low" if so: "we've been burned
   on something like this before" is worth flagging even without knowing
   exactly what went wrong.

This is deliberately bounded and disposable, not a growing liability: corrections
are plain rows in `ask_corrections`, only the most recent few are ever injected
into a prompt (old ones age out of relevance on their own rather than needing
active pruning), and deleting a chat thread or clearing corrections never
touches your actual transaction data.

## Multi-user & admin

Each **profile** (what used to simply be called a "user") is a **completely
separate SQLite file**, not rows scoped by a `user_id` - the strongest
possible isolation, at the cost of a profile only ever being able to see its
own data (by design; there's no cross-profile anything). Sitting above that,
an **Account** is a real login - separate from any one profile's own
(now-legacy) password - that can own several profiles at once, letting you
log in once and switch freely between all of them with no further password
prompt. `admin` is neither an Account nor owned by one; it's a separate,
flat superuser role, and the *only* one that manages Accounts themselves.

- **`app/user_registry.py`** is a small YAML file (`data/users_registry.yaml`)
  with three things: the list of **tenants** (`username → db file`, plus an
  optional `account` field linking it to its owning Account), the list of
  **accounts** (a login name + hashed password, and an optional `deleted_at`
  for a soft-deleted one - see below), and which tenant is currently active.
  It has to be a plain file, not a database table, because it's what decides
  *which* database file this process even opens - it exists a layer below
  `app/db.py`.
- **Switching profiles rebinds the process's live engine**, in place, via
  `switch_active_db()`. Every repository and API route reaches the database
  only through `get_session()`/`session_scope()`, which look up the current
  `engine`/`SessionLocal` by name at call time rather than holding their own
  reference captured at import time - so a switch takes effect immediately
  everywhere (the sync scheduler, LLM chat, everything) with no other code
  needing to know it happened. The *previous* engine is disposed only after
  the new one is confirmed live, specifically because a lingering pooled
  connection left on the old SQLite file blocks deleting that file on Windows.
- **A brand new install starts on `admin`, alone, with nothing configured -
  not even Sheets.** The first time `users_registry.yaml` doesn't exist yet
  (`UserRegistry.ensure_admin_exists()`), it's created with exactly one
  tenant, `admin`, active, and no Accounts at all - `admin` itself never
  gains transactions of its own. From there: `admin` creates your first
  Account (no password yet, same "set one later" convention as everywhere
  else), then logging into that Account from `/login` and adding a profile
  from Settings is what calls `create_empty_db()` and registers your first
  real financial profile.
- **Creating a profile never touches the active session.** `create_empty_db()`
  and `session_for()` open a throwaway engine bound to the *new* file,
  seed it (default categories/account, optionally `demo_data.py`'s synthetic
  year of transactions), and dispose that engine when done - the
  currently-active profile's own connection is untouched throughout.
- **A profile that belongs to an Account has no password of its own at
  all** - its owning Account's login is what gates switching into it (see
  `activate_user` in `app/api/users.py`), and `set_tenant_account()` clears
  any existing `password_hash` the moment a tenant is assigned to an
  Account. `admin` (the one tenant with no Account) keeps the old
  per-profile scheme: salted PBKDF2-HMAC-SHA256 (`app/user_registry.py`,
  stdlib `hashlib` only), open-by-default until a password is deliberately
  set, for the same backward-compatible reason as always.
- **Account sessions are a signed, httpOnly cookie** (`app/account_session.py`),
  not a bare name (the Android host signs its per-browser profile cookie the
  same way) - dropping per-tenant passwords makes the Account
  login the *only* thing standing between a request and every profile it
  owns, so the token itself has to be unforgeable: HMAC-signed with a secret
  generated once into `data/.account_session_secret` and never checked in.
- **Deleting an Account is a soft delete first.** It hides the Account
  (login, the nav switcher, every listing) but touches no profile's data at
  all - fully recoverable from Admin's Trash. Permanently deleting (which
  does delete every profile's `.db` file) is a separate, deliberate second
  step that only works on an Account already in the trash, the same
  two-step shape as a transaction's own Trash.
- **Creating, renaming, or (soft-)deleting an Account is gated by the
  `admin` account's own password** - `_require_admin()` in
  `app/api/users.py` checks it directly, so you don't have to switch into
  "admin" just to manage one. Also open (no check) until `admin` has
  actually set a password, for the same backward-compatible reason as
  above. Adding or renaming a *profile* under an Account, by contrast, is
  entirely that Account's own job once logged in (Settings → "My
  profiles") - not an admin action at all.
- **Google Sheets sync is per-profile on both axes - spreadsheet AND
  credentials - even across profiles under the same Account.** (`app/
  sync/scheduler.py`). Each profile has its own `spreadsheet_id` and,
  optionally, its own uploaded service account key
  (`data/credentials/<username>.enc`, validated as a real service-account
  JSON - `type`, `client_email`, `private_key` - then saved encrypted); a
  profile with no key of its own falls back to the shared default in `.env`
  (`GOOGLE_SERVICE_ACCOUNT_KEY_PATH`). Both are cached in memory and reloaded
  by `reload_for_active_user()` on every switch - this exists because of a
  real near-incident: before this fix, switching to a demo profile inherited
  the previous profile's cached spreadsheet id, which would have pushed the
  demo profile's synthetic transactions into the real Google Sheet on the
  next sync tick. `GOOGLE_SPREADSHEET_ID` in `.env` is now only ever
  consulted once, to migrate the original setup's spreadsheet into that same
  profile's own setting - never applied to any other/new profile.
- **The Admin page** (`/admin` - while signed in as `admin`, the only nav items
  are this and Docs, since that tenant is never a financial one) shows every
  Account and its profiles as a tree (with live disk usage - `GET
  /api/users/stats`, opens a throwaway session per profile, same pattern as
  creation), lets you create/rename/soft-delete an Account, and has a Trash
  section for restoring or permanently deleting one. It does *not* expose
  per-profile rename/delete/password actions directly - those moved to
  Settings, scoped to whichever Account you're actually logged into.
- **Admin's restriction is enforced by route guards, not just a hidden nav
  link.** `RequireNonAdmin`/`RequireAdmin` (`frontend/src/App.tsx`) wrap every
  route: typing/pasting `/settings` (or any other page) while `admin` is
  active redirects straight back to `/admin` instead of rendering it - this
  matters because Settings includes the Google Sheets card, which is
  meaningless for a tenant with no transactions or spreadsheet of its own.
  The same guard redirects any *non*-admin profile away from `/admin` too.
- **Every fresh browser session lands on `/login` first**, regardless of
  whatever profile was last active server-side - pick an Account (or
  `admin`) there, log in once, and you're taken straight to whichever of
  that Account's own profiles was last active (or the first one), not a
  picker screen. `lib/loginGate.ts`'s sessionStorage flag is what decides
  "fresh session" - it survives a reload within the same tab but clears the
  moment the tab/window closes, so a quick refresh mid-session doesn't
  re-prompt but a restart does.
- **UI view state (chart types, page sizes, drawer widths, KPI tile order,
  the transactions edit-lock) resets to each profile's own values on
  switch**, not the previous profile's. `useLocalStorage`
  (`frontend/src/lib/useLocalStorage.ts`) namespaces every key by the
  currently active username under the hood, so every existing call site got
  this for free with no per-component changes - switching profiles changes
  the namespace, which re-reads (or defaults) that profile's own value
  instead of showing whatever the last-active profile had on screen.
  (Dark/light theme is deliberately the one exception left un-namespaced -
  that's a per-browser preference, not a "view" of a specific profile's data.)

## Category groups & custom KPIs

**Groups.** Every category belongs to exactly one group, and the group decides
which Dashboard bucket the category's money counts toward. Three groups are
built in and can't be deleted: **Expenses** (real spending), **Savings** and
**Investments** (both "still yours", so left out of Expenses and counted in
Net Savings). **EMI** and **Insurance** are created once as starter groups,
counting as spending; rename, recolour or delete them like any group you add.
Manage groups in **Settings → Category groups**, and move a category between
groups with the picker next to it in **Settings → Categories**; every past
transaction in that category moves with it, so nothing needs recategorizing.
To track a new kind of investment (FD, RD, PPF…), add it as a category and put
it in Investments.

- A group that **counts as spending** is included in Expenses *and* gets its
  own Dashboard figure; one that doesn't is set-aside money, excluded from
  Expenses and listed under *Saved and invested* in the top card.
- Each group has a **key** (`savings`, `investment`, `emi`, …) - its name in
  KPI formulas. The key is fixed when the group is created, so renaming a
  group never breaks a formula.

**Custom KPIs.** **Settings → Custom KPIs** turns a formula into a Dashboard
tile, worked out for whatever period the Dashboard shows. A formula may use
numbers, `+ - * /`, brackets, and these names: `income`, `expenses` (every
spending group), `net` (income − expenses) and every group key. Show it as a
money amount, as a % of income (an amount, divided by income for you) or as a %
(a formula that is a share already, such as `savings / expenses`). While you
build it, the editor shows what it gives for this month and last month; click
any part of the formula to change it, or start from a ready-made KPI. **Remaining** (`income - savings - investment`)
is created once as a starter and is yours to edit or delete.

Formulas are parsed with Python's `ast` module and walked by hand
(`app/kpi_formula.py`) - never `eval()`'d - so only arithmetic on known names
is possible. A formula that fails for one period (e.g. divides by a zero
total) shows its reason on the tile instead of breaking the others.

Groups and KPIs travel everywhere categories do: export/import bundles, the
Sheets **Config** tab, and the phone, which rebuilds both from that tab.

| Where | What it does |
|---|---|
| `backend/app/models.py` | `CategoryGroup`, `KpiDefinition`, `Category.group_id` |
| `backend/app/repositories/category_groups.py` | built-in and starter groups, keys, moving categories |
| `backend/app/repositories/kpis.py` | KPI storage and the starter Remaining KPI |
| `backend/app/kpi_formula.py` | the safe formula parser |
| `backend/app/dashboard/calculations.py` | `totals()` per group, `kpi_variables()` |
| `backend/app/api/category_groups.py`, `api/kpis.py` | the routes, including `/api/kpis/values` |
| `frontend/src/components/CategoryGroupsCard.tsx`, `CustomKpisCard.tsx` | the two Settings sections |

## Data model

```mermaid
erDiagram
    CATEGORY {
        int id PK
        string name UK
        string color_hex
        bool counts_as_expense "copy of its group's flag - kept in step"
        bool is_essential "fixed obligation vs flexible - editable in Settings"
        int group_id FK "which money bucket it counts toward"
        bool is_active
    }
    CATEGORY_GROUP {
        int id PK
        string key UK "formula name, e.g. investment, emi - never changes"
        string name "display name - editable"
        string color_hex
        bool counts_as_expense "true = spending, false = set aside"
        bool built_in "expense, savings, investment"
    }
    KPI_DEFINITION {
        int id PK
        string name
        string formula "e.g. income - savings - investment"
        string format "money, pct_of_income or percent"
        string description
    }
    ACCOUNT {
        int id PK
        string name UK
        string account_type
        bool is_active
    }
    TRANSACTION {
        string transaction_id UK "TXN-YYYY-NNNNNN, permanent"
        date date
        string description
        float amount
        enum transaction_type "Income or Expense"
        string period_key "derived from date, e.g. 2026-09"
        string content_hash "for change/conflict detection"
        enum sync_status "pending, synced, conflict, error"
        datetime deleted_at "soft delete - trash"
    }
    BUDGET {
        int id PK
        float goal_amount
        string period_key "null = recurring monthly default"
    }
    SAVINGS_GOAL {
        int id PK
        float goal_amount
        string period_key "null = recurring monthly default"
    }
    MONTHLY_PERIOD {
        string period_key PK "2026-09"
        string label "September 2026"
        int sheet_gid "linked Sheets tab, if synced"
    }
    APP_SETTING {
        string key PK
        string value
    }
    SYNC_META {
        string spreadsheet_id
        string sheet_name
        int last_row_count
    }
    SYNC_LOG {
        datetime timestamp
        enum level
        string message
    }
    CHAT_THREAD {
        int id PK
        string title "auto-set from the first question in it"
        datetime updated_at
    }
    CHAT_MESSAGE {
        int id PK
        int thread_id FK
        string question
        string answer
        float duration_sec "nullable"
        string query_json "the extracted structured query, nullable"
        string feedback "up / down / null"
        string feedback_note "nullable, from a thumbs-down"
        datetime created_at
    }
    ASK_CORRECTION {
        int id PK
        string question
        string wrong_query_json "nullable"
        string note "fed into future extraction prompts"
        datetime created_at
    }
    SAVED_VIEW {
        int id PK
        string name
        string filters "JSON-encoded Transactions-page filters"
        int sheet_gid "linked report tab, if synced - nullable"
        datetime created_at
    }

    CATEGORY_GROUP ||--o{ CATEGORY : groups
    CATEGORY ||--o{ TRANSACTION : categorizes
    ACCOUNT  ||--o{ TRANSACTION : holds
    CATEGORY ||--o{ BUDGET : "has a goal in"
    TRANSACTION }o..o{ MONTHLY_PERIOD : "period_key match (not a real FK)"
    SAVINGS_GOAL }o..o{ MONTHLY_PERIOD : "period_key match (not a real FK)"
    CHAT_THREAD ||--o{ CHAT_MESSAGE : contains
```

`Transaction` is the only table most features touch - `category_id`/`account_id`
are real foreign keys, but `period_key` (also on `Budget` and `SavingsGoal`) is
just a derived string (`YYYY-MM`) compared by value, not a foreign key -
`MonthlyPeriod` exists purely to remember which Sheets tab (`sheet_gid`) backs
each period, not to constrain anything. `SyncMeta`/`SyncLog` track the sync
engine's own state and aren't referenced by anything else. `dashboard/
calculations.py` (the single source of truth for every number shown anywhere)
reads `Transaction` joined to `Category`/`Account` directly - it never goes
through the API layer. `ChatThread`/`ChatMessage` back the Ask page's tabs and
history - they're independent of `Transaction` (Ask computes its answers by
querying `Transaction` fresh each time, not from anything stored on a message)
and aren't read by `dashboard/calculations.py` or the Sheets sync at all.
`SavedView.filters` has no real foreign key to `Category`/`Account` either -
it's a JSON blob of whatever the Transactions page's own filter shape is
(category/account ids, search, type), matched by name (not id) wherever it
travels outside this one database - into the Config tab for the read-only
Android host, and into a tenant's export/import bundle - since neither of
those has any way to resolve a ROW id from a different tenant's database.
`AskCorrection` has no foreign key to the `ChatMessage` it came from - it's a
standalone table of "lessons learned" that future questions' extraction
prompts read from directly (see "How the self-learning feedback loop works"
above), not a record tied to one specific past conversation.

## First-time setup

1. Double-click `run.bat` (repo root). It builds the frontend (`npm install` +
   `npm run build`), creates a Python 3.13 virtual environment for the
   backend, installs dependencies, creates `backend/.env` from
   `backend/.env.example` (first run only), and opens
   http://127.0.0.1:8000 in your browser.
2. A brand new install lands you on the `admin` profile - no financial data,
   no nav besides Admin and Docs, by design (see "Multi-user & admin").
   Create an Account there, log out, then log in to that Account (leave the
   password empty; you can set one in Settings) and name your first profile. Dashboard
   and Transactions work immediately from there - no Google account needed yet.
3. When you're ready to turn on sync, follow `backend/docs/service_account_setup.md`
   (about 5 minutes) to get a service account key, then upload it and set
   your spreadsheet ID from **Settings -> Google Sheets sync**, from inside
   your own profile (not `admin`, which has no Settings page). No restart or
   `.env` edit needed - it's saved straight into that profile.
4. **To stop**: close the console window or press Ctrl+C in it. `run.bat`
   then asks whether to clear `backend/.venv` and `frontend/node_modules` to
   free disk space. Say no to keep the next start quick; say yes and it
   reinstalls both. `.env` and everything in `data/` are untouched either way.

## Running with Docker (alternative to `run.bat`)

```
docker compose up --build
```
This builds the frontend and backend into one image (`Dockerfile`, multi-stage:
Node builds the React app, Python serves it) and starts it at
`http://127.0.0.1:8000`. Requires `backend/.env` to already exist (copy from
`backend/.env.example` if you haven't run `run.bat` at least once) and your
service account key at `../credentials.json` relative to this repo - adjust
the source path in `docker-compose.yml`'s `volumes:` section if yours lives
elsewhere. `GOOGLE_SERVICE_ACCOUNT_KEY_PATH` from `backend/.env` is
automatically overridden to the in-container mount path, since the Windows
host path in `.env` wouldn't resolve inside the container.

`backend/data/` is bind-mounted so the SQLite database survives
`docker compose down` / rebuilds. Stop with `docker compose down`; add `-v`
only if you also want to discard the data volume (you don't, normally -
`backend/data` is a bind mount to your own filesystem, not a Docker volume,
so your data is already safe on disk either way).

**Note**: I wrote and validated this compose file's config (`docker compose
config` resolves correctly - env vars merge, volume paths resolve to the
right absolute paths) but couldn't actually build or run the image, since
Docker Desktop's engine wasn't running in this environment. Run `docker
compose up --build` yourself to confirm the image actually builds and starts
cleanly before relying on it.

## Project layout

```
budget_tracker/
  run.bat                the one entry point - builds frontend, starts backend
  backend/
    app/
      models.py, repositories/    the database and its access layer
      sheets/                      all Google Sheets API calls (only place that talks to Google)
      sync/                        two-way sync engine, background scheduler, report generation
                                    (the human-readable monthly/weekly/yearly/Dashboard sheet tabs)
      currency.py                  the currencies to choose from, and reading amounts written in them
      dashboard/calculations.py    every number shown anywhere comes from here
      api/                         the REST/JSON API - the only thing the frontend talks to
      auth.py                      optional HTTP Basic Auth (off unless configured) - global, not per-user
      user_registry.py             Accounts, profiles → db files, password hashes; see "Multi-user & admin"
      phone_link/                  transactions queued on the phone: linking, encryption, the queue, the desktop's inbox
      features.yaml                which features the desktop and the phone each show
      demo_data.py                  synthetic year of transactions for a "fill with demo data" user
      cli.py                       command-line interface
    scripts/seed_from_existing_xlsx.py   the one-time historical importer
    tests/                         pytest suite - fake Sheets adapter, in-memory SQLite
    docs/service_account_setup.md
    data/
      <random id>.db, ...                           one file per profile
      users_registry.yaml                          Accounts, profiles → db files, active profile, password hashes
      credentials/<profile>.enc                    each profile's Google key, encrypted
  frontend/
    src/
      pages/            Dashboard, Transactions, Recurring, Import, Compare, Conflicts, Trash, Settings, Admin, Login,
                        AccountView (All profiles), Phone (desktop), Queue (phone)
      components/       NavBar, TopRightDrawers (Ask/Logs), UserSwitcher, SyncStatus, chart cards, etc.
      lib/api.ts         typed fetch wrappers - one function per backend endpoint
    dist/                the built app FastAPI serves (generated, gitignored)
  android/                a separate Android Studio project (Chaquopy: embeds
                          CPython + a COPY of backend/app/, made by each build -
                          hosting the same backend read-only, over LAN) - see
                          "Viewing your dashboard from your phone" below
```

## Importing the historical data (already done once)

The five months of data from the old spreadsheet were imported via:
```
cd backend
python scripts/seed_from_existing_xlsx.py "../../Monthly Budget Sagnik Das.xlsx"
```
This only needs to run once - re-running it against the same file will create
duplicate transactions (it always assigns fresh IDs), so don't re-run it
unless you first clear that profile's data (Settings → Data management).

## Everyday use

- **Web UI**: Dashboard / Transactions / Recurring / Import / Compare / Conflicts / Trash /
  Settings in the left nav (Admin and Docs instead, while signed in as `admin`); Ask
  and Sync Logs are drawers reachable from the top-right corner on every page
  instead, not routed tabs - Ask in particular keeps running (and keeps its
  chat state) if you switch left-nav tabs mid-question, since it's mounted
  once outside the routed area, not per-page. The Dashboard's charts have a
  type switcher (bar/line/pie/donut/sunburst where it makes sense), the
  figures are drag-to-reorder, and clicking a category shows its transactions. The user switcher (bottom of the nav) is
  where you swap profiles or create a new one.
- **CLI** (needs `backend/.venv`, which `run.bat` creates - run these from a
  *second* terminal):
  ```
  cd budget_tracker/backend
  .venv\Scripts\activate
  python -m app.cli add-transaction -d "Coffee" -a 150 -t Expense -c Shopping
  python -m app.cli list --year 2026 --month 9
  python -m app.cli dashboard --range this_month
  python -m app.cli sync-now
  python -m app.cli category add "Pets" --color "#e87ba4"
  python -m app.cli category list
  ```
- Categories, accounts, per-category budgets, and the overall Net Savings goal
  are all editable from **Settings** (or the CLI/API) - the seeded defaults
  are just a starting point.
- **Frontend dev mode** (hot reload while editing `frontend/src/`): with the
  backend already running via `run.bat`, open a second terminal:
  ```
  cd budget_tracker/frontend
  npm run dev
  ```
  This serves the frontend on its own port (usually :5173) and proxies
  `/api/*` calls to the backend on :8000 (configured in `vite.config.ts`).
  Changes to `.tsx`/`.css` files show up instantly. This is separate from
  what `run.bat` runs day to day (`npm run build`, served by FastAPI).

## Viewing your dashboard from your phone

The Android app hosts the SAME backend (`backend/app/`, copied in as-is by
every Gradle build - see `syncBackend` in `android/app/build.gradle.kts`) and the SAME frontend (`frontend/dist`) as the desktop
app - Android is a second *host* for identical application code, not a
second implementation. What differs is entirely how that one codebase is
configured at startup (`android/app/src/main/python/server.py`), never a
branch inside the application code itself:

- **One frontend, capability-gated at runtime.** `frontend/src/lib/
  useCapabilities.ts` reads a `read_only` flag off `/api/sync/config` (now
  literally `settings.read_only_mode`). The phone has the desktop's login
  screen, profile switcher, Dashboard, Transactions, Recurring, Compare, Trash,
  Settings, Admin, Docs and Sync Logs; what it leaves out is only what can't
  work there: anything that writes (Import, Conflicts, every edit control)
  and the local-AI features. No second build, no duplicated components.
- **One file says what each version shows.** `backend/app/features.yaml` has a
  desktop and an android switch per feature (Compare, Trash, AI, Admin...),
  plus the server routes that belong to it. The app won't start if a listed
  route doesn't exist, so a typo can't leave a feature open.
  Restart the desktop app, or rebuild the phone app, after changing it. The
  server refuses a switched-off feature too, it isn't just hidden.
- **One thing can be added on the phone: its queue.** See "Queue on the phone,
  accept on the desktop" below.
- **The same login, per browser.** `viewers.py` mirrors the published
  manifest into a real `users_registry.yaml`, so the desktop's own account,
  user, admin and docs endpoints answer from it unchanged. The one
  difference is *who is active*: on the desktop that's one setting for the
  whole install, on the phone `server.py` reads it from a signed cookie on
  each request (`UserRegistry.set_active_resolver`), so two devices can look
  at two profiles at once. Admin and Docs need the admin password, which
  must be set on the desktop first.
- **One backend, made Pydantic-version-agnostic.** The real blocker to
  reusing `backend/app/` on Android was Pydantic v2's dependency on
  `pydantic-core` (a Rust extension - no Android wheel, no Rust toolchain in
  Chaquopy to build one). `app/_pydantic_compat.py` routes every v2-only
  call site (`field_validator`, `model_config`, `.model_dump()`) through a
  tiny shim, so the identical source installs `pydantic==2.10.6` on
  desktop/Docker (`backend/requirements.txt`, unchanged) and real
  `pydantic<2` on Android (`android/app/build.gradle.kts`'s `chaquopy {
  pip {} }` block) - verified by running the full test suite, and a live
  server, under both.
- **Read-only by construction, not just convention.** `app/main.py`'s
  `enforce_read_only` middleware rejects every non-GET/HEAD/OPTIONS request
  with a 403 when `settings.read_only_mode` is true (set only by
  `server.py`) - one blanket rule, not per-route annotations. The only
  exceptions are logging in, logging out and switching profile, which set a
  cookie and nothing else. The real
  backstop is Google's own: the service account behind this app must be
  shared as **Viewer** (never Editor) on every spreadsheet it reads,
  completely separate from the desktop sync's read-write one (see
  `docs/service_account_setup.md`, same steps, Viewer instead of Editor).
- **Renders from a local database, refreshed on a timer - never a live
  Sheets call per request.** Each viewer gets their own local SQLite file
  (`android/app/src/main/python/viewers.py`, reusing `app/db.py`'s normal
  per-user-file convention for "viewer" instead of "user"), populated by
  calling the REAL `app/sync/engine.py`'s `pull()` - the exact Sheets-
  parsing and upsert logic the desktop uses, just never `push()` (nothing
  local ever changes, so there's nothing to push). A background thread
  refreshes every viewer every 60s; Sheets API calls are rate-limited
  process-wide in `app/sheets/adapter.py` regardless of how many viewers are
  refreshing.
- **A LAN password, set from the app itself, fails closed.** `app/auth.py`'s
  existing Basic Auth gate (`require_auth`, already applied to every route)
  gained `set_password_provider()` - a verify-function hook Android registers
  at startup (`android/app/src/main/python/auth_glue.py`, a salted PBKDF2
  hash set from the app's Security card, never over HTTP) so a
  password change takes effect immediately, no restart. Unlike the desktop's
  own optional, off-by-default static auth (untouched, still works exactly
  as before when no provider is registered), this one refuses every request
  with a 503 until a password has been set - it's reachable by anything on
  the LAN, not just localhost.
- **Onboarding stays a desktop-only action.** The phone has no "add viewer"
  capability at all. `app/sync/reports.py`'s `regenerate_viewer_manifest()`
  publishes every registered profile's name, spreadsheet id, account and
  password hash (never the password) to a small,
  dedicated manifest spreadsheet (shared as Viewer with the phone's service
  account, same as any other) on every start and whenever a profile or
  password changes; `viewers.py`'s background loop reads that same
  sheet to keep the phone's viewer list in sync automatically. The app's
  Data card only lists them.
- **The app's own screen.** Start and stop the server, see its address and
  uptime (also in the notification, which has its own Stop button), and:
  - *Open dashboard* - shows it inside the app, so it doesn't lock and *App home* goes
    back. Works without Wi-Fi too, for the queue.
  - *Share on Wi-Fi* - on by default. Off, the server listens on `127.0.0.1`
    only, so no other device can connect; the dashboard still opens on the
    phone, but a desktop can't collect the queue. It can be switched while
    the server runs.
  - *Connections* - each device and browser that has used the server, the
    profile it has open, when it was last active and how many wrong passwords
    it tried (`traffic.py`). Kept in memory only, without page addresses;
    *Clear history* empties it. *Block* refuses a device by its network
    address until you unblock it, even after a restart.
  - *Refresh* reads the Sheets now; *Rebuild* deletes every profile stored on
    the phone and reads it all again. The Google key and LAN password stay,
    and nothing is deleted if Google can't be reached.
  - *Theme* (the icon at the top) - System, Light or Dark for this screen. It
    follows the phone until you pick one. The dashboard has the same three
    choices, top right, kept per browser.
  - *Security* - change the LAN password, add or replace the Google key. The
    key is encrypted by the phone's keystore (`KeyVault.kt`).
- **Built with [Chaquopy](https://chaquo.com/chaquopy/)**, which embeds a
  real CPython 3.13 inside the Android app - the server runs inside a
  foreground `Service` (survives backgrounding) bound to `0.0.0.0:8000`, so
  it's reachable from any device on the same LAN, not just the phone
  itself (unless *Share on Wi-Fi* is off). A biometric (or device PIN/pattern) lock guards the app itself on
  launch/resume; the LAN address card has a Copy button for pasting into
  another device's browser.

### Queue on the phone, accept on the desktop

Note down a transaction on the phone's *Queue* page, for any profile of your
account. When both are on the same Wi-Fi, send it to the desktop, which asks
before adding anything.

1. **Link them, once.** In the phone app start the server and tap *Link a
   desktop*. On the desktop open *Phone* and press *Look for phone*, pick it,
   and check that both show the same 6-digit number.
2. **Later on**, press *Look for desktop* on the phone (app or Queue page) and
   *Look for phone* on the desktop. Once they're connected, tap *Send*.
3. The desktop shows what arrived, from all profiles of the logged-in account:
   *Accept*, *Decline* or *Review* (where you can change the category). Accepted
   ones are saved in their own profile and synced to its Sheet, also when that
   profile isn't the open one.

Helpers along the way:

- **The category fills itself in** from what that profile filed the same
  description under before. Choosing one yourself always wins.
- **Quick add** skips the dashboard: an *Add expense* tile in the phone's quick
  settings opens a small form over whatever you're doing, with the server off
  too. Switch on the accounts it may add to in the app's *Quick add* card
  first; the form changes between them with a tap. It opens without your
  fingerprint, so it shows only those accounts' profile and category names,
  never amounts, and can only add to the queue. A locked phone has to be
  unlocked first.
- **Possible duplicates are marked** on the desktop: same type and amount, two
  days apart at most, in the same profile. It's a warning; you can still accept.
- **An evening reminder** on the phone, between 8 and 9 pm, if something hasn't been
  sent yet. It works with the server off. To switch it off: Android's settings
  for this app, *Notifications*, *Queue reminder*.

How it's kept safe (`backend/app/phone_link/`):

- **Off unless you switch it on.** Nothing looks, listens or answers otherwise.
  It switches itself off after about 5 minutes without activity.
- **The desktop always calls the phone**, so it never has to be open to your
  network.
- **Encrypted with keys only those two have**, agreed while linking. The same
  number on both screens means nobody sat in between. The key is stored
  encrypted on both; either side can *Unlink*.
- **The phone's Google key stays view-only.** The queue never touches a Sheet:
  the desktop adds the transaction, and the phone sees it on its next refresh.
- **Nothing is added twice or lost** if the connection drops halfway: each entry
  has its own id, and stays open on the phone until the desktop's answer arrives.

Not found? Guest networks and some routers keep devices apart. Use *Enter its
address* on the desktop with the address the phone app shows. One phone can be
linked at a time.

**Setup:**
1. Create a second Google Cloud service account (steps 3-4 of
   `docs/service_account_setup.md`, same as the desktop one), and a small,
   separate spreadsheet to act as the viewer manifest.
2. Share the manifest spreadsheet as **Editor** with your desktop sync's
   service account and as **Viewer** with this new one; share each person's
   own spreadsheet as **Viewer** with the new account too.
3. Set `VIEWER_MANIFEST_SPREADSHEET_ID` in `backend/.env` to that manifest
   spreadsheet's id, and set each onboarded user's spreadsheet id from
   Settings on desktop as usual - both automatically publish to the
   manifest from then on.
4. Download the new service account's key (a `.json` file) and copy it to the
   phone. You add it in the app in step 6; it's never built into the APK.
5. Build the APK: `sync_android.bat` from the repo root (also copies it to
   Google Drive), or open `android/` in Android Studio, or run
   `.\gradlew.bat assembleDebug` from there. All three rebuild the frontend
   and copy it and `backend/app/` in first, so the phone is always built from
   the current code.
6. Install it, unlock it (biometric/
   PIN), set a LAN password, add the key under Security > Google key (then
   delete the file from the phone), start the server, then visit `http://<phone's
   LAN IP>:8000` (shown with a Copy button) from any device on the same
   network, entering the LAN password you set and then logging in to the
   same account as on the desktop. Onboarded profiles show up automatically
   within a minute.

To try the phone's version without a phone (made-up data, no Google account):
`python tests/android_host.py 8123 <an empty folder>` from `backend`, then open
`http://127.0.0.1:8123` (LAN password `lan`, account `Asha` / `asha-pw`,
admin `admin-pw`). Type `on`, `yes` or `off` and Enter in its window to press
the phone app's Desktop buttons.

## Running tests

```
cd backend
python -m pytest tests/
```
Tests run against an in-memory SQLite database and a fake Sheets adapter - no
network calls, no real Google credentials needed.

### Benchmarking local LLM models

`backend/scripts/bench_llm.py` ranks the models configured in `app/llm/
config.py` against a small hand-labeled test set, per task (`categorize`,
`autocomplete`) - useful whenever you swap which model handles a task, or add
a new model file, and want real accuracy/latency numbers instead of a
handful of manual spot-checks. Not part of the pytest suite above: it needs
the real multi-gigabyte `.litertlm` files on disk and takes real wall-clock
time (several models, loaded and run back to back), so it's a manually-run
tool, same as `scripts/seed_from_existing_xlsx.py` - it never touches a real
user's database.

```
cd backend
.venv\Scripts\activate
python -m scripts.bench_llm
```

Narrow it down with either flag:
```
python -m scripts.bench_llm --tasks categorize
python -m scripts.bench_llm --models qwen3_0_6b,deepseek_r1
```

It loads models directly (not through the running app), unloading each one
before loading the next so only one is ever resident in memory at a time -
still, stop `run.bat`'s server first if you're running the full suite, so
you're not holding two copies of an overlapping model in memory at once.
Prints a ranked table per task (accuracy, error count, average and total
latency) at the end.

## A note on Python version

`run.bat` pins the backend's virtual environment to Python 3.13 explicitly
(`py -3.13`), independent of whatever else is installed on this machine -
including the Python 3.9 install used by other projects here, which is
untouched and unaffected by anything in this repo.

## Known limitations, tradeoffs & future directions

These describe the desktop app. The phone already tracks the open profile per
browser (see "Viewing your dashboard from your phone").

Every design choice here was made for what this app actually is - a personal,
single-machine tool, not a hosted multi-tenant product - and would need
revisiting if that ever changed.

**Single active user per process, not per session.** Switching users rebinds
the whole process's database connection (`switch_active_db()`) - there's no
concept of "this browser tab is Sagnik, that one is demo" at the same time.
Two tabs open as different people fight over the same active profile, and a
request that lands mid-switch could theoretically read against the wrong
engine for an instant. Fine for one person on one machine; a real blocker for
several people using the same running instance concurrently. Fixing this
properly means per-request/session auth (a token or cookie identifying the
user on every request) instead of a process-global "active user" flag - a
significant rework, not a small patch.

**A password gates *switching into* a profile, not standing sessions.**
Logging in to an Account sets a signed cookie, but that's only checked when
switching profile - after that, "being" a user is just whichever profile
the shared process currently has active. Anyone at the machine (or on the
network, if `APP_HOST` is ever bound beyond `127.0.0.1`) can attempt to
switch into any profile; a password only stops the switch from completing,
with no rate-limiting or lockout on attempts. A password-less profile is
wide open by design (see "Multi-user & admin"). This is an acceptable
tradeoff for a single-machine tool behind your own login, not a real
authentication system.

**File-per-user isolation is simple but doesn't scale or share.** Each
profile is a fully separate SQLite file - strong isolation, trivial backup
(copy one file), but no cross-profile queries (no combined household
dashboard across two profiles), no shared categories/accounts (every new
profile starts from the same seeded defaults, independently), and schema
migrations only apply to whichever file is active at the moment
(`_add_missing_columns()` in `app/db.py` runs at startup against the *active*
engine only - a profile that hasn't been switched into since a schema change
picks up the new column the next time it's activated, not immediately). More
profiles also means more files to individually keep an eye on for growth,
corruption, or backup coverage - there's no single place that covers all of
them at once. `users_registry.yaml` itself has no locking, but a single
Uvicorn worker process makes that a non-issue today.

**Sync is polling-based and best-effort, not real-time or transactional.**
The scheduler wakes up every `SYNC_INTERVAL_SECONDS` rather than reacting to
a push/webhook from Sheets, so a manual edit there can take up to that long
to show up (or "Sync Now" to force it). Conflicts are surfaced for a human
to resolve (Keep App / Keep Sheets), not auto-merged - correct for a
personal ledger where a wrong automatic merge is worse than a manual click,
but real latency and manual effort compared to a proper OT/CRDT sync engine.

**Local LLM features have a real quality ceiling.** Qwen3 0.6B/4B
(quantized, via LiteRT-LM) is nowhere near a frontier cloud model - the
extraction step in "Ask your budget" can misparse an oddly-phrased question,
and there's no way to point it at a larger model without a much beefier
machine. The tradeoff is deliberate: zero API keys, zero cloud calls, zero
per-query cost, works fully offline - but a "just ask it anything" complex
question is a place it will still stumble compared to raising the ceiling
with a cloud model as an opt-in.

**No automated backups beyond Sheets acting as a secondary mirror.** Losing a
profile's `.db` file (disk failure, an accidental delete) loses that
profile's data outright unless a manual copy was made or its own Sheets sync
was up to date - sync is a mirror, not a guaranteed durable backup.

**Frontend ships as one JS bundle** (~1.8MB, per Vite's own build warning) -
irrelevant for a local app on localhost, but it means no meaningful
code-splitting exists yet if this were ever served over a slower connection.

### Ideas for future expansion

- **Per-session auth** (a real login token/cookie per browser, not a
  process-global active-user flag) - the prerequisite for genuinely
  concurrent multi-user access from different devices at once.
- **An opt-in, read-only combined view across profiles** (e.g. a household's
  total net worth) without merging the underlying isolated databases -
  aggregate at query time across each profile's file rather than changing
  the storage model.
- **Push-based Sheets sync** (Drive API change notifications) instead of
  fixed-interval polling, to cut sync latency without hammering the API on a
  tight interval.
- **Real schema migration tooling** (e.g. Alembic) once `_add_missing_columns()`'s
  "ADD COLUMN only" approach outgrows what it can safely express (renames,
  drops, or backfills that need real data transformation, not just a new
  nullable column).
- **Scheduled local backups** of each profile's `.db` (e.g. a nightly
  rotating copy into `data/backups/`), independent of whether Sheets sync
  happens to be configured or healthy for that profile.
- **An opt-in larger/cloud model for "Ask"** for people willing to trade the
  zero-cost/fully-offline property for materially better question
  understanding on complex asks, while keeping the local model as the
  no-setup default.
- **Frontend code-splitting** (route-based dynamic `import()`) now that the
  bundle-size warning exists, mainly relevant if this is ever served to
  anyone over a real network rather than localhost.
- **A profile starter-kit/template** (clone another profile's category and
  account setup into a new one) so a new profile doesn't have to rebuild a
  taxonomy from the seeded defaults by hand.
