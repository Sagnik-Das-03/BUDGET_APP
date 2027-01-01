# The phone app

The Android app hosts the same dashboard on your phone, view-only, for any
device on your Wi-Fi. It reads each Google Sheet with that Sheet's own key,
which can only view it. The one thing you can add there is its queue.

## Setup

1. Create reader service accounts (steps 3-4 of
   [Connecting Google Sheets](../backend/docs/service_account_setup.md)).
2. Share each profile's spreadsheet as **Viewer** with its reader.
3. In each profile's Settings on the desktop, upload its **Reader key**.
4. No key is copied to the phone or built into the APK: the desktop sends the
   reader keys when you link the phone over Wi-Fi (step 6).
5. Build the APK: `tools.bat` > *4 Install on the phone*
   (`scripts\install_phone.bat`, also installs it on the phone connected by
   USB, keeping its data), or open `android/` in Android Studio, or run
   `.\gradlew.bat assembleRelease --no-daemon` from there. All of them rebuild the frontend
   and copy it and `backend/app/` in first, so the phone is always built from
   the current code. `install_phone.bat` installs the signed release build,
   the same one GitHub carries (see [Updates](#updates)).
   Each release build opens its own APK and searches it for keys and private
   data (`scripts/check_apk.py`): one that holds any is deleted and the build
   stops.
6. Install it if you haven't yet, unlock it (biometric/
   PIN), link it to the desktop (it then gets your account's profiles and
   their reader keys, nothing of other accounts), start the server, then visit `http://<phone's LAN IP>:8000`
   (shown with a Copy button) from any device on the same network and log in
   to the same account as on the desktop. That's the only password: there's
   no separate one for the Wi-Fi. Onboarded profiles show up automatically
   within a minute.

**An account that signs in with Google** on the desktop needs no reader
service account: the desktop shares its Sheets with the account's view-only
key if one is set, and otherwise the phone signs in itself. On the phone,
Settings > Google > **Sign in with Google**, with the Google account that
signed in on the desktop. It reads only, and only the Sheets the app made.
This needs an **Android** client in the same Google Cloud project as the
desktop's sign-in client (package `com.sd.budgetdashboard` and the signing
key's SHA-1); without it the phone says so.

To try the phone's version without a phone (made-up data, no Google account):
`python tests/android_host.py 8123 <an empty folder>` from `backend`, then open
`http://127.0.0.1:8123` (account `Asha` / `asha-pw`,
admin `admin-pw`). Type `on`, `yes` or `off` and Enter in its window to press
the phone app's Desktop buttons.

## Updates

After the first install, the phone updates itself from GitHub: no cable.

- `tools.bat` > *5 Publish to GitHub* (`scripts\release_phone.bat`), run on a
  tagged commit after the tag is pushed, builds
  the signed app and attaches it to that tag's GitHub release as
  `budget-tracker-v<version>-<number>.apk`. The number is the commit count and
  rises with every version.
- The app checks the newest release when you open it, at most every six hours,
  or when you press **Check** on its App version card. When it's newer, an
  **Update available** card downloads it, checks it against GitHub's checksum
  and hands it to Android, which shows its own Install screen. The first time,
  Android asks you to allow installs from Budget Tracker.
- Your data stays. The server stops while Android replaces the app; open it
  again afterwards.

**The signing key.** Android installs an update only if it's signed with the
same key as the app already on the phone. The key and its password are in
`%USERPROFILE%\.budget-tracker-signing\` (or `BUDGET_SIGNING_DIR`), never in
the repo. **Back up that folder** somewhere safe and private: without it, no
new version can replace the app, and the only way back is to uninstall it,
which erases the accounts, the desktop link and the Google keys on the phone.
Builds without the folder use Android's own debug key, and release builds stop
with a message.

To try an update without publishing one, build two copies for an x86_64
emulator, `-Pabi=x86_64 -PupdateUrl=http://127.0.0.1:8765/latest.json` with
`-PversionCode=900` and then `901`. Serve the second one and a `latest.json`
shaped like GitHub's answer (`tag_name`, and `assets` with `name`,
`browser_download_url`, `size`, `digest`) from that port, run
`adb reverse tcp:8765 tcp:8765`, install the first one and open it.

## The app's own screen

Start and stop the server, see its address and uptime (also in the notification,
which has its own Stop button), and:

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
  the phone and reads it all again. The Google keys stay,
  and nothing is deleted if Google can't be reached.
