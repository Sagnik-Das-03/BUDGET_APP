"""All Google Sheets/Drive API calls live here and ONLY here (spec section 25).
The rest of the app talks to GoogleSheetsService, never to googleapiclient directly.
"""
import json
import re
import threading
import time
from dataclasses import dataclass
from typing import Optional, Any, Callable, TypeVar

import httplib2
from google.oauth2 import credentials as user_credentials, service_account
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from app.core.config import UNDER_TEST, settings
from app.security.credentials_crypto import read_service_account_text

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]
# Signed in with Google: only the files this app made (it makes each
# profile's Sheet), and the address, to show who is signed in.
SIGNIN_SCOPES = ["https://www.googleapis.com/auth/drive.file", "openid", "https://www.googleapis.com/auth/userinfo.email"]

T = TypeVar("T")

# httplib2's own default is no timeout at all - a stalled connection (dead
# Wi-Fi, a firewall silently dropping packets, Google's end hanging) would
# then block a .execute() call, and with it the WHOLE sync cycle (run_once()
# holds _sync_lock for its entire duration), forever - no exception, nothing
# in the logs, just "Syncing..." until the process is killed. A real incident
# this surfaced: a sync cycle sat in "syncing" for minutes straight with no
# error, blocking every later scheduled tick behind it ("maximum number of
# running instances reached"). 60s is generous for a single Sheets/Drive call
# (even a large get_rows on a big sheet) while still turning "hangs forever"
# into "fails after a bounded wait" - from there with_retry()'s own backoff
# and run_once()'s error state take over normally.
_REQUEST_TIMEOUT_SECONDS = 60

# Shared across every caller in the process - the desktop sync scheduler AND
# (once several Android viewers are each refreshed on their own timer) the
# Android host's periodic pulls, all funnel through with_retry() below, so
# one sliding-window limiter here caps total API traffic regardless of how
# many independent loops are calling in. Well under Google's default quota
# (300 read requests/min/project) even with multiple viewers refreshing.
def calls_per_minute() -> int:
    """SHEETS_CALLS_PER_MINUTE. With fewer than 10 a sync would hardly end; with
    more than 100 Google refuses (60 reads and 60 writes a minute)."""
    return min(100, max(10, settings.sheets_calls_per_minute))


# Rows in one request. A very large one can take Google longer than the timeout.
BATCH_ROWS = 5000
COLUMNS = 52  # A..AZ: wider than any tab the app writes
LAST_COLUMN = "AZ"
_TYPED = re.compile(r"-?\d+(\.\d+)?|\d{4}-\d{2}-\d{2}|TRUE|FALSE")


def column_letter(n: int) -> str:
    """1 -> A, 27 -> AA."""
    out = ""
    while n:
        n, r = divmod(n - 1, 26)
        out = chr(65 + r) + out
    return out


def as_typed(rows: list[list[Any]]) -> list[list[Any]]:
    """What the app writes is taken as typed: numbers, ISO dates and
    TRUE/FALSE stay numbers, dates and ticks for the Sheet's own sums and
    sorting; any other text goes in as plain text (a leading '), so a
    description like "=IMPORTXML(...)" or "1/2" is never run as a formula or
    turned into a date. Sheets keeps the ' out of the value."""
    return [[f"'{c}" if isinstance(c, str) and c and not _TYPED.fullmatch(c) else c for c in row] for row in rows]
_call_times: list[float] = []
_rate_lock = threading.Lock()
_waiting_until: Optional[float] = None


def limit_wait_seconds() -> int:
    """How much longer the current call is being held back by the limit above,
    0 when nothing is - so the UI can say "waiting" instead of looking stuck."""
    until = _waiting_until
    return max(0, round(until - time.monotonic())) if until else 0


def _rate_limit() -> None:
    global _waiting_until
    with _rate_lock:
        now = time.monotonic()
        while _call_times and now - _call_times[0] > 60:
            _call_times.pop(0)
        limit = calls_per_minute()
        if len(_call_times) >= limit:
            wait = 60 - (now - _call_times[-limit])
            if wait > 0:
                _waiting_until = now + wait
                time.sleep(wait)
                _waiting_until = None
        _call_times.append(time.monotonic())


