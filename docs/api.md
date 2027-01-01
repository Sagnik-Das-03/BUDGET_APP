<!-- Written by backend/scripts/reference_doc.py from the code: don't edit by hand. -->

# API

Every endpoint of the backend, by the file it is in. Most need a login (the
`budget_session` cookie); `app/core/features.yaml` turns some off on the phone.
276 endpoints in 39 files.

## `backend/app/api/account_login.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/account` | Just names, no password hashes - same low sensitivity tier as GET /api/users (every tenant's name), which this sits right next to on the new /login screen. |
| POST | `/api/account` | Admin creates the Account itself - a brand new Account starts with no tenants and no password (open, same "set one later" convention as everywhere else); its owner adds their own profiles via POST /{username}/tenants below, once logged in, rather than admin creating those directly. |
| POST | `/api/account/login` | Login |
| POST | `/api/account/logout` | Logout |
| GET | `/api/account/me` | Me |
| GET | `/api/account/tab` | A new tab of this computer keeps the account it opened in: its own login from now on, whichever account another tab logs into later. |
| DELETE | `/api/account/{username}` | Admin-gated, same tier as create/rename - a SOFT delete (see UserRegistry.soft_delete_account): hides the account from login/the switcher/normal listings, but touches no tenant file at all, so it's fully recoverable with restore() below. |
| DELETE | `/api/account/{username}/permanent` | The actual irreversible step - deletes every profile this account owns (each one's .db file, same as app/api/users.py's single-tenant delete_user) and the account entry itself. |
| POST | `/api/account/{username}/rename` | Admin-gated, same tier as create - renaming the LOGIN, not any one profile (see app/api/users.py's rename_user for that, gated by the account's own login instead). |
| POST | `/api/account/{username}/restore` | Restore account |
| POST | `/api/account/{username}/set_password` | Set password |
| POST | `/api/account/{username}/tenants` | The account owner adding their OWN new profile, once logged in - not an admin action at all. |

## `backend/app/api/account_view.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/account_view` | Account view |
| GET | `/api/account_view/attention` | What needs a look, profile by profile (dashboard/account_check.py), with each one's sync and the phone entries waiting for the whole account. |
| PUT | `/api/account_view/color` | One of the account's own profiles takes its colour (Settings > My profiles). |
| POST | `/api/account_view/restore` | Restore profile |
| GET | `/api/account_view/sync` | Sync status |
| POST | `/api/account_view/sync` | Every profile of this account, the open one included. |
| GET | `/api/account_view/trash` | The account's profiles in the trash, newest first (Account settings). |
| POST | `/api/account_view/trash` | Hides one of the account's profiles everywhere, keeping its file. |

## `backend/app/api/accounts.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/accounts` | List accounts |
| POST | `/api/accounts` | Add account |
| DELETE | `/api/accounts/{account_id}` | Deactivate account |

## `backend/app/api/appearance.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/appearance/currency` | Get currency |
| PUT | `/api/appearance/currency` | For the open profile only. |
| DELETE | `/api/appearance/palette` | Reset palette |
| GET | `/api/appearance/palette` | Get palette |
| PUT | `/api/appearance/palette` | Set palette |

## `backend/app/api/backup.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/backup` | Get status |
| GET | `/api/backup/export` | Everything, locked with the backup key, as one file to keep anywhere. |
| POST | `/api/backup/folder` | A backup holds every profile, so only the admin profile chooses where it goes. |
| POST | `/api/backup/key` | A key pair: the public key is kept, the private one is shown this once. |
| POST | `/api/backup/key/check` | Opens the newest locked backup with this key; the first check lets backups run. |
| POST | `/api/backup/now` | Back up now |
| POST | `/api/backup/remove-unlocked` | Remove unlocked |

## `backend/app/api/balances.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/balances` | Each tracked account now and at each month's end; none until a balance is typed in. |
| POST | `/api/balances` | What the bank says on a day, and how far the app's own figure was from it. |
| DELETE | `/api/balances/{account}` | Stops tracking this account's balance. |