- *Theme* (the icon at the top) - System, Light or Dark for this screen. It
  follows the phone until you pick one. The dashboard has the same three
  choices, top right, kept per browser.
- *Security* - whether the phone holds the Google keys. They come from the
  linked desktop, one reader per Sheet of the phone's accounts, and are
  encrypted by the phone's keystore (`KeyVault.kt`). Unlinking drops them,
  and the profiles with them.

## Queue on the phone, accept on the desktop

Note down a transaction on the phone's *Queue* page, for any profile of your
account. When both are on the same Wi-Fi, send it to the desktop, which asks
before adding anything.

1. **Link them, once.** On the desktop open *Phone* and press *Link with a QR
   code*; in the phone app tap *Scan QR code* under Desktop. Both show a
   6-digit number: if it's the same, press *Linked* on the desktop. No network
   needed, so it works on a Wi-Fi that keeps devices apart (then send the queue
   as a file, below). The code is only shown for 5 minutes: anyone who sees it
   could link instead. With two-step login on, the desktop asks for a code
   from your authenticator app first.
   Or, on a Wi-Fi where they can see each other: start the server in the phone
   app and tap *Link a desktop*, press *Look for phone* on the desktop, pick it,
   and check both show the same number.
2. **Later on**, press *Look for desktop* on the phone (app or Queue page) and
   *Look for phone* on the desktop. Once they're connected, tap *Send*.
3. The desktop shows what arrived, from all profiles of the logged-in account:
   *Accept*, *Decline* or *Review* (where you can change the category). Accepted
   ones are saved in their own profile and synced to its Sheet, also when that
   profile isn't the open one.

**Changing or deleting a transaction from the phone.** On the phone's
*Transactions* page, the pencil next to an amount asks the desktop to change
its date, description, amount or category, or to delete it. The request
waits in the queue and travels like any queued one (Wi-Fi, a file, or the
inbox Sheet). The desktop lists it under *Changes asked for on the phone*,
showing before and after, and always asks first: *Accept all* and the inbox
Sheet's automatic accept leave changes out, and a delete asks once more. If
the transaction was changed on the desktop since the phone's last refresh,
the desktop shows what it is now, and you choose. Splits and transfers can
only be changed on the desktop. An older desktop declines a change rather
than adding it as a new transaction (`backend/app/phone_link/changes.py`).

Helpers along the way:

- **Due now** lists what usually goes out or comes in by now and isn't in this
  month yet: rent, salary, bills (found the same way as the desktop's
  *Recurring* page). *Add* queues it dated today with its usual amount and
  category; *✕* hides it until next month. Anything marked "doesn't repeat" on
  the desktop stays out.
- **The category fills itself in** from what that profile filed the same
  description under before. Failing that, from the words the desktop's AI
  learned for that profile ("petrol" is Transport): a linked desktop sends
  them to the phone, only for the accounts on the phone, and only the words
  and category names. Unlinking removes them. Choosing one yourself always wins.
- **Quick add** skips the dashboard: an *Add expense* tile in the phone's quick
  settings opens a small form over whatever you're doing, with the server off
  too. Switch on the accounts it may add to in the app's *Quick add* card
  first; the form changes between them with a tap. It opens without your
  fingerprint, so it shows only those accounts' profile and category names,
  never amounts, and can only add to the queue. A locked phone has to be
  unlocked first.
- **One line is enough.** Quick add opens on a single box: type `chai 20`,
  `uber 245 yesterday`, `+5000 freelance` or `rent 15k 1/12` and it fills in
  the amount (the last number; `+` is income, `k` is thousand), the date
  (today, yesterday, a weekday or d/m) and the description. The fields below
  show what it read and can still be changed. Enter adds it.
- **Transfers too.** *Transfer* in quick add moves money from one of the
  account's profiles to another: choose *From* and *To*. When you accept it on
  the desktop, both sides are made and marked as a transfer (Moved out and
  Moved in), but only if the desktop's own list has both profiles in the same
  account and they keep the same currency.
- **A home-screen widget**: long-press the home screen, *Widgets*, *Budget
  Tracker*, *Quick add*. Tap the bar for an expense or *+ Income* for income;
  Quick add opens with the keyboard up. Like the tile it shows no data.
- **Possible duplicates are marked** on the desktop: same type and amount, two
  days apart at most, in the same profile. It's a warning; you can still accept.