def with_retry(fn: Callable[[], T], *, retries: int = 4, base_delay: float = 1.5,
               on_retry: Optional[Callable[[int, Exception], None]] = None) -> T:
    """Exponential backoff for transient API/network failures (spec section 21).
    Every GoogleSheetsService method routes its actual API call through here,
    so the rate limit above applies uniformly without wrapping each method."""
    last_exc: Optional[Exception] = None
    for attempt in range(retries + 1):
        _rate_limit()  # Google counts a retry too
        try:
            return fn()
        except HttpError as e:
            last_exc = e
            transient = e.resp.status in (429, 500, 502, 503, 504) if getattr(e, "resp", None) else True
            if not transient or attempt == retries:
                raise
        except Exception as e:  # network errors, etc.
            last_exc = e
            if attempt == retries:
                raise
        if on_retry:
            on_retry(attempt, last_exc)
        time.sleep(base_delay * (2 ** attempt))
    raise last_exc  # pragma: no cover


def credentials_from(info: dict):
    """A service account key, or a Google sign-in (app/security/google_signin.py
    keeps it in the same encrypted place, as an "authorized_user" file), or
    the phone's: a short-lived access token from Android's own sign-in
    (android/.../GoogleAuth.kt), fetched again for every refresh."""
    if info.get("type") == "access_token":
        return user_credentials.Credentials(token=info["token"])
    if info.get("type") == "authorized_user":
        return user_credentials.Credentials.from_authorized_user_info(info, scopes=info.get("scopes") or SIGNIN_SCOPES)
    return service_account.Credentials.from_service_account_info(info, scopes=SCOPES)


@dataclass
class SheetInfo:
    title: str
    sheet_id: int
    rows: int = 0  # of the grid, empty ones too
    cols: int = 0


