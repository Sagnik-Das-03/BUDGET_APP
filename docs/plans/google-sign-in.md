# Plan: Google sign-in

**Status: step 1 built for the desktop (December 2026), as a choice per
account.** When admin makes an account it picks how that account's profiles
reach Google Sheets, once: **Service account key** (as before) or **Sign in
with Google**. Admin uploads the sign-in client (a Google Cloud "Desktop app"
client) on the Admin page; a sign-in account's owner signs in on Account
settings, on this computer, and every profile gets a new Sheet in their Drive,
filled from the app at the next sync. Each new Sheet is shared read-only with
the account's view-only key (set on the same page), so phones keep reading
with it. The desktop part was tried for real on 2026-12-27 with a test Google
account in a throwaway copy: sign-in, a new Sheet, and the first sync all
worked. Step 3 is built too: the phone can sign in with Google itself and
reads with it any profile the desktop sent no view-only key for (Settings >
Google; it finds its Sheets in the list the desktop link sends, not through a
Drive folder). Tried on a real phone in a throwaway copy with a test Google
account: the signed-in phone read the desktop's Sheet (open question 4: yes).
Step 4 is built as the *phone inbox Sheet*, for service account keys too (see
below), and worked on that phone over mobile data. Not built yet: step 2, and "Use my own
Google client" per person (admin's client is the one used). An account can switch between a key and the sign-in later, both ways:
[switching](switch-google-way.md).

## Why

Syncing today needs a Google Cloud service account, a key file, and each
spreadsheet shared with it by hand
([Connecting Google Sheets](../../backend/docs/service_account_setup.md)). That
is fine once, for one technical owner, and too much to ask of family and
friends. With sign-in, a person presses **Sign in with Google**, picks an
account, and the app creates and syncs its own spreadsheets.

It changes nothing for someone who already has the service-account setup
working, which is why it waits until it is needed.

## Decisions

- **Permission:** the desktop asks only for `drive.file`, Google Drive access
  to the files this app creates. It cannot see anything else in the account.
- **Move to new sheets.** `drive.file` cannot reach the sheets made by hand
  before, so the first sign-in creates new ones and copies the data in from the
  database. The old sheets are left as they are, as a backup.
- **Everyone's sheets in their own Drive.** One sign-in client, from the
  owner's Google Cloud project, is used by everybody; each person signs in with
  their own Google account and their sheets are created there. The owner never
  sees anyone else's data: there is no server in between.
- **The app is published "In production"** in Google Cloud. Left in Testing,
  only listed test users can sign in and Google ends each sign-in after 7 days.
- **Only `admin` can let two app accounts share one Google account.** Otherwise
  each app account signs in itself, so no account can put sheets into another
  person's Drive.
- **Each phone uses one of two ways**, chosen on the phone:
  - **View-only key** (the service account, as today): strictly view-only, and
    only the sheets shared with it. The owner's phone stays on this.
  - **Sign in with Google**: easy, for family. Google has no "view these
    sheets only" permission, so this one could technically edit the app's
    sheets; the phone's code never does.
- **Phones add through an inbox spreadsheet**, never into the real sheets,
  with either way: one per account. The desktop link, QR and queue file stay,
  for accounts without one.
- **Two ways to run it, both supported:**
  - *As it comes* (most people): the installer and releases carry the owner's
    sign-in client, so nobody else touches Google Cloud. Their data still
    lives only on their own computer, phone and Drive.
  - *Fully their own*: Settings > Google > **Use my own Google client** takes
    a client file they made in their own Cloud project (same steps as below),
    and nothing of the owner's is involved. They can also build the app from
    the public code.

## The work: four pull requests, about 5-6 days

### 1. Desktop sign-in and the move (about 2 days)

- Settings > Google > **Sign in with Google** (OAuth, Desktop client). The
  token is stored encrypted, like the service-account key today, one per app
  account.
- The first sign-in creates `Budget Tracker / <account> / <profile>`
  spreadsheets, fills them from the database, and switches the profile over.
  Old sheets: renamed "(old) ..." and no longer synced.
- Each new sheet is shared view-only with the phone's service account, and the
  viewer manifest is updated, so phones keep working before step 2.
- Admin can point a second app account at an existing Google sign-in.
- The service-account route stays for one version, as a way back.
- Settings > Google > **Use my own Google client**: replaces the built-in
  client with one the person made themselves (stored encrypted, like the
  token).

### 2. View-only key phones find their sheets themselves (about 0.5 day)

- The desktop tags the sheets it creates (Drive `appProperties`); the phone
  lists the files shared with its service account that carry the tag.
- The phone tells the desktop its service account's address when they link,
  so the desktop knows whom to share new sheets with.
- Retired: the viewer manifest spreadsheet and `VIEWER_MANIFEST_SPREADSHEET_ID`.

### 3. "Sign in with Google" on the phone (about 1-1.5 days)

- The phone's Google key row becomes a choice: Sign in with Google, or
  View-only key. Android's own account picker; no typing.
- Needs an **Android** OAuth client in the same Cloud project, made from the
  package name `com.sd.budgetdashboard` and the signing key's SHA-1. Every copy
  of the app is signed with that key, so the same client works for everyone.
- The phone finds its sheets through the account's `Budget Tracker` folder.

### 4. The phone inbox Sheet (built, for both ways)

- One Sheet per app account, tab `Inbox`. The phone appends a row per entry
  (id, account, profile, its Sheet, the transaction) when it sends, and on
  every refresh. Account settings > Phone > *Phone inbox Sheet*.