## `backend/app/api/budgets.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/budgets` | Each goal as saved, with what it comes to this month and the budget. |
| POST | `/api/budgets` | Set budget |
| GET | `/api/budgets/envelopes` | This month's envelopes, what's safe to spend, and what was left unspent each of the last 12 months. |
| GET | `/api/budgets/sets` | Where a set can come from: the saved sets and the account's other profiles. |
| POST | `/api/budgets/sets/apply` | Replaces this profile's monthly goals with the set. |
| POST | `/api/budgets/sets/preview` | Each goal of the set next to the one now, and what is missing, before anything is replaced. |
| POST | `/api/budgets/sets/save` | Saves the set under a name in this profile, to apply again later. |
| POST | `/api/budgets/sets/source` | A set from one of the three places, and what applying it would do. |
| DELETE | `/api/budgets/sets/{name}` | Forgets a saved set. |
| GET | `/api/budgets/suggestions` | A monthly budget per spending category from its last 6 full months. |
| DELETE | `/api/budgets/{category_name}` | Clear budget |

## `backend/app/api/categories.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/categories` | List categories |
| POST | `/api/categories` | Add category |
| DELETE | `/api/categories/{category_id}` | Deactivate category |
| PUT | `/api/categories/{category_id}` | Update category |
| PUT | `/api/categories/{category_id}/counts_as_expense` | Set counts as expense |
| PUT | `/api/categories/{category_id}/group` | Moves a category into another group; its counts_as_expense follows the group, so every past transaction in it moves bucket too. |
| PUT | `/api/categories/{category_id}/is_essential` | Set is essential |

## `backend/app/api/category_groups.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/category_groups` | List groups |
| POST | `/api/category_groups` | Create group |
| DELETE | `/api/category_groups/{group_id}` | Delete group |
| PUT | `/api/category_groups/{group_id}` | Update group |

## `backend/app/api/conflicts.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/conflicts` | List conflicts |
| POST | `/api/conflicts/{transaction_id}/resolve` | Resolve |

## `backend/app/api/dashboard.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/dashboard/budget_alerts` | Budget alerts |
| GET | `/api/dashboard/budget_vs_actual` | Budget vs actual |
| GET | `/api/dashboard/by_category` | By category |
| GET | `/api/dashboard/category_drilldown` | Category drilldown |
| GET | `/api/dashboard/category_trends` | Category trends |
| GET | `/api/dashboard/category_volatility` | Category volatility |
| GET | `/api/dashboard/essential_split` | Essential split |
| GET | `/api/dashboard/forecast` | Where the current month is heading; `ready` is false without two full months to learn from. |
| GET | `/api/dashboard/highlights` | Highlights |
| GET | `/api/dashboard/merchants` | The merchants most spent at, or most often, in the range. |
| GET | `/api/dashboard/monthly_breakdown` | Monthly breakdown |
| GET | `/api/dashboard/savings_streak` | Savings streak |
| GET | `/api/dashboard/spend_concentration` | Spend concentration |
| GET | `/api/dashboard/spending_pattern` | Spending pattern |
| GET | `/api/dashboard/summary` | Summary |
| GET | `/api/dashboard/trend` | Trend |
| GET | `/api/dashboard/trend_for_range` | Auto-picks the breakdown granularity for the given range - This week -> daily, This month -> weekly, This Year -> monthly, All Time -> yearly. |
| GET | `/api/dashboard/unusual` | This month's spending far above what that merchant (or category) usually costs. |
| POST | `/api/dashboard/unusual/dismiss` | "Fine": that one isn't shown again. |

## `backend/app/api/data_export.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/export` | Export data |
| POST | `/api/export/import` | Import data |

## `backend/app/api/debts.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/debts` | List debts |
| POST | `/api/debts` | A loan or card with what was owed on a day; a new name adds one. |
| DELETE | `/api/debts/{name}` | Remove |

## `backend/app/api/devices.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/devices` | List devices |
| POST | `/api/devices/sign_out_others` | Sign out others |
| DELETE | `/api/devices/{login_id}` | Sign out |

## `backend/app/api/docs_live.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/docs/registry` | Registry graph |
| GET | `/api/docs/repo` | Repo stats |

## `backend/app/api/google_signin.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/google/callback` | Where Google sends this computer's browser back after the sign-in. |
| DELETE | `/api/google/client` | Clear client |
| GET | `/api/google/client` | Client status |
| POST | `/api/google/client` | Set client |
| GET | `/api/google/me` | Me |
| POST | `/api/google/sheets` | For profiles added since signing in, or a try that failed: makes the missing Sheets and shares them with the view-only key. |
| POST | `/api/google/signout` | Sign out |
| POST | `/api/google/start` | Start |

