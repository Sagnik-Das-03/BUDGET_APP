# Installing Budget Tracker

For Windows 10 or 11 (64-bit). You need nothing else: no Python, no Google
account, no administrator password.

1. **Download**
   [BudgetTracker-Setup.exe](https://github.com/Sagnik-Das-03/budget-tracker/releases/latest/download/BudgetTracker-Setup.exe).
2. **Open it.** Windows may show a blue box, "Windows protected your PC". It does
   that for programs that haven't paid for a certificate. Choose **More info**, then
   **Run anyway**, but only if you downloaded it from the link above.
3. **Type your name.** Tick *Show me around with made-up data* to look around first:
   that goes in a profile of its own, apart from yours.

The app opens in your browser. Next time, open **Budget Tracker** from the Start menu.

## Already using a copy run from the code

`py scripts/copy_data_out.py --install`, from the code folder with that copy
closed, copies its data, settings and AI models to the installed app's own
folder (`%LOCALAPPDATA%\BudgetTracker`), checks every file, then installs the
newest release and opens it. Nothing in the code folder is changed or
deleted: remove `backend\data`, `backend\.env` and `backend\models` yourself
once the installed app shows everything. It refuses while either copy runs,
and if the installed app already has data.

Removing the installed app (Windows' *Apps*) deletes that folder, data and
all: make a backup first.

## First things to do

- **Import** a bank statement (CSV, Excel or PDF), or add a transaction on **Transactions**.
- The amounts start hidden: **Show numbers**, at the top of the Dashboard, shows them.
- Set a password in **Account settings** if others use your computer. Until then the
  password is empty. On the same page you can turn on **two-step login**: a code
  from an authenticator app on your phone after the password. With it on, *Forgot
  password?* on the login screen sets a new password with a code, on this computer.
- Google Sheets is optional and takes longer to set up:
  [Connecting Google Sheets](../backend/docs/service_account_setup.md).

## Good to know

- **Starting it** from the Start menu opens a **Starting Budget Tracker** page at
  once; the app opens there by itself when it's ready. If it's already running,
  the app opens straight away.
- **Closing the browser doesn't stop it.** It keeps running quietly. To stop it,
  use **Sync and close** on the *All profiles* page. Each profile is synced with its
  Sheet first (new rows come in, your changes go out) and the page shows how each
  one went; rows changed both in the app and in the Sheet are kept for the
  Conflicts page. When the page says **Budget Tracker is closed**, it has stopped.
  If a Sheet couldn't be reached, you choose: keep it open to try again, or close
  anyway (the changes go the next time it starts).
- **A new profile with a Sheet that already has rows** takes them in at its first
  sync. Google's empty "Sheet1" tab is removed once the app's own tabs are there.
- **Other devices on your Wi-Fi** can open it once admin switches on **Admin >
  Wi-Fi sharing** and presses **Restart now**; the tab shows the address and a QR
  code. Each person logs in with their own account and password.
- **Your data** is in `%LOCALAPPDATA%\BudgetTracker` on your computer. Nobody else
  can see it, and nobody can get it back for you: copy that folder now and then, or
  set a backup drive on the admin page.
- **Updating:** when there is a newer version, the app says so on the login screen and at the bottom of the
  menu. Press **Update**: it closes for a moment and comes back by itself. Your data
  stays. Before closing it sends the open profile's changes to its Sheet; the other
  profiles' go out right after it comes back. Opening a newer setup file does the same. The app asks GitHub every few hours
  and sends nothing about you; `CHECK_FOR_UPDATES=false` in
  `%LOCALAPPDATA%\BudgetTracker\.env` stops it.
- **Removing:** Windows Settings > Apps > Budget Tracker. It removes the program
  and its data in the folder above, after asking. A backup on another drive and
  your Google Sheets are not touched. Updating never removes anything.
- **The local AI** (Ask, Quick add, AI categories) needs its models, which are
  too big for the setup file, and the app comes with none. Log in as admin,
  and on the Admin page under **AI models** add any LiteRT-LM model (a
  `.litertlm` file): upload one you have, or paste its Hugging Face download
  link. Each is named after its file, with its SHA-256 shown so you can check
  it. Then, on the same card, choose which model each feature uses. A feature
  with no model chosen stays off, greyed out with a note.

## If it doesn't start

It says why in a small window. "Another program already uses port 8100": close that
program, or change `APP_PORT` in `%LOCALAPPDATA%\BudgetTracker\.env`. Anything else is
at the end of the newest `app-` file in `%LOCALAPPDATA%\BudgetTracker\data\logs`.

## How the setup file is made

`installer/build.py` puts the app, the built website and a Python of its own together,
and `installer/budget-tracker.iss` makes one file of it. GitHub does both, then installs,
uses, updates and removes the result on a clean Windows
(`.github/workflows/installer.yml`). Publishing a release attaches the file to it:
`tools.bat` > *7 Publish to GitHub* (`scripts\release_windows.bat`), run on a tagged
commit, does that, waits for GitHub and shows the link to send.