- Sign in with Google: *Make the inbox Sheet* makes it in that Drive and
  shares it as Editor with the phone's view-only key, if one is set.
- Service account key: Google gives service accounts no Drive space, so the
  person makes an empty Sheet, shares it as Editor with both keys and pastes
  its link; the app checks both can write. The reader key can then write to
  this Sheet only, still view-only everywhere else.
- The desktop reads it every minute: new rows join the Phone queue with the
  usual checks, only for that account's own profiles (others are declined).
  The answer goes back on the row, and the phone closes its entry from it.
  *Accept automatically* adds them without asking, except likely duplicates.
- Works over any network, with no desktop link. The phone learns the Sheet's
  id over the desktop link; a signed-in phone also finds it by its name
  (exactly one match with the inbox tab, or none), so it needs no Wi-Fi
  contact at all. *Stop using it* renames the old Sheet.

## Setting it up in Google Cloud (owner, once, about 15 minutes, free)

1. In the Cloud project, enable the **Google Sheets API** and the **Google
   Drive API**.
2. Google Auth Platform > Get started: app name *Budget Tracker*, a support
   and contact email (shown to everyone who signs in, so a separate address is
   a good idea), audience **External**.
3. Data access: add the `drive.file` scope.
4. Audience: **Publish app**.
5. Clients: create a **Desktop app** client and download its file. For step 3
   of the work, also an **Android** client.

## Open questions

These could change the plan:

1. **Who runs the desktop for family?** Either their accounts live on the
   owner's PC (their sheets in their own Drive, but their data also in the
   owner's database), or each runs the desktop app, which in practice needs the
   Windows installer first: `run.bat` needs Python and Node installed.
2. ~~The client file and a public repository~~ - decided: the owner's client
   file is never committed (a public repo gets it flagged, and possibly
   disabled, as a leaked Google secret). It goes only into the installer and
   releases; anyone running from source, or not wanting to trust it, uses
   **Use my own Google client**.
3. **Signing in from another device.** Google's desktop sign-in returns to
   `127.0.0.1` on the PC, so it fails when the desktop app is open in a
   phone's browser over Wi-Fi. Allow sign-in only on the PC, or use Google's
   "enter a code on another device" sign-in, which allows `drive.file`.
4. ~~Can the Android client read the desktop client's files?~~ - yes, tried
   on a real phone: `drive.file` access is shared by the clients of one Cloud
   project, so the signed-in phone reads the Sheets the desktop made.

To settle while building:

5. Renamed profile: rename its sheet. Deleted profile: keep the sheet, stop
   syncing it.
6. ~~Queue sheet~~ - built: ids make accepting twice harmless; two phones
   append, so both land; an offline phone keeps entries and posts them on its
   next refresh. Answered rows stay in the Sheet (a history the person can
   clear by hand).
7. When a sign-in stops working (access removed, or about 6 months unused),
   sync pauses with a clear "Sign in again", rather than failing quietly.
8. Google's request limits are per project, shared by everyone using the
   client: plenty for family use, but phones should read all their sheets in
   one batch request, not one per sheet.
9. Trying it for real needs a separate test Google account used with the
   `demo` app account, never a real account's sheets.

## Trust

The goal is an app other people use, and people are rightly wary of handing
their money data to someone else's app. What earns that trust, most of which
this design already gives:

- **Their data never passes through the owner.** No server: each person's
  data is on their own computer and phone and in their own Google Drive.
  This also answers open question 1 in favour of everyone running their own
  desktop app, not their accounts living on the owner's PC.
- **The narrowest permission, stated by Google itself.** The sign-in screen
  says the app can see only files it creates; nothing else in their Drive or
  Gmail.
- **They can leave at any time and keep everything.** Their data is ordinary
  Google Sheets in their own Drive; one click in their Google account cuts the
  app off.
- **Nothing hidden.** The code is public, there is no tracking or analytics,
  the AI runs on the device, and nothing is sent anywhere but Google Sheets.
- **Signed releases.** Phone updates are signed with one key and checked
  against GitHub's checksum (already built).

Still to do before strangers, not only family, use it: a plain-language privacy
page ("what this app can see, and where your data lives"), Google's free brand
verification so the sign-in screen shows the app's name without warnings, and,
for the Windows installer, a code-signing certificate (paid) so Windows doesn't
call it unsafe.

## Roadmap: from "a developer can set it up" to "anyone can"

What someone else has to do today: install Python, Node and Git, run
`run.bat`, set up `admin` and their account, then the whole Google Cloud
service-account setup (a robot per computer and per phone, sharing each sheet,
a manifest sheet, `.env`), then install the phone app. Only a developer gets
through that. In order:

1. **Windows installer** (about 1.5-2 days, planned separately): one setup
   file instead of Python, Node, Git and `run.bat`.
2. **Google sign-in**, this plan, including *Use my own Google client* (about
   5-6 days): no Google Cloud for anyone but the owner.
3. **First-run guide and a privacy page** (about 1 day): the app walks a new
   person through `admin`, their account and their first profile, and says
   plainly what it can see and where their data lives.

About 8-9 days in all. The phone needs nothing more: it installs once and its
signed updates come from GitHub.

## Related

- [The phone app](../phone.md): the view-only key, linking, the queue.
- [Design notes](../design.md#where-data-goes): how sync works today.
- A proper Windows installer (planned separately) is likely needed first if
  family members run the desktop themselves (open question 1).