## `backend/app/api/google_switch.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/google_switch` | Show |
| POST | `/api/google_switch/cancel` | Cancel |
| POST | `/api/google_switch/to_key` | To key |
| POST | `/api/google_switch/to_signin` | Syncs every profile; then Account settings opens Google's sign-in (POST /api/google/start), which finishes the switch when it comes back. |

## `backend/app/api/imports.py`

| Method | Path | What it does |
|---|---|---|
| POST | `/api/imports/commit` | Commit rows |
| DELETE | `/api/imports/draft` | Discard draft |
| GET | `/api/imports/draft` | The profile's import being reviewed, or null. |
| PATCH | `/api/imports/draft` | Ticks, categories and the account, saved as they're changed. |
| POST | `/api/imports/draft/commit` | One page: adds the rows in `add` with the category shown, takes them and those in `drop` out of the draft, in one transaction. |
| POST | `/api/imports/draft/stop` | Stops the AI's categorizing after the batch it's on; the rows keep the categories they have. |
| POST | `/api/imports/draft/undo` | Takes back the last page added: drafts.undo. |
| POST | `/api/imports/preview` | Preview |

## `backend/app/api/kpis.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/kpis` | List kpis |
| POST | `/api/kpis` | Create kpi |
| GET | `/api/kpis/preview` | What a formula gives before it is saved. |
| GET | `/api/kpis/values` | Every custom KPI worked out for the same range as /api/dashboard/summary. |
| GET | `/api/kpis/variables` | The names a formula may use - shown as clickable chips in Settings. |
| DELETE | `/api/kpis/{kpi_id}` | Delete kpi |
| PUT | `/api/kpis/{kpi_id}` | Update kpi |

## `backend/app/api/llm.py`

| Method | Path | What it does |
|---|---|---|
| POST | `/api/llm/ask` | See app/llm/ask.py. |
| POST | `/api/llm/ask/stream` | Ask as it goes, one JSON object a line (app/llm/ask.py steps): the figures show as soon as they're found and the words as they're written, instead of nothing until the end. |
| POST | `/api/llm/autocomplete` | Autocomplete |
| POST | `/api/llm/categorize` | Categorize |
| POST | `/api/llm/chat/messages/{message_id}/feedback` | Chat feedback |
| GET | `/api/llm/chat/threads` | List chat threads |
| POST | `/api/llm/chat/threads` | Create chat thread |
| DELETE | `/api/llm/chat/threads/{thread_id}` | Delete chat thread |
| GET | `/api/llm/chat/threads/{thread_id}/messages` | List chat messages |
| GET | `/api/llm/insight` | A single detailed narrative for whichever range/period the caller is currently looking at, replacing what used to be two separate features (a short recap + a one-line anomaly summary) with one longer explanation that covers both: the overall income/spending/savings picture AND a call-out of anything unusual detected in the period (see insights.detect_anomalies), including a guess at whether an unusual transaction is a real spending spike or just a miscategorized one-off. |
| GET | `/api/llm/model_status/{task}` | Model status |
| GET | `/api/llm/models` | List models |
| POST | `/api/llm/models/download` | Download model |
| POST | `/api/llm/models/upload` | The file itself is the body (no form), sent from the browser as it is read; `name` is its file name, which names the model. |
| DELETE | `/api/llm/models/{key}` | Remove model |
| PUT | `/api/llm/models/{key}/runs_on` | Processor or graphics chip, for one model: it starts there first, and if it can't, the choice goes back and the words say why. |
| POST | `/api/llm/quick_add` | Parses a one-line description like 'Zomato 250 today' into a draft for the user to review - never creates anything itself, and never waits for the model. |
| POST | `/api/llm/quick_add/category` | The model's category for words quick add doesn't know. |
| POST | `/api/llm/search_parse` | Turns a search like "zomato last month" or "food over 500 since june" into the Transactions page's filters. |
| GET | `/api/llm/status` | Llm status |
| PUT | `/api/llm/tasks/{task}` | Choose task model |
| POST | `/api/llm/warmup/{task}` | Warmup |

