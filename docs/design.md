# Design notes

Why things work the way they do. For the code itself, log in as `admin` and open
**Docs** in the app.

## Where data goes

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
aggregation - sum/count/avg, by category, by month, by shop, or the biggest
few), Python computes the exact answer against `Transaction` directly, and
only then does a second, short LLM call phrase that already-computed number
into a sentence. Plain code reads what a small model gets wrong from the words
themselves and overrides it: exact days, amounts, how to group, and two kinds
the model is never offered - comparing two periods ("this month vs last
month"; with one named, the other is the one just before it) and a part of the
whole ("what % of my spending is food", "how much of my income goes to rent").
It also answers from the app's own figures, worked out as the dashboard does
(`goal_math`, `upcoming`): a month's budgets, the savings goal, and the bills
due in the days ahead.
Each
question and its answer are saved as a `ChatMessage` under a `ChatThread` (the
Ask page's tabs), so history survives a reload; a thread also includes its
last few exchanges in the next question's prompt, so follow-ups like "what
about last month?" resolve correctly. Every answer also ships the actual
matching `Transaction` rows it computed from ("N matching transactions found"
in the UI) and a heuristic confidence label, so you can check the real
evidence instead of only trusting the sentence.

## Report tabs in the Sheet

The current month has its own tab. Anything older is merged into one tab per
year, with the months side by side, the categories by month and every
transaction. A tab per month would reach Google's limits after some years, and
rewriting them all took minutes.

- A month's tab is deleted only after its year's tab has been written and read
  back, and only if it still is one of the app's own. The Transactions tab, where
  your data is, is never part of this.
- If you have a tab of your own called, say, `2025`, it is left alone and the
  months of 2025 keep their tabs. The Sync logs say so.
- What was last written to each tab is remembered in the profile, so a restart
  doesn't rewrite them. To get a fresh copy of a report tab, delete it: the next
  change brings it back.

## How the self-learning feedback loop works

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

## Profiles, accounts and admin

Each **profile** is a **completely
separate SQLite file**, not rows scoped by a `user_id` - the strongest
possible isolation, at the cost of a profile only ever being able to see its
own data. Sitting above that,
an **Account** is a real login - separate from any one profile's own
(now-legacy) password - that can own several profiles at once, letting you
log in once and switch freely between all of them with no further password
prompt. `admin` is neither an Account nor owned by one; it's a separate,
flat superuser role, and the *only* one that manages Accounts themselves.

- **`app/security/user_registry.py`** is a small YAML file (`data/state/users_registry.yaml`)
  with three things: the list of **tenants** (`username → db file`, plus an
  optional `account` field linking it to its owning Account), the list of
  **accounts** (a login name + hashed password, and an optional `deleted_at`
  for a soft-deleted one - see below), and which tenant is currently active.
  It has to be a plain file, not a database table, because it's what decides
  *which* database file this process even opens - it exists a layer below
  `app/core/db.py`.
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
  per-profile scheme: salted PBKDF2-HMAC-SHA256 (`app/security/user_registry.py`,
  stdlib `hashlib` only), open-by-default until a password is deliberately
  set, for the same backward-compatible reason as always.
- **Account sessions are a signed, httpOnly cookie** (`app/security/account_session.py`),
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
  its own uploaded writer key
  (`data/keys/credentials/<username>.enc`, validated as a real service-account
  JSON - `type`, `client_email`, `private_key` - then saved encrypted); a
  profile with no key of its own doesn't sync: there is no default key. Its
  reader key (`<username>.reader.enc`) goes to the linked phone only (`app/security/keys.py`). Both are cached in memory and reloaded
  by `reload_for_active_user()` on every switch - this exists because of a
  real near-incident: before this fix, switching to a demo profile inherited
  the previous profile's cached spreadsheet id, which would have pushed the
  demo profile's synthetic transactions into the real Google Sheet on the
  next sync tick. There is no default Sheet in `.env`: one was copied into
  `admin` and later wrote admin's near-empty data over a profile's Sheet.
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
spending group), `net` (income − expenses, plus money moved in from your other profiles and
minus money moved out) and every group key. Show it as a
money amount, as a % of income (an amount, divided by income for you) or as a %
(a formula that is a share already, such as `savings / expenses`). While you
build it, the editor shows what it gives for this month and last month; click
any part of the formula to change it, or start from a ready-made KPI. **Remaining** (`income - savings - investment`)
is created once as a starter and is yours to edit or delete.

Formulas are parsed with Python's `ast` module and walked by hand
(`app/dashboard/kpi_formula.py`) - never `eval()`'d - so only arithmetic on known names
is possible. A formula that fails for one period (e.g. divides by a zero
total) shows its reason on the tile instead of breaking the others.

Groups and KPIs travel everywhere categories do: export/import bundles, the
Sheets **Config** tab, and the phone, which rebuilds both from that tab.

### Transfers between profiles

Moving 10,000 from Asha-HDFC to Asha-SBI is neither spending nor income. Every
profile has one built-in **Transfer** category for it, outside every group: it
is in no income or spending total, chart, budget, recurring bill or forecast
(the filter is in `_where` in `calculations.py`, which every figure goes
through). Instead each profile shows it on a line of its own, **Moved in** or
**Moved out** (`moved()`), on the Dashboard's top card and the Transactions
totals, and **Left** counts it: the money did arrive or leave. It can't be
renamed, removed or put in a group, isn't offered when adding a row, and the AI
never picks it: a row becomes a transfer only when you say so.

- **Mark as transfer** (⇄ on a row in Transactions) asks which profile the
  money went to or came from, then lists that profile's rows going the other
  way within 2 days, with the same amount when both use the same currency. Pick
  one, or have the missing side added there. Only profiles of the same account
  are offered.
- **Needs attention** on the Dashboard suggests pairs from the last 45 days: same
  amount, opposite direction, at most 2 days apart. Pairs come first, with the
  reason shown, when a description says so ("NEFT", "IMPS", "self",
  "transfer", or the other profile's bank, such as "SBI" for Asha-SBI), or when
  you said yes to the same two descriptions before (numbers such as
  references are ignored). *Yes* marks both; *No* hides that pair in both
  profiles. Nothing is marked without an answer.
- **Not a transfer** undoes both sides: each gets its old category back, and a
  side that was added for the pairing goes to the Trash. Deleting one side does
  the same for the other. A paired row's category and type can't be edited
  until it is unpaired.
- **Editing one side** changes the other too (`follow()`): a new amount is
  copied, and a new date moves the other side by the same number of days, so a
  bank that booked it a day later stays a day later. Each side keeps its own
  description and notes, the words its own bank wrote. Only edits made in the
  app follow: an amount changed by hand in one profile's Sheet stays on that side.
- **All profiles** has a *Money moved between profiles* chart for the period:
  senders on the left, receivers on the right, each band as wide as the money,
  in each profile's own colour; hover for the transfers, or switch to a table.
  It counts each transfer once, from its money-out side (`flows()`).

Each profile keeps its own side of the link (`transfer_links`, plus
`transfer_dismissals` for the *No*s) in its own database; they stay on the
desktop. The Transfer flag itself goes to the Sheet's **Config** tab, so the phone
leaves transfers out of its totals too.

| Where | What it does |
|---|---|
| `backend/app/money/transfers.py` | candidates, mark, undo, suggestions |
| `backend/app/api/transfers.py` | the `/api/transfers` routes |
| `frontend/src/components/TransferDialog.tsx` | the Mark as transfer dialog |
| `frontend/src/components/TransferFlowChart.tsx` | the flow chart on All profiles |

| Where | What it does |
|---|---|
| `backend/app/models/categories.py` | `CategoryGroup`, `KpiDefinition`, `Category.group_id` |
| `backend/app/repositories/category_groups.py` | built-in and starter groups, keys, moving categories |
| `backend/app/repositories/kpis.py` | KPI storage and the starter Remaining KPI |
| `backend/app/dashboard/kpi_formula.py` | the safe formula parser |
| `backend/app/dashboard/calculations.py` | `totals()` per group, `kpi_variables()` |
| `backend/app/api/category_groups.py`, `api/kpis.py` | the routes, including `/api/kpis/values` |
| `frontend/src/components/CategoryGroupsCard.tsx`, `CustomKpisCard.tsx` | the two Settings sections |

### Account balances

The app records money moving, not what an account holds, so a balance starts
from you: under **Settings → Balances**, type in what the bank shows for an
account on a day (a `balance_checks` row). It is what the bank showed when you
typed it in: rows of that day already in the app then are in it, and rows of
that day added afterwards (the evening's dinner) still change it. For an
earlier day, that comes to the balance at the end of it.
From there the app adds what came in and takes off what went out on that
account, forwards and backwards in time. Every row counts, transfers and SIP
included, since that money really left or reached the account.

- An account is tracked only once it has a balance. A profile that records only
  part of its money (say what you sent and what was spent, but not everything
  that comes in) would drift, so it just stays untracked and shows no balance.
  *Stop* forgets an account's balances.
- Type it in again now and then: the newest balance before a day wins, so it
  corrects anything not recorded. When one is saved, the app says how far its
  own figure was off and since when ("₹1,240 less than the app expected since
  1 November: something wasn't recorded"). The same day again replaces it.
- The Dashboard's **Balances** card (only when something is tracked) shows each
  account now, their total, and a line through each month's end for up to a
  year, from the account's first row. *All profiles* shows each profile's
  balance now, side by side and not added up, since profiles can keep different
  currencies.

Balances stay in the profile's database, on the desktop only; the phone doesn't
show them. They are in the profile's backup file (Settings → Export), since
nothing else could bring them back.

| Where | What it does |
|---|---|
| `backend/app/money/balances.py` | balance on a day, saving a balance, the overview |
| `backend/app/api/balances.py` | `GET`/`POST /api/balances`, `DELETE /api/balances/{account}` |
| `frontend/src/components/BalancesSettings.tsx` | typing balances in, in Settings |
| `frontend/src/components/BalancesCard.tsx` | the Dashboard card |

### Split transactions

One bill can hold more than one kind of spending: ₹3,200 at DMart as ₹2,000
Groceries, ₹700 Household and ₹500 Snacks. **Split** (✂ on a row in
Transactions) shares the amount out over 2 to 10 parts, each with its own
category. The first part takes whatever the others leave until you type its
amount, and the dialog says when the parts add up. A transfer can't be split, and
a part can't be a Transfer or be marked as one.

- The original row becomes the first part; the others are new rows with the
  same date, description, account, type and notes. So every total, chart, budget,
  the Sheet and the phone count them like any other rows, with nothing new to
  learn. Under the category each part shows *part 1 of 3 · ₹3,200*.
- **Unsplit** (on any part) puts the original row back with its old category,
  at what the parts still there add up to, and sends the other parts to the
  Trash. A deleted part keeps its place, so Undo or the Trash brings it back
  into the split.
- The import's duplicate check still matches the original amount, so the same
  statement line isn't imported again after a split.
- Split, Unsplit and deleting a part can each be undone from the note at the
  bottom.

Each part's link (`split_links`: the original row, its amount and its category)
is kept in the profile's own database, on the desktop only.

| Where | What it does |
|---|---|
| `backend/app/money/splits.py` | split, unsplit, the part numbers |
| `backend/app/api/transactions.py` | `POST /api/transactions/{id}/split` and `/unsplit` |
| `frontend/src/components/transactions/SplitDialog.tsx` | the Split dialog |

### All profiles: needs attention

The top of *All profiles* is the whole account at once:

- **The whole account** (`AccountTotals.tsx`): income, spent, kept and share
  kept, every profile added up in the page from the cards' own figures. Money
  moved between the account's profiles cancels out, so kept is income minus
  spent. Net worth is the sum of the profiles that track a bank balance, and
  says how many do. Profiles in different currencies aren't added up (nothing
  converts; see `docs/plans/mixed-currency.md`).
- **Needs attention** (`GET /api/account_view/attention`,
  `app/dashboard/account_check.py`), for each profile: repeating payments due
  in the next 7 days or late (paid last month, not yet this one, past their
  day), spending budgets of this month at 90% or more, a failed sync, and
  "nothing new since ..." when the last transaction is more than 10 days old.
  Phone entries waiting for an answer are counted once for the account. A
  line under it gives each profile's last transaction date.

It opens every profile's file in turn, like the cards above it, but only
when that file changed: what was worked out from each profile is kept
(`app/core/profile_cache.py`) under the file's own change counter (SQLite
adds one at every commit), its size and time, and today's date. Any write,
by this app, a sync or the phone link, changes it, so nothing stale shows;
names, colours, tags and sync state are always read fresh. With four
profiles of two years each, a look with nothing changed takes 2 ms instead
of 170.

### Unusual spending

*Needs attention* on the Dashboard lists up to 5 of this month's expenses that
cost far more than usual, the biggest jump first. A row is compared with earlier
rows of the same merchant: the same words in the description, so
`UPI/4471/ZOMATO LTD` and `UPI/9921/ZOMATO LTD` are one merchant, as in the
import's memory. It is flagged at 2.5× the merchant's usual amount. Without 3
earlier rows of that merchant it is compared with its category instead, at 3×,
since a category holds all kinds of amounts. "Usual" is the median of the last
365 days, so one big earlier bill doesn't raise it. It also has to be more than
usual by at least 1% of a typical month's spending (the median month of that
year), so ₹20 tea that became ₹200 isn't news. A share rather than a fixed sum,
since profiles can keep other currencies.

Only spending counts: income, transfers and set-aside categories (SIP, Savings)
are left out. *See it* opens that day in Transactions. *Fine* hides that row for
good (the setting `unusual_dismissed`, the last 200). It is a plain rule, not the
AI, so it is quick enough for every Dashboard load.

| Where | What it does |
|---|---|
| `backend/app/dashboard/unusual.py` | the rule and Fine |
| `backend/app/api/dashboard.py` | `GET /api/dashboard/unusual`, `POST /api/dashboard/unusual/dismiss` |
| `frontend/src/components/AttentionList.tsx` | the rows in Needs attention |

## Known limits

Every design choice here was made for what this app actually is - a personal,
single-machine tool, not a hosted multi-tenant product - and would need
revisiting if that ever changed.

**One open profile on this computer, with each browser and tab keeping its
own.** The computer has an open profile (`registry.get_active()`), the one the
scheduler syncs by itself every `SYNC_INTERVAL_SECONDS`. A tab that opened another
profile keeps working in that one (`one_login.py`, the tab's own token), and
another device on the Wi-Fi gets a profile of its own per browser, so nobody
moves anyone else. Other profiles reach their Sheets after a change, on
**Sync now**, and in **Sync and close**, not on a timer.

**Logins are signed tokens, and the computer itself is trusted.** Logging in
gives a signed token per browser (or tab); logging out or a new password ends
every older one, and Account settings lists them to sign one out. From another
device, wrong passwords are limited and the setup password never counts. On
this computer an account without a password is open, and wrong passwords
aren't limited: whoever sits at it could read the files anyway. Two-step login
(`app/security/two_step.py`) adds a code from an authenticator app, limited on
every device. This is right for a tool on your own computer behind your own
Windows login, not for a server on the internet.

**File-per-user isolation is simple but doesn't scale or share.** Each
profile is a fully separate SQLite file - strong isolation, trivial backup
(copy one file), but no queries across profiles (the All profiles page opens
each file in turn), no shared categories/accounts (every new
profile starts from the same seeded defaults, independently), and schema
changes are only ever added columns and tables (`_migrate()` in
`app/core/db.py`, once per file the first time it's opened). More
profiles also means more files to individually keep an eye on for growth,
corruption, or backup coverage - there's no single place that covers all of
them at once. `users_registry.yaml` itself has no locking, but a single
Uvicorn worker process makes that a non-issue today.

**Sync is polling-based and best-effort, not real-time or transactional.**
The scheduler wakes up every `SYNC_INTERVAL_SECONDS` rather than reacting to
a push/webhook from Sheets, so a manual edit there can take up to that long
to show up (or "Sync Now" to force it). Requests to Google are held to
`SHEETS_CALLS_PER_MINUTE` (60 by default, for all profiles together). Conflicts are surfaced for a human
to resolve (Keep app / Keep Sheets), not auto-merged - correct for a
personal ledger where a wrong automatic merge is worse than a manual click,
but real latency and manual effort compared to a proper OT/CRDT sync engine.

**Local LLM features have a real quality ceiling.** The small models the
admin adds (`.litertlm` files run by LiteRT-LM) are nowhere near a frontier cloud model - the
extraction step in "Ask your budget" can misparse an oddly-phrased question,
and there's no way to point it at a larger model without a much beefier
machine. The tradeoff is deliberate: zero API keys, zero cloud calls, zero
per-query cost, works fully offline - but a "just ask it anything" complex
question is a place it will still stumble compared to raising the ceiling
with a cloud model as an opt-in.

**Backups are only as good as the drive they go to.** Admin can set a daily
backup of the whole app to another drive (**Admin > Backups**, `app/backup.py`),
and each profile's Sheet is a second copy when its sync is up to date. Without
either, losing a profile's `.db` file (disk failure, an accidental delete) loses
that profile's data.

## Ideas

- **Push-based Sheets sync** (Drive API change notifications) instead of
  fixed-interval polling, to cut sync latency without hammering the API on a
  tight interval.
- **Real schema migration tooling** (e.g. Alembic) once `_add_missing_columns()`'s
  "ADD COLUMN only" approach outgrows what it can safely express (renames,
  drops, or backfills that need real data transformation, not just a new
  nullable column).
- **An opt-in larger/cloud model for "Ask"** for people willing to trade the
  zero-cost/fully-offline property for materially better question
  understanding on complex asks, while keeping the local model as the
  no-setup default.
- **A profile starter-kit/template** (clone another profile's category and
  account setup into a new one) so a new profile doesn't have to rebuild a
  taxonomy from the seeded defaults by hand.