class GoogleSheetsService:
    def __init__(self, credentials_path: str = "", *, key_text: Optional[str] = None):
        if UNDER_TEST:
            raise RuntimeError("Tests never reach Google: use tests.fakes.FakeGoogleSheetsService")
        # key_text: a host that keeps the key somewhere other than a file (the
        # Android app, encrypted by the phone's keystore) passes it directly.
        #
        # from_service_account_info, not _file - the key may be encrypted at
        # rest (see app.security.credentials_crypto), so it's read/decrypted into
        # memory here rather than handed to google-auth as a path it would
        # read (and expect to be plain JSON) itself.
        creds = credentials_from(json.loads(key_text or read_service_account_text(credentials_path)))
        # build(..., http=...) instead of credentials=... (mutually exclusive
        # in googleapiclient) so the underlying httplib2.Http can be given a
        # timeout - see _REQUEST_TIMEOUT_SECONDS above for why that matters.
        http = AuthorizedHttp(creds, http=httplib2.Http(timeout=_REQUEST_TIMEOUT_SECONDS))
        self._sheets = build("sheets", "v4", http=http, cache_discovery=False)
        self._drive = build("drive", "v3", http=http, cache_discovery=False)
        self.service_account_email = getattr(creds, "service_account_email", None)  # None when signed in

    # ---------- spreadsheet-level ----------

    def create_spreadsheet(self, title: str) -> str:
        body = {"properties": {"title": title}, "sheets": [{"properties": {"title": "Transactions"}}]}
        result = with_retry(lambda: self._sheets.spreadsheets().create(body=body).execute())
        return result["spreadsheetId"]

    def share_with(self, spreadsheet_id: str, email: str, role: str = "writer") -> None:
        body = {"type": "user", "role": role, "emailAddress": email}
        with_retry(lambda: self._drive.permissions().create(
            fileId=spreadsheet_id, body=body, sendNotificationEmail=False,
        ).execute())

    def find_spreadsheets(self, title: str) -> list[str]:
        """Spreadsheets with exactly this name that these credentials can see
        (signed in: only the ones this app's Cloud project made or opened)."""
        name = title.replace("\\", "\\\\").replace("'", "\\'")
        query = f"name = '{name}' and mimeType = 'application/vnd.google-apps.spreadsheet' and trashed = false"
        found = with_retry(lambda: self._drive.files().list(q=query, fields="files(id)", pageSize=10).execute())
        return [f["id"] for f in found.get("files", [])]

    def rename_spreadsheet(self, spreadsheet_id: str, title: str) -> None:
        with_retry(lambda: self._drive.files().update(fileId=spreadsheet_id, body={"name": title}).execute())

    def get_sheets(self, spreadsheet_id: str) -> list[SheetInfo]:
        meta = with_retry(lambda: self._sheets.spreadsheets().get(spreadsheetId=spreadsheet_id).execute())
        out = []
        for p in (s["properties"] for s in meta.get("sheets", [])):
            grid = p.get("gridProperties", {})  # a chart on a tab of its own has none
            out.append(SheetInfo(p["title"], p["sheetId"], grid.get("rowCount", 0), grid.get("columnCount", 0)))
        return out

    def spreadsheet_url(self, spreadsheet_id: str) -> str:
        return f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit"

    # ---------- sheet (tab) management ----------

    def create_sheet(self, spreadsheet_id: str, title: str, rows: int = 2000, cols: int = 16) -> int:
        body = {"requests": [{"addSheet": {"properties": {
            "title": title, "gridProperties": {"rowCount": rows, "columnCount": cols},
        }}}]}
        result = with_retry(lambda: self._sheets.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id, body=body).execute())
        return result["replies"][0]["addSheet"]["properties"]["sheetId"]

    def ensure_sheet(self, spreadsheet_id: str, title: str) -> int:
        for s in self.get_sheets(spreadsheet_id):
            if s.title == title:
                return s.sheet_id
        return self.create_sheet(spreadsheet_id, title)

    def delete_sheet(self, spreadsheet_id: str, sheet_id: int) -> None:
        """Permanently removes one tab - used when a saved view backing a
        generated tab (see app/sync/reports.py) is itself deleted, so its
        tab doesn't linger orphaned in the spreadsheet. A spreadsheet must
        keep at least one sheet - deleting the last one is a real API error,
        left to the caller to avoid (shouldn't happen here: Transactions
        always exists alongside any saved-view tab)."""
        self.delete_sheets(spreadsheet_id, [sheet_id])

    def delete_sheets(self, spreadsheet_id: str, sheet_ids: list[int]) -> None:
        body = {"requests": [{"deleteSheet": {"sheetId": i}} for i in sheet_ids]}
        with_retry(lambda: self._sheets.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id, body=body).execute())

    def reorder_sheets(self, spreadsheet_id: str, sheet_ids_in_order: list[int]) -> None:
        """Moves tabs to match sheet_ids_in_order (left to right). Setting
        each sheet's `index` to its position in this list, in ascending
        order, within one batchUpdate is the standard way to reorder Sheets
        tabs - applied in order, each move is resolved against the layout
        as of the previous one in the same batch, which is what makes the
        whole sequence converge on the target order in a single call."""
        if not sheet_ids_in_order:
            return
        requests = [
            {"updateSheetProperties": {"properties": {"sheetId": sid, "index": i}, "fields": "index"}}
            for i, sid in enumerate(sheet_ids_in_order)
        ]
        self.batch_format(spreadsheet_id, requests)

    # ---------- values ----------

    def get_rows(self, spreadsheet_id: str, sheet_name: str) -> list[list[str]]:
        rng = f"'{sheet_name}'!A:Z"
        result = with_retry(lambda: self._sheets.spreadsheets().values().get(
            spreadsheetId=spreadsheet_id, range=rng).execute())
        return result.get("values", [])

    def get_tops(self, spreadsheet_id: str, sheet_names: list[str]) -> dict[str, list[list[str]]]:
        """The first rows of several tabs, in one call."""
        result = with_retry(lambda: self._sheets.spreadsheets().values().batchGet(
            spreadsheetId=spreadsheet_id, ranges=[f"'{n}'!A1:Z20" for n in sheet_names]).execute())
        return {n: r.get("values", []) for n, r in zip(sheet_names, result["valueRanges"])}

    def append_rows(self, spreadsheet_id: str, sheet_name: str, rows: list[list[Any]]) -> None:
        """The first cell of each row is its ID. A request that failed or took
        too long may have been carried out all the same, so before trying again
        this looks which rows are there: otherwise they'd be added twice."""
        values, left, tried = self._sheets.spreadsheets().values(), rows, False

        def send() -> None:
            nonlocal left, tried
            if tried:
                _rate_limit()
                there = values.get(spreadsheetId=spreadsheet_id, range=f"'{sheet_name}'!A:A").execute().get("values", [])
                ids = {r[0] for r in there if r}
                left = [r for r in rows if r[0] not in ids]
            if left:
                tried = True
                values.append(spreadsheetId=spreadsheet_id, range=f"'{sheet_name}'!A1", valueInputOption="USER_ENTERED",
                              insertDataOption="INSERT_ROWS", body={"values": as_typed(left)}).execute()
        if rows:
            with_retry(send)

    def update_rows(self, spreadsheet_id: str, sheet_name: str, row_updates: dict[int, list[Any]]) -> None:
        """row_updates: {row_number (1-indexed, sheet row) -> full row values starting at column A}."""
        if not row_updates:
            return
        data = [
            {"range": f"'{sheet_name}'!A{row_num}", "values": as_typed([values])}
            for row_num, values in row_updates.items()
        ]
        body = {"valueInputOption": "USER_ENTERED", "data": data}
        with_retry(lambda: self._sheets.spreadsheets().values().batchUpdate(
            spreadsheetId=spreadsheet_id, body=body).execute())

    def overwrite(self, spreadsheet_id: str, sheet_name: str, rows: list[list[Any]]) -> None:
        """A whole tab's new content (the Transactions tab tidied, a report
        tab redrawn): written over the old in one call, then only what's
        left below and to the right is cleared. The tab is never empty in
        between: if the write fails, the old content is still there (the
        old clear-then-write could leave it blank)."""
        width = max((len(r) for r in rows), default=0)
        padded = [list(r) + [""] * (width - len(r)) for r in rows]  # "" empties an old cell beside a short row
        values = self._sheets.spreadsheets().values()
        if padded:
            with_retry(lambda: values.update(
                spreadsheetId=spreadsheet_id, range=f"'{sheet_name}'!A1",
                valueInputOption="USER_ENTERED", body={"values": as_typed(padded)}).execute())
        leftover = [f"'{sheet_name}'!A{len(padded) + 1}:{LAST_COLUMN}"]
        if padded and width < COLUMNS:
            leftover.append(f"'{sheet_name}'!{column_letter(width + 1)}1:{LAST_COLUMN}{len(padded)}")
        with_retry(lambda: values.batchClear(spreadsheetId=spreadsheet_id, body={"ranges": leftover}).execute())

    # ---------- formatting / charts (human-readable reports) ----------

    def batch_format(self, spreadsheet_id: str, requests: list[dict]) -> None:
        if not requests:
            return
        with_retry(lambda: self._sheets.spreadsheets().batchUpdate(
            spreadsheetId=spreadsheet_id, body={"requests": requests}).execute())

    def get_chart_ids(self, spreadsheet_id: str, sheet_id: int) -> list[int]:
        meta = with_retry(lambda: self._sheets.spreadsheets().get(
            spreadsheetId=spreadsheet_id, fields="sheets(properties.sheetId,charts.chartId)").execute())
        for s in meta.get("sheets", []):
            if s["properties"]["sheetId"] == sheet_id:
                return [c["chartId"] for c in s.get("charts", [])]
        return []

    def delete_charts(self, spreadsheet_id: str, chart_ids: list[int]) -> None:
        if not chart_ids:
            return
        requests = [{"deleteEmbeddedObject": {"objectId": cid}} for cid in chart_ids]
        self.batch_format(spreadsheet_id, requests)

    def get_conditional_format_count(self, spreadsheet_id: str, sheet_id: int) -> int:
        meta = with_retry(lambda: self._sheets.spreadsheets().get(
            spreadsheetId=spreadsheet_id, fields="sheets(properties.sheetId,conditionalFormats)").execute())
        for s in meta.get("sheets", []):
            if s["properties"]["sheetId"] == sheet_id:
                return len(s.get("conditionalFormats", []))
        return 0

    def clear_conditional_formats(self, spreadsheet_id: str, sheet_id: int) -> None:
        """Deletes every existing conditional format rule on this sheet, all
        by repeatedly targeting index 0 - each delete shifts the next rule
        down to index 0, so this correctly removes all of them in one batch
        without needing to compute descending indices. Used by
        format_transactions_header() to sweep away any conditional
        formatting left over from earlier (Sheets has no "replace all
        rules" call, so the only way to guarantee none remain is to delete
        whatever's there)."""
        count = self.get_conditional_format_count(spreadsheet_id, sheet_id)
        if not count:
            return
        requests = [{"deleteConditionalFormatRule": {"sheetId": sheet_id, "index": 0}} for _ in range(count)]
        self.batch_format(spreadsheet_id, requests)