## `backend/app/api/phone_inbox.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/phone_inbox` | Show |
| POST | `/api/phone_inbox/decide` | Decide |
| POST | `/api/phone_inbox/file` | A queue the phone sent as a file: by mail, WhatsApp or Bluetooth. |
| DELETE | `/api/phone_inbox/link/account` | Remove my account |
| POST | `/api/phone_inbox/link/account` | Puts the logged-in account on that phone. |
| POST | `/api/phone_inbox/link/cancel` | Link cancel |
| POST | `/api/phone_inbox/link/confirm` | `phone`, in the answer, is still empty while the phone hasn't confirmed. |
| POST | `/api/phone_inbox/link/look` | Look |
| POST | `/api/phone_inbox/link/qr` | `text` goes in the QR code; `code` is the number the phone will show. |
| POST | `/api/phone_inbox/link/qr/confirm` | Link qr confirm |
| POST | `/api/phone_inbox/link/start` | Link start |
| POST | `/api/phone_inbox/search` | Search |
| DELETE | `/api/phone_inbox/sheet` | Stops reading it; the Sheet itself stays in Google Drive. |
| GET | `/api/phone_inbox/sheet` | Inbox sheet status |
| POST | `/api/phone_inbox/sheet` | Sign in with Google: makes it. |
| POST | `/api/phone_inbox/sheet/auto` | Inbox sheet auto |
| POST | `/api/phone_inbox/sheet/check` | Reads it now instead of within the minute. |
| POST | `/api/phone_inbox/stop` | Stop |
| POST | `/api/phone_inbox/unlink` | With other accounts on that phone, only takes this account off it. |

## `backend/app/api/phone_queue.py`

| Method | Path | What it does |
|---|---|---|
| POST | `/api/link` | Link |
| GET | `/api/phone_queue` | Show |
| POST | `/api/phone_queue` | Add |
| GET | `/api/phone_queue/category` | What that profile usually files this under, or "". |
| POST | `/api/phone_queue/change` | Asks the desktop to change or delete a transaction (phone_link/changes.py). |
| POST | `/api/phone_queue/due` | A repeating payment that is due: queue it, or not this month. |
| GET | `/api/phone_queue/file` | Get file |
| POST | `/api/phone_queue/file` | Seals the queue for the linked desktop. |
| POST | `/api/phone_queue/search` | Switches being found on or off. |
| POST | `/api/phone_queue/send` | Send |
| POST | `/api/phone_queue/{item_id}/remove` | Remove |

## `backend/app/api/recurring.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/recurring` | List recurring |
| POST | `/api/recurring/add` | One tap for an expected bill: a copy of its last payment (same description, type, category and account), dated today, for its usual amount. |
| POST | `/api/recurring/ignore` | "This doesn't repeat", or taking that back. |

## `backend/app/api/report.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/report` | The text of a GitHub issue with names hidden, for the person to read and send. |

## `backend/app/api/saved_views.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/saved_views` | List views |
| POST | `/api/saved_views` | Create view |
| DELETE | `/api/saved_views/{view_id}` | Delete view |

## `backend/app/api/savings_goal.py`

| Method | Path | What it does |
|---|---|---|
| DELETE | `/api/savings_goal` | Clear goal |
| GET | `/api/savings_goal` | Get goal |
| POST | `/api/savings_goal` | Set goal |
| GET | `/api/savings_goal/progress` | Progress |

## `backend/app/api/schema.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/schema` | The active profile's database as it really is on disk - tables, columns, row counts and links - compared against the models in code. |
| GET | `/api/schema/sheet` | The tabs of a profile's Google Sheet as they are now, and the tables in them. |

## `backend/app/api/sync.py`

