# Plan: switch an account between a Google key and Google sign-in

**Status: built (both ways), on Account settings.** Until now admin chose the
way once, when making the account ([Google sign-in](google-sign-in.md)).

## Why it isn't one switch

Signed in, the app may reach only the files it made itself (the `drive.file`
permission). So the two ways don't see the same Sheets:

- **Key → sign-in:** the sign-in can't open the Sheets the key used. Each
  profile gets a **new Sheet** in the person's Drive, filled from the app's
  own data at the next sync, as when an account signs in for the first time
  (`app/sync/new_sheets.py`). The old Sheet is left as it was, and its id is
  kept in the profile (`old_spreadsheet_id`).
- **Sign-in → key:** a service account can open any Sheet shared with it, so
  the **same Sheets stay**. While still signed in, the app shares each one
  with the key's address as an editor, checks the key can open every one,
  and only then switches.

## Key → sign-in

1. On Account settings, *How this account reaches Google* > **Switch to Google
   sign-in**. It needs the account's password (and its two-step code when
   that's on), on the computer the app runs on, and the sign-in client set
   on the Admin page.
2. Every profile with a Sheet is synced first, so what was typed in the old
   Sheets comes in. Anything that couldn't sync, and any open conflict, stops
   the switch and is listed: the new Sheets are made from the app's data, so
   a change left only in an old Sheet would stay behind there.
3. Google's sign-in opens, as for a new sign-in account. Only when it comes
   back signed in does the account become a sign-in account; then the Sheets
   are made. Cancelled or failed, nothing changed: the account keeps its key.
4. The account's service account key is replaced by the sign-in (the same
   place, `keys.set_account_signin`). Profiles' own old keys stay on disk,
   unused, as they do for any account key.

## Sign-in → key

1. On the same card, **Switch to a service account key**: the key file (the
   writer, from [Connecting Google Sheets](../../backend/docs/service_account_setup.md)),
   the password and the two-step code when it's on.
2. Each profile's Sheet is shared with the key's address as an editor, with
   the sign-in. Then the key must open every one. If one fails, nothing
   changes, and the screen says which.
3. The key becomes the account's writer, the account a key account, and the
   sign-in is ended at Google. If another app account is signed in with the
   same Google account, it's only forgotten here: ending it at Google would
   sign that one out too.
4. The view-only key and the phone are untouched: the Sheets are the same.

## Not done

- Moving the rows back into the old Sheets when switching back to a key: the
  Sheets made by the sign-in carry everything and stay.
- Admin switching for someone: signing in needs the owner's Google account,
  and the key step their password.