- **An evening reminder** on the phone, between 8 and 9 pm, if something hasn't been
  sent yet. It works with the server off. To switch it off: Android's settings
  for this app, *Notifications*, *Queue reminder*.
- **A morning reminder** at about 9 am lists the bills due today or tomorrow, in
  any of your profiles, and ones whose day has passed without them: "Flat rent,
  ₹15,000, due today". They come from what repeats (the *Recurring* page): bills
  only, not savings or income. The phone works them out each time it refreshes,
  so the reminder needs no connection; one not seen for two days isn't repeated
  from old data. To turn it off alone: Android's settings for this app,
  *Notifications*, *Bill reminder*.

How it's kept safe (`backend/app/phone_link/`):

- **Off unless you switch it on.** Nothing looks, listens or answers otherwise.
  It switches itself off after about 5 minutes without activity.
- **The desktop always calls the phone**, so it never has to be open to your
  network.
- **Encrypted with keys only those two have**, agreed while linking. The same
  number on both screens means nobody sat in between. The key is stored
  encrypted on both; either side can *Unlink*.
- **Each exchange uses the [Noise protocol](https://noiseprotocol.org)**
  (`Noise_NNpsk0_25519_AESGCM_SHA256`, `app/phone_link/noise.py`): the link's
  key proves both sides, and fresh X25519 keys make new encryption keys every
  time. Someone who records the Wi-Fi and later gets hold of the link's key
  still can't read what was sent. Each handshake carries one message and its
  answer, so neither can be sent again. A phone app from before Noise keeps
  the old way (AES-256-GCM with the link's key) until it's updated, then moves
  over by itself, without linking again; from then on that link takes nothing
  else.
- **The phone's Google keys stay view-only.** Only reader keys cross the link,
  sealed like everything else on it.
- **A phone belongs to accounts.** The account that links it is written into
  the link, and only that account's profiles, password and reader keys go to
  the phone (`app/security/keys.py`'s `for_phone`). Another account logs in on
  the desktop and presses *Add my account to this phone* on the *Phone* page;
  *Take my account off* removes its profiles and keys from the phone again.
  Nobody can add another account. A profile made since the last exchange shows
  as "not on it yet" until the phone connects. The phone shows only those
  profiles, and deletes its copy of any other: until the desktop has sent the
  list (a link made before v1.45 has no account in it, so add yours), and
  after unlinking, it shows none. The queue never touches a Sheet:
  the desktop adds the transaction, and the phone sees it on its next refresh.
- **Nothing is added twice or lost** if the connection drops halfway: each entry
  has its own id, and stays open on the phone until the desktop's answer arrives.

Not found? Guest networks and some routers keep devices apart. Use *Enter its
address* on the desktop with the address the phone app shows.

Up to 10 phones can be linked to one desktop, each with its own accounts:
*Link another phone* on Account settings adds one and never replaces another.
Unlink on a phone other accounts also use only takes your account off it; the
phone is unlinked when the last account leaves.

### Without the Wi-Fi: the phone inbox Sheet

Set it up once and the phone sends over the internet, anywhere, with no Wi-Fi
link: Account settings > Phone > *Phone inbox Sheet*, one Sheet for all the
account's profiles.

- **Sign in with Google:** *Make the inbox Sheet*. It's shared with the
  phone's view-only key if one is set, so a phone without Google sign-in can
  add to it too.
- **Service account key:** make an empty Sheet in Google Sheets, share it as
  *Editor* with the writer's and the reader's address (shown above it), and
  paste its link. The reader key can then write to that Sheet, nothing else.

The phone learns which Sheet it is the next time it meets the computer on the
Wi-Fi. A phone signed in with Google doesn't have to: it finds the Sheet by
its name ("Budget Tracker - *account* inbox") on its next refresh. Google
lets it see only Sheets this app made, and it uses one only if exactly one
has the inbox tab. *Stop using it* renames the old Sheet, so it isn't found
again. The phone's *Send* then works anywhere; its entries also go up on every
refresh. The desktop reads the Sheet every minute and they wait in the Phone
queue as usual, with the same checks, and only for this account's own
profiles. Turn on *Accept phone entries automatically* to add them without
asking: one that looks like an entry already there still waits. The answer
goes back on the row and the phone closes the entry. The desktop has to be
running to read it; until then entries just wait in the Sheet.

### When the Wi-Fi keeps them apart: send it as a file

Some Wi-Fi (flats, offices, guest networks) never lets two devices talk. Then:

1. On the phone's *Queue* page tap *Send as a file* and pick WhatsApp, mail,
   Bluetooth or anything else in the share menu. Send it to yourself.
2. On the desktop, save the file (`budget-queue-….btq`) and choose it under
   *Import a file from the phone* on the *Phone* page.
3. Answer what arrived as usual, for all profiles of the account.

- **Locked for your desktop.** Sealed with the link's own key (AES-256-GCM),
  so WhatsApp, Google or anyone who gets the file can't read it, and the
  desktop refuses it if one byte changed, or if it came from another phone or
  an older link. The phone has to have been linked once, on a Wi-Fi or the
  phone's hotspot.
- **Nothing twice.** Opening a file again, or a newer file that repeats what
  an older one had, adds nothing that already arrived or was answered.
- **The phone hears no answer to a file.** Its entries show *Sent as a file*
  and close by themselves once they turn up in their profile after the next
  read of the Sheet, or when the two meet on a Wi-Fi. Declined ones stay
  until you remove them. A file always carries everything not yet answered,
  so sending another one is safe if the first got lost.

## How it works

The Android app hosts the SAME backend (`backend/app/`, copied in as-is by
every Gradle build - see `syncBackend` in `android/app/build.gradle.kts`) and the SAME frontend (`frontend/dist`) as the desktop
app - Android is a second *host* for identical application code, not a
second implementation. What differs is entirely how that one codebase is
configured at startup (`android/app/src/main/python/server.py`), never a
branch inside the application code itself:

- **One frontend, capability-gated at runtime.** `frontend/src/lib/
  useCapabilities.ts` reads a `read_only` flag off `/api/sync/config` (now
  literally `settings.read_only_mode`). The phone has the desktop's login
  screen, profile switcher, Dashboard, Transactions, All profiles, Recurring,
  Compare, Trash, Settings and Sync logs, plus its own Queue page. It leaves
  out anything that writes (Import, Conflicts, Transfers, Account, every edit
  control), the local-AI features, and Admin and Docs, which stay on the
  desktop. No second build, no duplicated components.
- **One file says what each version shows.** `backend/app/core/features.yaml` has a
  desktop and an android switch per feature (Compare, Trash, AI, Admin...),
  plus the server routes that belong to it. The app won't start if a listed
  route doesn't exist, so a typo can't leave a feature open.
  Restart the desktop app, or rebuild the phone app, after changing it. The
  server refuses a switched-off feature too, it isn't just hidden.
- **One thing can be added on the phone: its queue.** See "Queue on the phone,
  accept on the desktop" above.
- **The same login, per browser.** `viewers.py` mirrors the profile list
  the linked desktop sends into a real `users_registry.yaml`, so the desktop's own account,
  user, admin and docs endpoints answer from it unchanged. The one
  difference is *who is active*: on the desktop that's one setting for the
  whole install, on the phone `server.py` reads it from a signed cookie on
  each request (`UserRegistry.set_active_resolver`), so two devices can look
  at two profiles at once. Admin can't log in on the phone: Admin and Docs
  are desktop only.
- **One backend, on the same Pydantic.** Pydantic 2 is mostly
  `pydantic-core`, a Rust extension nobody publishes for Android, so the
  phone ran pydantic 1 (and FastAPI 0.125) for a long time.
  `.github/workflows/android-wheels.yml` now compiles it for Android, linked
  against Chaquopy's own Python, and `android/app/wheels/` holds the result
  (its README says how to update it). Both apps run pydantic 2 and the same
  FastAPI. `app/core/pydantic_compat.py`, which let the same source run on
  both versions, stays until the phone has run on 2 for a while.
- **Read-only by construction, not just convention.** `app/main.py`'s
  `enforce_read_only` middleware rejects every non-GET/HEAD/OPTIONS request
  with a 403 when `settings.read_only_mode` is true (set only by
  `server.py`) - one blanket rule, not per-route annotations. The only
  exceptions are logging in, logging out and switching profile, which set a
  cookie and nothing else. The real
  backstop is Google's own: the service account behind this app must be
  shared as **Viewer** (never Editor) on every spreadsheet it reads,
  completely separate from the desktop sync's read-write one (see
  `backend/docs/service_account_setup.md`, same steps, Viewer instead of Editor).
- **Renders from a local database, refreshed on a timer - never a live
  Sheets call per request.** Each viewer gets their own local SQLite file
  (`android/app/src/main/python/viewers.py`, reusing `app/core/db.py`'s normal
  per-user-file convention for "viewer" instead of "user"), populated by
  calling the REAL `app/sync/engine.py`'s `pull()` - the exact Sheets-
  parsing and upsert logic the desktop uses, just never `push()` (nothing
  local ever changes, so there's nothing to push). A background thread
  refreshes every viewer every 60s; Sheets API calls are rate-limited
  process-wide in `app/sheets/adapter.py` regardless of how many viewers are
  refreshing.
- **One login, no LAN password.** Every browser, the phone's own app
  included, logs in with its account before
  any `/api/` call gets through: `app/security/one_login.py`, the same gate
  the desktop puts in front of other devices. An account or profile without
  a password of its own, or with the setup password, isn't let in. Wrong
  passwords are limited: 10 per device in 5 minutes, 20 per account in 15.
- **Onboarding stays a desktop-only action.** The phone has no "add viewer"
  capability at all. The linked desktop sends the phone's accounts' profile
  names, spreadsheet ids, colours, tags and password hashes (never the
  password, never admin's) whenever they changed, over the link; `viewers.py`
  turns them into the phone's profile list. The app's Data card only lists
  them. Between links, each profile's own Config tab carries its name,
  colour, tags and its account's password hash (the *Profile* row,
  `app/sync/reports.py`), read with that profile's reader key: a rename, a
  colour or a new password reaches the phone without linking again. It only
  changes a profile the link already sent, in the same account.
- **What fails on the phone shows on the desktop.** The phone times its
  requests and Sheets reads with the desktop's own `app/core/timings.py`.
  With each exchange over the link it sends the rows that failed, today's
  and the week's (`app/phone_link/errors.py`), and the Admin page's Speed and
  errors card lists them under *Phone*, with the phone's name and the last
  error. Inside the link's encryption, kept until the phone is unlinked.
- **Built with [Chaquopy](https://chaquo.com/chaquopy/)**, which embeds a
  real CPython 3.13 inside the Android app - the server runs inside a
  foreground `Service` (survives backgrounding) bound to `0.0.0.0:8000`, so
  it's reachable from any device on the same LAN, not just the phone
  itself (unless *Share on Wi-Fi* is off). A biometric (or device PIN/pattern) lock guards the app itself on
  launch/resume; the LAN address card has a Copy button for pasting into
  another device's browser.

## Testing on a phone over USB

A test build (`gradlew assembleDebug`) is its own app,
`com.sd.budgetdashboard.test`, shown as **Budget Tracker (test)** with a
TEST band on its icon (Android 8 and later). It
installs next to the signed app, never over it, and has its own data, so
testing never touches the app you use. Google sign-in doesn't work in it
(Google only knows the signed app's name); a test that needs it uses the
signed app.

A test build can skip the app's fingerprint lock, so a test can tap through
the app with `adb`:

```
adb shell run-as com.sd.budgetdashboard.test touch files/test_skip_lock   # lock off
adb shell run-as com.sd.budgetdashboard.test rm files/test_skip_lock      # lock on again
```

A release build never reads that file, and `run-as` only works on a test
build, so this can't turn the lock off on a phone with a released app.
`backend/tests/test_phone_lock_guard.py` fails if the file is ever read
without the test-build check.

### The real-phone tests

What the simulated phone and an emulator can't show, on the phone plugged in:

```
py scripts/phone_test.py                    the phone plugged in
py scripts/phone_test.py --build --install  a test build of this checkout first
py scripts/phone_test.py --model <model>    one of several plugged in (or TEST_PHONE_MODEL)
```

It checks that:

- the phone's server starts, and its own Python raises nothing, neither while
  starting nor over the whole run (on pydantic 1, a list field written for
  pydantic 2 stopped it from v1.54 to v1.66);
- the installed app holds exactly the versions in `android/app/requirements.txt`
  (read from the app file copied off the phone), and pydantic-core is the
  build from `android/app/wheels/` for the phone's chip;
- it refuses a malformed login (pydantic checks it on the phone);
- its pages open, with their safety headers and scripts;
- it refuses every change, and every route `features.yaml` switches off there;
- the lock is skipped only on a test build;
- another device reaches it over the Wi-Fi only while *Share on Wi-Fi* is on.

It never logs in to an account; the lock-skip file and the switch are put back
as they were. Unlock the phone first. A plain `pytest` run skips these tests.