| Method | Path | What it does |
|---|---|---|
| DELETE | `/api/sync/account_credentials/{role}` | Clear account credentials |
| POST | `/api/sync/account_credentials/{role}` | The account's writer or reader: every profile of the account uses it at once, in place of its own, and so do profiles added to it later. |
| POST | `/api/sync/close` | Sends every profile's unsent changes to its Sheet, answers how each went, then stops the app. |
| POST | `/api/sync/compact` | Cleans up blank rows and re-sorts the Transactions tab by date (newest first) immediately, without waiting for the next scheduled sync - this normally already happens as part of every sync cycle. |
| GET | `/api/sync/config` | Non-secret config for the Settings page - never returns the key content or file path themselves, just whether each key is there and whose it is (its service account's email, read from the key file itself, so it can't drift). |
| DELETE | `/api/sync/credentials` | Stops the active user's syncing: there is no default key. |
| POST | `/api/sync/credentials` | Saves a service account key file for the CURRENTLY ACTIVE user only, under data/credentials/<username>.enc, and points that user's own setting at it. |
| POST | `/api/sync/interval` | Overrides the sync interval immediately, no restart needed - persists to the DB so it survives one, and is separate from SYNC_INTERVAL_SECONDS in .env (which is just the fallback default when no override has been set). |
| GET | `/api/sync/logs` | Logs |
| POST | `/api/sync/now` | Sync now |
| POST | `/api/sync/off` | Switches this profile's sync off or back on (scheduler.set_off). |
| DELETE | `/api/sync/reader_credentials` | Clear reader credentials |
| POST | `/api/sync/reader_credentials` | The active profile's reader key: the linked phone reads this profile's Sheet with it (app/security/keys.py). |
| POST | `/api/sync/reorder_tabs` | Re-sorts the dated tabs' left-to-right order immediately, without waiting for the next scheduled sync - this normally already happens as part of every sync cycle. |
| POST | `/api/sync/sort_direction` | Sets which direction the Transactions tab is kept sorted in on every sync (and by the "Clean up and sort the Sheet now" button) - newest first (descending, the default) or oldest first (ascending). |
| POST | `/api/sync/spreadsheet_id` | Sets (or, given an empty string, clears) the Google Sheet this user syncs to. |
| GET | `/api/sync/status` | Status |
| POST | `/api/sync/tab_order_direction` | Sets which direction the dated (monthly period) tabs are kept ordered in, left to right, on every sync - newest first (descending, the default) or oldest first (ascending). |

## `backend/app/api/timings.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/timings` | App-wide, like the AI models: the admin profile, on the computer itself. |

## `backend/app/api/training.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/llm/training` | Get training |
| POST | `/api/llm/training/answer` | Answer |
| POST | `/api/llm/training/continue` | Go on |
| POST | `/api/llm/training/rules/copy` | To another profile of the same account. |
| GET | `/api/llm/training/rules/copy_to` | The account's other profiles, for the Copy rules list. |
| GET | `/api/llm/training/rules/file` | The rules in use, as a file for someone else's app: words and category names only, no transactions or amounts. |
| POST | `/api/llm/training/rules/file` | Take rules file |
| DELETE | `/api/llm/training/rules/{rule_id}` | Forget |
| POST | `/api/llm/training/start` | Start |
| POST | `/api/llm/training/stop` | Stop |

## `backend/app/api/transactions.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/transactions` | List transactions |
| POST | `/api/transactions` | Create transaction |
| POST | `/api/transactions/bulk` | Bulk create transactions |
| POST | `/api/transactions/bulk_delete` | Bulk delete transactions |
| POST | `/api/transactions/bulk_permanent_delete` | Bulk permanent delete transactions |
| POST | `/api/transactions/bulk_rename` | One new name for the ticked rows; with `remember`, later rows with any of their old names get it too (typed in, imported, from the phone). |
| POST | `/api/transactions/bulk_restore` | Bulk restore transactions |
| GET | `/api/transactions/days` | Spending per day for the Dashboard's calendar. |
| GET | `/api/transactions/frequent` | Quick add's favourites: what was entered at least three times in the last four months, the same way (description, type, category, account), most often first, with the latest amount. |
| DELETE | `/api/transactions/pending` | Bulk-deletes every transaction currently in pending/error sync state - registered before /{transaction_id} so "pending" isn't swallowed as an id. |
| GET | `/api/transactions/recurring_income` | One-click-away reminders for a recurring income (a monthly paycheck, say) that hasn't shown up yet this month - see TransactionRepository.missing_recurring_income for how "recurring" is recognized (by amount across 3+ distinct months, since the description itself is usually too irregular - "Paycheck September" vs "Paycheck August 2026 (credited ...)" - to normalize the way suggest_from_rules does for other recurring transactions). |
| POST | `/api/transactions/recurring_income/dismiss` | "Not this time" for one recurring_income() suggestion, for the CURRENT month only - see TransactionRepository.dismiss_recurring_income. |
| GET | `/api/transactions/rename_rules` | The names kept by bulk rename: an old name, as it was, and the new one. |
| DELETE | `/api/transactions/rename_rules/{rule_id}` | Later rows keep the name they come with again; renamed rows stay renamed. |
| GET | `/api/transactions/trash` | List trash |
| DELETE | `/api/transactions/{transaction_id}` | Delete transaction |
| PUT | `/api/transactions/{transaction_id}` | Changes a transaction. |
| DELETE | `/api/transactions/{transaction_id}/permanent` | Permanent delete transaction |
| POST | `/api/transactions/{transaction_id}/restore` | Restore transaction |
| POST | `/api/transactions/{transaction_id}/split` | One row into parts with their own categories, adding up to its amount. |
| POST | `/api/transactions/{transaction_id}/unsplit` | The original row back as it was; the other parts go to the Trash. |

