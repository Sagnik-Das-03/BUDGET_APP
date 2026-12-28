# Setting up Google Sheets sync

The app needs its own Google Cloud service account, scoped only to Sheets/Drive,
so it never touches the broad `idenza-vm` compute credential. This takes about
5 minutes.

## 1. Create (or pick) a Google Cloud project

1. Go to https://console.cloud.google.com/
2. Use an existing project, or click **New Project** (top bar) and name it
   something like `budget-tracker`.

## 2. Enable the two APIs the app needs

1. In the left sidebar: **APIs & Services > Library**
2. Search for **Google Sheets API** → click it → **Enable**
3. Search for **Google Drive API** → click it → **Enable**
   (Drive is only used to share the spreadsheet with your account after the
   service account creates it - the app never reads your other Drive files;
   its OAuth scope is `drive.file`, which only grants access to files the app
   itself created or that you've explicitly shared with it.)

## 3. Create the service account

1. **APIs & Services > Credentials**
2. **+ Create Credentials > Service account**
3. Name it `budget-tracker-sync` (or similar) → **Create and Continue**
4. **Skip** the optional "grant this service account access to project" step -
   it doesn't need any project-level IAM role, only the two API scopes above.
5. **Done**

## 4. Create and download its key

1. Click the new service account in the Credentials list
2. **Keys** tab → **Add Key > Create new key**
3. Choose **JSON** → **Create** - a `.json` file downloads

## 5. Wire it into the app

In the profile it belongs to, open **Settings > Google Sheets sync** and upload
the JSON file as its **Writer key**. It's stored encrypted, for that profile
only, and you can delete the download afterwards. On Windows the key that
encrypts it is itself kept in Windows' protected store, so a copy of the data
folder can't open it on another computer or Windows user. A **locked**
backup carries that key inside its lock, so restoring one on a new computer
just works; after restoring an **unlocked** backup there, upload the keys
again and link the phone again (the restore says so). There is no default key: a
profile without a writer key doesn't sync.

**One key for a whole account:** on the **Account** page (left menu, or
the settings icon by the account name in the profile switcher), upload it as the **Writer**
under **Google keys** instead. Every profile of that account
uses it straight away, in place of its own, and so does a profile added
later; replacing it changes all of them at once. Share each of those
profiles' spreadsheets with its email as **Editor**. Removing it leaves them
with no writer key. Account keys are set on this computer only.

Note the service account's email - it's shown there, and it's the
`client_email` field in the JSON file, something like
`budget-tracker-bot@your-project.iam.gserviceaccount.com`.

## 6. Create the spreadsheet yourself and share it

**Important:** on a personal (non-Workspace) Google account, a service account
has no Drive storage of its own - it can read/write files it's given access to,
but it can't create new files. So instead of letting the app create the
spreadsheet, create it yourself:

1. Go to https://sheets.google.com and create a new blank spreadsheet, named
   e.g. "Budget Tracker"
2. Click **Share**, paste in the service account's email from step 5, give it
   **Editor** access, and uncheck "Notify people" (it's a bot, not a person)
3. Copy the spreadsheet ID out of its URL:
   `https://docs.google.com/spreadsheets/d/`**`THIS_PART`**`/edit`
4. Enter it in **Settings > Google Sheets sync**, in the profile it belongs
   to. Each profile has its own Sheet; there is no default one.

## 7. Run a sync

Start the app (`run.bat`), open **Settings**, and confirm "Credentials: ✓
configured" and a spreadsheet ID is set. Click **Sync Now** on any page, or
wait for the next automatic cycle. Open **Sync Logs** (top right) for the result -
errors there are self-explanatory (e.g. it'll tell you directly if the sheet
isn't shared with the service account yet).

## Rotating or revoking the key later

If the key is ever exposed: **APIs & Services > Credentials**, open the service
account, **Keys** tab, delete the old key, create a new one, and upload it in
Settings where the old one was.
Deleting the key immediately revokes it - no separate "disconnect" step needed.

## The phone app's keys

The phone only reads, so it gets **reader** keys, never a writer: a lost phone
can never change your Sheets. For each profile, repeat steps 3 and 4 with
another name (e.g. `budget-tracker-phone`; one reader may serve several
profiles), share that profile's spreadsheet with its email as **Viewer**, and
upload it in that profile's Settings as its **Reader key**, or once as the
**Reader** on the **Account** page for every profile of the account (shared as **Viewer**
with each of their spreadsheets). Profiles of other accounts are never
touched.

The desktop hands the reader keys to the phone when it's linked over Wi-Fi,
inside the link's own encryption; nothing is copied to the phone by hand. The
phone keeps them encrypted. See [the phone app](../../docs/phone.md).
