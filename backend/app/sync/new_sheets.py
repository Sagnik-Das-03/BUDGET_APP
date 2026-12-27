"""A Sheet of its own for each profile of an account signed in with Google.

Signed in, the app may reach only the files it made itself (drive.file), so
a profile's old Sheet can't be used: each gets a new one, in that Google
Drive, filled from the app's database by the next sync (every row is marked
to send). The old Sheet is left as it was, and its id kept in OLD_SHEET_KEY.
A profile whose Sheet this sign-in already made is left alone.

The phone never signs in: it reads with the account's view-only key (a
service account), so each Sheet made here is shared read-only with that
key's address, now or when the key is set later."""

from sqlalchemy import update

from app.core.db import session_for
from app.models import Transaction
from app.models.choices import SyncStatus
from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
from app.security import keys
from app.security.user_registry import registry

OLD_SHEET_KEY = "old_spreadsheet_id"  # in a profile's database: its Sheet before signing in
MADE_BY_KEY = "spreadsheet_made_by"  # the Google address whose sign-in made its Sheet
SHARED_WITH_KEY = "spreadsheet_shared_with"  # the view-only key its Sheet is shared with


def title(profile: str) -> str:
    return f"Budget Tracker - {profile}"


def without_own_sheet(account: str, email: str) -> list[str]:
    """The account's profiles that still need a Sheet from this sign-in."""
    out = []
    for user in registry.tenants_for_account(account):
        with session_for(user["db_file"]) as session:
            if AppSettingRepository(session).get(MADE_BY_KEY) != email:
                out.append(user["username"])
    return out


def reader_email(account: str):
    """The address of the account's view-only key, if it has one."""
    return keys.email(keys.account_key(account, "reader"))


def not_shared(account: str, email: str) -> list[str]:
    """Profiles whose Sheet from this sign-in the view-only key can't read yet."""
    reader = reader_email(account)
    if not reader:
        return []
    out = []
    for user in registry.tenants_for_account(account):
        with session_for(user["db_file"]) as session:
            settings = AppSettingRepository(session)
            if settings.get(MADE_BY_KEY) == email and settings.get(SHARED_WITH_KEY) != reader:
                out.append(user["username"])
    return out


def share_with_reader(account: str, email: str, sheets) -> list[str]:
    """Shares each Sheet this sign-in made, read-only, with the account's
    view-only key; the profiles shared now."""
    reader = reader_email(account)
    shared = []
    for user in registry.tenants_for_account(account):
        if user["username"] not in not_shared(account, email):
            continue
        with session_for(user["db_file"]) as session:
            settings = AppSettingRepository(session)
            sheets.share_with(settings.get(SPREADSHEET_ID_KEY), reader, "reader")
            settings.set(SHARED_WITH_KEY, reader)
            session.commit()
        shared.append(user["username"])
    return shared


def give_new_sheets(account: str, email: str, sheets) -> list[str]:
    """Makes the missing Sheets (sheets: a GoogleSheetsService signed in as
    email); the profiles that got one."""
    made = []
    for user in registry.tenants_for_account(account):
        if user["username"] not in without_own_sheet(account, email):
            continue
        new = sheets.create_spreadsheet(title(user["username"]))
        with session_for(user["db_file"]) as session:
            settings = AppSettingRepository(session)
            old = settings.get(SPREADSHEET_ID_KEY)
            if old and not settings.get(OLD_SHEET_KEY):
                settings.set(OLD_SHEET_KEY, old)
            settings.set(SPREADSHEET_ID_KEY, new)
            settings.set(MADE_BY_KEY, email)
            settings.clear(SHARED_WITH_KEY)
            session.execute(update(Transaction).values(sync_status=SyncStatus.pending))
            session.commit()
        registry.set_spreadsheet_id(user["username"], new)
        made.append(user["username"])
    share_with_reader(account, email, sheets)
    if registry.stored_active() in made:
        from app.sync import scheduler
        scheduler.reload_for_active_user()
    return made