## `backend/app/api/transfers.py`

| Method | Path | What it does |
|---|---|---|
| POST | `/api/transfers` | Mark |
| GET | `/api/transfers/candidates/{transaction_id}` | Candidates |
| POST | `/api/transfers/dismiss` | Dismiss |
| GET | `/api/transfers/suggestions` | Suggestions |
| POST | `/api/transfers/suggestions` | Transfers among the rows an import just added, whatever their dates. |
| DELETE | `/api/transfers/{transaction_id}` | Unmark |

## `backend/app/api/two_step.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/two_step/account/{name}` | Account status |
| POST | `/api/two_step/account/{name}/confirm` | Account confirm |
| POST | `/api/two_step/account/{name}/off` | Account off |
| POST | `/api/two_step/account/{name}/recovery` | Account recovery |
| POST | `/api/two_step/account/{name}/reset` | Forgot the password: a code from the app (or a recovery code) sets a new one. |
| POST | `/api/two_step/account/{name}/start` | Account start |
| GET | `/api/two_step/admin` | Admin status |
| POST | `/api/two_step/admin/confirm` | Admin confirm |
| POST | `/api/two_step/admin/off` | Admin off |
| POST | `/api/two_step/admin/recovery` | Admin recovery |
| POST | `/api/two_step/admin/reset` | Admin reset |
| POST | `/api/two_step/admin/start` | Admin start |

## `backend/app/api/update.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/update` | Update status |
| POST | `/api/update` | Install update |
| POST | `/api/update/check` | "Check for updates": asks GitHub now, not at the next look. |

## `backend/app/api/usage.py`

| Method | Path | What it does |
|---|---|---|
| DELETE | `/api/usage` | Reset |
| GET | `/api/usage` | Most opened first. |
| POST | `/api/usage/page` | Visited |

## `backend/app/api/users.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/users` | List users |
| GET | `/api/users/stats` | Admin view: per-user disk usage and transaction count, plus top-level totals - each user's count comes from a throwaway session against their own file, not the currently active one. |
| GET | `/api/users/tab` | For a tab of this computer's browser that hasn't opened a profile yet: a token for the profile it shows now, so it stays there. |
| DELETE | `/api/users/{username}` | Delete user |
| POST | `/api/users/{username}/activate` | Activate user |
| POST | `/api/users/{username}/rename` | Changes only the display name - the underlying db_file is an opaque identifier (see create_user() above) that never changes, so this is a pure registry edit, no file touched. |
| POST | `/api/users/{username}/set_password` | admin's own password: a profile logs in with its account's. |
| PUT | `/api/users/{username}/tags` | Free-form organizational labels only (e.g. |

## `backend/app/api/wifi_sharing.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/wifi_sharing` | Get status |
| PUT | `/api/wifi_sharing` | Saved now; it takes effect at the next start. |
| POST | `/api/wifi_sharing/restart` | Restart |

## `backend/app/api/yearly.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/yearly` | Each yearly payment as a fund: what to set aside a month, and the total a month. |
| POST | `/api/yearly` | Adds a yearly payment by hand: its name, amount and the day it is due. |
| GET | `/api/yearly/targets` | Save-up targets: each one's month share and how far along it should be by now. |
| POST | `/api/yearly/targets` | Something to save up for by a month: a laptop by June. |
| DELETE | `/api/yearly/targets/{item_id}` | Removes a save-up target. |
| DELETE | `/api/yearly/{item_id}` | Removes a yearly payment added by hand. |

## `backend/app/main.py`

| Method | Path | What it does |
|---|---|---|
| GET | `/api/capabilities` | What the login screen may know before anyone has logged in. |
| GET | `/health` | "home": which copy answers (core/config.home_id), for the installed app's launcher. |
