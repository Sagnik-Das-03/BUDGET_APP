# Plan: a phone sees only its own accounts

**Status: PR 1 (v1.45) and PR 2 built: the account in the link, the
Config-tab updates, the registry kept in each database, the phone list Sheet
gone (password reset is now `reset-password` on the command line, see
[the command line](../cli.md)). PR 3 (several phones, up to 10 per desktop) built too (#84).** Decided with the owner; see
*Decided* at the end.

## Why

Today one phone list Sheet (`VIEWER_MANIFEST_SPREADSHEET_ID`) lists every
account's profiles for the phone: names, Sheet IDs, password hashes, colours,
tags. And a linked phone gets the reader key of every profile, in every
account (`app/security/keys.py`, `readers_for_phone`).

That is fine while the only phone is the owner's. With a second person's phone
it is not: their phone could read everyone's Sheets, and the list shows
everyone's profiles. The phone list also needs keys that belong to nobody, so
the admin has to set them (v1.44).

## What changes

**A phone belongs to accounts.** Linking already happens while an account is
logged in on the desktop. That account is now written into the link. Another
account adds itself to the same phone by logging in on the desktop and
pressing *Add my account to this phone*; it can remove itself again. Nobody
adds someone else's account.

**The link carries the list.** In each exchange the desktop sends, for the
phone's accounts only:

- each account: its name and password hash;
- each of its profiles: name, Sheet ID, colour, tags;
- each profile's reader key (as v1.42 does, but only these profiles).

The phone builds its profile list from that instead of from the phone list
Sheet. Like the reader keys today, it is sent only when the phone holds
something different, and dropped when the account is removed or the phone
unlinked.

**Between links, each profile's own Sheet keeps it current.** The Config tab
that already carries a profile's colours and budgets also carries its account's
password hash and the profile's name. The phone reads it with that profile's
own reader key, so a rename, a new password or a new colour reaches the phone
over the internet as today. Only a **new profile** waits for the next link,
because its reader key has to be handed over.

**The phone list Sheet goes.** `VIEWER_MANIFEST_SPREADSHEET_ID`, its two keys
and the Admin page card are removed, with the old phone list code on the phone.

**More than one phone.** The desktop keeps a list of linked phones, each with
its accounts, instead of one link. *Look for phone* and the QR code add one;
each can be unlinked on its own.

## What stays

- Each profile's writer and reader key, set by the profile.
- The money data: still read by the phone straight from each profile's Sheet.
- The queue (phone to desktop), already per account.
- Everything encrypted on the link as now; writer keys never leave the desktop.

## Tests

- A phone linked by one account gets that account's profiles and reader keys,
  and nothing of another account's, on the wire or on the phone.
- A second account adding itself: the phone then has both; removing itself
  drops its profiles and keys from the phone.
- A rename and a password change reach the phone through the profile's Config
  tab without a link.
- Two phones, two accounts: each sees only its own.
- An old phone (no account in the link) is treated as linked to the account of
  whoever links it next; until then it keeps what it has and gets nothing new.

## Decided (December 2026)

1. **The registry backup** moves into the databases themselves. Each
   profile's database holds its own entry: name, account, colour, tags and
   the account's password hash (its Sheet ID is already there). Every change
   to the profile list also updates the entries it touches; an account
   password change updates each of that account's profiles. If
   `users_registry.yaml` is missing or broken, the app rebuilds it by reading
   every database in `data/`. admin keeps its entry in `admin.db`; an account
   with no profiles yet has nothing to recover. Losing the whole `data`
   folder still needs a backup of the folder.
2. **A new profile** waits for the next link, and the desktop says so: "1 new
   profile isn't on your phone yet: link it".
3. **Admin's password hash** is not sent to the phone: admin login is off
   there.
4. **Built in three stacked PRs**, privacy first:
   1. the account in the link, and only that account's profiles and reader
      keys on the phone (from the link, not the phone list Sheet);
   2. the Config-tab updates between links, the registry entries in each
      database, and removing the phone list Sheet with its keys;
   3. several phones, each with its own accounts.
