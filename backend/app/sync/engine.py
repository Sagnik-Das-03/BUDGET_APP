"""Two-way sync engine: pull() reconciles Sheets -> DB, push() writes DB -> Sheets.
Each phase commits independently so a later-phase failure (e.g. report regeneration
hitting a quota error) never rolls back an already-successful pull or push - the
whole point of spec section 21 ("must not lose user data on API failure")."""
import logging
from typing import Callable, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import db_busy, describe
from app.money import currency
from app.models import LogLevel, SavedView, SyncStatus
from app.repositories.accounts import AccountRepository
from app.repositories.app_settings import SPREADSHEET_ID_KEY, AppSettingRepository
from app.repositories.categories import CategoryRepository
from app.repositories.sync import SyncRepository
from app.repositories.transactions import TransactionRepository
from app.sheets import mapping
from app.sheets.adapter import BATCH_ROWS, GoogleSheetsService
from app.sync import periods as periods_mod
from app.sync import reports as reports_mod

logger = logging.getLogger("budget_tracker.sync")

TRANSACTIONS_SHEET = "Transactions"
REPORTS_PAUSED = "paused (new changes to send first)"


# What one cycle does, in order. Transactions are safe in both places after the
# first two; the rest only tidies the Sheet and redraws its report tabs.
STEPS = ("pull", "push", "tidy", "months", "reports", "tab_order")

# What the report tabs were last completely written for: the Sheet and the
# currency. Missing while they are being written, so that tabs which were
# interrupted, failed, or cut off by closing the app are finished next time,
# even if nothing else changes. Kept in the profile's database for that reason.
REPORTS_WRITTEN_KEY = "reports_written"
# The Sheet whose empty first tab ("Sheet1", Google's own) was looked at: once
# the app's tabs are there it's only clutter, so it goes, once per Sheet.
DEFAULT_TAB_CHECKED_KEY = "default_tab_checked"
DEFAULT_TAB_NAMES = ("Sheet1", "Sheet 1")


# (step, state, details) with state: running | done | skipped | failed
Progress = Callable[[str, str, dict], None]


def _no_progress(step: str, state: str, details: dict) -> None:
    pass


class SyncSummary(dict):
    """Plain dict subclass just for a friendlier repr in logs/CLI output."""


def _ensure_transactions_sheet(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str) -> list[list[str]]:
    sheets.ensure_sheet(spreadsheet_id, TRANSACTIONS_SHEET)
    raw_rows = sheets.get_rows(spreadsheet_id, TRANSACTIONS_SHEET)
    if not raw_rows:
        sheets.overwrite(spreadsheet_id, TRANSACTIONS_SHEET, [mapping.HEADERS])
        reports_mod.format_transactions_header(sheets, spreadsheet_id)
        return [mapping.HEADERS]
    return raw_rows


def pull(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str,
         raw_rows: list[list[str]]) -> dict:
    tx_repo = TransactionRepository(session)
    cat_repo = CategoryRepository(session)
    acct_repo = AccountRepository(session)
    sync_repo = SyncRepository(session)

    data_rows = raw_rows[1:] if raw_rows else []
    counts = {"created": 0, "updated": 0, "conflict": 0, "unchanged": 0, "errors": 0, "vanished": 0}
    id_to_row_number: dict[str, int] = {}
    rewrites: dict[int, list[str]] = {}
    in_sheet: set[str] = set()  # every id seen, rows that didn't read included

    for offset, raw in enumerate(data_rows):
        row_number = offset + 2  # header is row 1
        if not any((c or "").strip() for c in raw):
            continue
        parsed, error = mapping.parse_row(row_number, raw)
        if error and error.transaction_id:
            in_sheet.add(error.transaction_id)
            # Its place, so that fixing it in the app rewrites this row
            # rather than adding the transaction a second time.
            id_to_row_number.setdefault(error.transaction_id, row_number)
        if error:
            counts["errors"] += 1
            sync_repo.log(f"Row {row_number}: {error.reason}", LogLevel.warn,
                          {"row": row_number, "transaction_id": error.transaction_id})
            continue

        assigned_id = parsed.transaction_id
        if assigned_id in id_to_row_number:
            # A row copied with its id: a second transaction, not the first one
            # overwritten. It gets an id of its own, written back to the Sheet.
            sync_repo.log(f"Row {row_number} had the same id as row {id_to_row_number[assigned_id]}: given a new one",
                          LogLevel.warn, {"row": row_number, "transaction_id": assigned_id})
            assigned_id = None
        if not assigned_id:
            assigned_id = tx_repo.next_id(parsed.date.year)
            rewrites[row_number] = mapping.to_row(
                transaction_id=assigned_id, date=parsed.date, description=parsed.description,
                category=parsed.category, account=parsed.account, amount=parsed.amount,
                transaction_type=parsed.transaction_type, period_key=f"{parsed.date.year:04d}-{parsed.date.month:02d}",
                notes=parsed.notes, deleted=parsed.deleted,
            )
        id_to_row_number[assigned_id] = row_number
        in_sheet.add(assigned_id)

        category = cat_repo.add(parsed.category)
        account = acct_repo.resolve(parsed.account)
        _, action = tx_repo.upsert_from_sheet(
            transaction_id=assigned_id, date=parsed.date, description=parsed.description,
            amount=parsed.amount, transaction_type=parsed.transaction_type, category=category,
            account=account, notes=parsed.notes, deleted=parsed.deleted, row_hint=row_number,
        )
        counts[action] = counts.get(action, 0) + 1

    counts["vanished"] = _resend_vanished(tx_repo, sync_repo, in_sheet)
    # New ids go in the Sheet before they're kept here. The other way round, a
    # failed write left the row without its id, the next pull added it again
    # under another one, and the first was sent back: one row became two.
    # If this fails, the caller undoes the pull and the next one starts over.
    if rewrites:
        sheets.update_rows(spreadsheet_id, TRANSACTIONS_SHEET, rewrites)
    session.commit()

    return {"counts": counts, "id_to_row_number": id_to_row_number}


def _resend_vanished(tx_repo: TransactionRepository, sync_repo: SyncRepository, in_sheet: set[str]) -> int:
    """Rows the app put in the Sheet that aren't there any more: deleted by
    hand, or lost to a mistake in the Sheet. Nothing is deleted here because
    of it; they're sent again with the push that follows, and the sync log
    says so. To delete one, delete it in the app (or tick its Deleted cell)."""
    gone = [t for t in tx_repo.sent_to_sheet() if t.transaction_id not in in_sheet]
    for txn in gone:
        txn.sync_status = SyncStatus.pending
    if gone:
        names = ", ".join(f"{t.date.isoformat()} {t.description}" for t in gone[:5])
        sync_repo.log(f"{len(gone)} row{'s' if len(gone) != 1 else ''} had gone from the Sheet and {'were' if len(gone) != 1 else 'was'}"
                      f" sent again: {names}{' and more' if len(gone) > 5 else ''}. To delete one, delete it in the app.",
                      LogLevel.warn, {"transaction_ids": [t.transaction_id for t in gone[:50]]})
    return len(gone)


def clear_sheet_rows(sheets: GoogleSheetsService, spreadsheet_id: str, transaction_ids: set[str]) -> int:
    """Blanks the sheet row(s) for the given transaction ids - used after a
    PERMANENT local delete, since pull() otherwise has no way to know the row
    should stay gone: it reads every row in the sheet every cycle and
    recreates any transaction_id it finds that's missing locally (that's how
    it notices things added outside the app). A blank row is skipped
    outright by pull()'s "any non-empty cell" check, so this stops the
    now-hard-deleted transaction from being resurrected on the next sync.
    Returns how many rows were found and blanked."""
    raw_rows = sheets.get_rows(spreadsheet_id, TRANSACTIONS_SHEET)
    if not raw_rows:
        return 0
    blank_row = ["" for _ in mapping.HEADERS]
    updates: dict[int, list[str]] = {}
    for offset, raw in enumerate(raw_rows[1:]):
        row_number = offset + 2  # header is row 1
        tid = raw[0].strip() if raw and raw[0] else ""
        if tid in transaction_ids:
            updates[row_number] = blank_row
    if updates:
        sheets.update_rows(spreadsheet_id, TRANSACTIONS_SHEET, updates)
    return len(updates)


def compact_and_sort(sheets: GoogleSheetsService, spreadsheet_id: str, descending: bool = True) -> dict:
    """Removes fully-blank rows (left behind by clear_sheet_rows() after a
    permanent delete) and re-sorts the remaining rows by date - newest first
    by default (descending=True), oldest first if False (see Settings' sort
    direction control). Purely a tidiness pass on the Sheet - row position
    was never meaningful to any lookup (pull()/push() always match by
    transaction_id, never row number), so rewriting the tab in a new order
    here is always safe. A row whose date can't be parsed (already flagged
    as an error during pull(), left untouched rather than dropped) is kept,
    sorted after every dated row regardless of direction, so it stays
    visible instead of silently disappearing.

    Runs every cycle regardless of data_changed (unlike report regeneration)
    since a permanent delete - the only thing that actually creates a blank
    row - happens synchronously in its own endpoint, not through pull()/
    push(), so it wouldn't otherwise be noticed here. The read is cheap;
    the full-tab CONTENT rewrite (overwrite of every row) only happens
    when there's something to remove or reorder, to avoid burning write
    quota on a no-op cycle. Formatting (header/alignment/number format/text
    color, plus clearing any leftover conditional formatting) is cheap - one
    batched request regardless of row count - so it's reapplied every cycle
    unconditionally; gating it the same way the content rewrite is gated
    would mean a sheet that's already compact and sorted never gets its
    formatting refreshed at all."""
    reports_mod.format_transactions_header(sheets, spreadsheet_id)

    raw_rows = sheets.get_rows(spreadsheet_id, TRANSACTIONS_SHEET)
    if len(raw_rows) <= 1:
        return {"removed_blank": 0, "reordered": False}

    data_rows = raw_rows[1:]
    non_blank = [r for r in data_rows if any((c or "").strip() for c in r)]
    removed = len(data_rows) - len(non_blank)

    def row_date(row: list[str]):
        parsed, error = mapping.parse_row(0, row)
        return None if error else parsed.date

    dated = [(row_date(r), r) for r in non_blank]
    with_date = sorted(((d, r) for d, r in dated if d is not None),
                        key=lambda item: item[0], reverse=descending)
    without_date = [r for d, r in dated if d is None]
    final_rows = [r for _, r in with_date] + without_date

    reordered = final_rows != non_blank
    if removed or reordered:
        # Rewriting the whole tab: not if someone changed it since it was read
        # (on the phone, say), or their change would be lost. Next time, then.
        if sheets.get_rows(spreadsheet_id, TRANSACTIONS_SHEET) != raw_rows:
            return {"removed_blank": 0, "reordered": False, "changed_meanwhile": True}
        sheets.overwrite(spreadsheet_id, TRANSACTIONS_SHEET, [mapping.HEADERS] + final_rows)
    return {"removed_blank": removed, "reordered": reordered}


def _where_now(sheets: GoogleSheetsService, spreadsheet_id: str, batch: list[tuple[int, list[str], str]],
               appends: list[tuple[list[str], str]]) -> list[tuple[int, list[str], str]]:
    """The batch with each row's number as the Sheet has it now. Rows are
    numbered from the read at the start of the sync, which can be a minute
    old (waiting on Google's limit): a row deleted or added above since
    would put an update on another transaction's row. A row no longer in
    the Sheet is added at the end instead, as any row gone from it is."""
    now_at: dict[str, int] = {}
    for offset, raw in enumerate(sheets.get_rows(spreadsheet_id, TRANSACTIONS_SHEET)[1:]):
        tid = str(raw[0]).strip() if raw and raw[0] else ""
        if tid:
            now_at.setdefault(tid, offset + 2)
    placed = []
    for _, row, sent_hash in batch:
        if row[0] in now_at:
            placed.append((now_at[row[0]], row, sent_hash))
        else:
            appends.append((row, sent_hash))
    return placed


def push(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str,
         id_to_row_number: dict[str, int], descending: bool = True, progress: Progress = _no_progress) -> dict:
    """In batches, each noted as sent right after it was: when one fails or the
    app is closed, the next sync goes on from there."""
    tx_repo = TransactionRepository(session)
    # In the order of the tab, which then needn't be sorted afterwards.
    pending = sorted(tx_repo.list_pending_sync(), key=lambda t: t.date, reverse=descending)

    updates: list[tuple[int, list[str], str]] = []  # row number, row, hash
    appends: list[tuple[list[str], str]] = []

    for txn in pending:
        row = mapping.to_row(
            transaction_id=txn.transaction_id, date=txn.date, description=txn.description,
            category=txn.category.name, account=txn.account.name, amount=txn.amount,
            transaction_type=txn.transaction_type.value if hasattr(txn.transaction_type, "value") else txn.transaction_type,
            period_key=txn.period_key, notes=txn.notes, deleted=txn.deleted_at is not None,
        )
        row_num = id_to_row_number.get(txn.transaction_id)
        if row_num:
            updates.append((row_num, row, txn.content_hash))
        else:
            appends.append((row, txn.content_hash))

    total, done = len(pending), 0

    def note_sent(batch: list[tuple[list[str], str]]) -> None:
        nonlocal done
        for row, sent_hash in batch:
            tx_repo.mark_synced(row[0], sent_hash)
        session.commit()
        done += len(batch)
        if total > BATCH_ROWS:
            progress("push", "running", {"done": done, "total": total})

    for start in range(0, len(updates), BATCH_ROWS):
        batch = _where_now(sheets, spreadsheet_id, updates[start:start + BATCH_ROWS], appends)
        sheets.update_rows(spreadsheet_id, TRANSACTIONS_SHEET, {n: row for n, row, _ in batch})
        note_sent([(row, sent_hash) for _, row, sent_hash in batch])
    for start in range(0, len(appends), BATCH_ROWS):
        batch = appends[start:start + BATCH_ROWS]
        sheets.append_rows(spreadsheet_id, TRANSACTIONS_SHEET, [row for row, _ in batch])
        note_sent(batch)

    return {"pushed": total, "updated": len(updates), "appended": len(appends)}


WRONG_SHEET = "Not synced: this profile's data was about to go to another profile's Sheet."


class _Cycle:
    """One sync cycle's shared state, so each step below is a function of its
    own (run_sync_cycle runs them in order). A failed step is logged, noted in
    the summary and the progress, and the next step still runs."""

    def __init__(self, session: Session, sheets: GoogleSheetsService, spreadsheet_id: str, progress: Progress):
        self.session, self.sheets, self.spreadsheet_id, self.progress = session, sheets, spreadsheet_id, progress
        self.sync_repo = SyncRepository(session)
        self.summary = SyncSummary(pull=None, push=None, compact=None, periods_discovered=[],
                                   reports=None, tab_order=None, errors=[])

    def failed(self, e: Exception, *, log: str, key: str, step: str = "", rollback: bool = False) -> None:
        """`log`: what the Logs page says, before the error; `key`: in the summary.
        The database busy with another write is no fault: the step is skipped,
        nothing is written (it would wait on the same lock), and the sync goes
        again shortly (summary "busy")."""
        if db_busy(e):
            logger.warning("%s: the database is busy with another write; this turn is skipped", log)
            self.session.rollback()
            self.summary["busy"] = True
            if step:
                self.progress(step, "skipped", {"busy": True})
            return
        logger.exception(log)
        if rollback:
            self.session.rollback()  # nothing half-read is kept: the log below is saved on its own
        self.sync_repo.log(f"{log}: {e}", LogLevel.error)
        self.session.commit()
        self.summary["errors"].append(f"{key}: {describe(e)}")
        if step:
            self.progress(step, "failed", {"error": describe(e)})


def _pull(c: _Cycle) -> Optional[dict]:
    c.progress("pull", "running", {})
    try:
        raw_rows = _ensure_transactions_sheet(c.session, c.sheets, c.spreadsheet_id)
        result = pull(c.session, c.sheets, c.spreadsheet_id, raw_rows)
        c.summary["pull"] = result["counts"]
        c.progress("pull", "done", result["counts"])
        return result
    except Exception as e:
        c.failed(e, log="Pull failed", key="pull", step="pull", rollback=True)
        return None


def _push(c: _Cycle, pull_result: Optional[dict], sort_descending: bool) -> None:
    if pull_result is None:
        # Without the Sheet's rows, every changed transaction would look
        # new and be appended as a duplicate. They stay pending instead.
        c.progress("push", "skipped", {})
        return
    try:
        c.progress("push", "running", {})
        c.summary["push"] = push(c.session, c.sheets, c.spreadsheet_id, pull_result["id_to_row_number"],
                                 sort_descending, c.progress)
        c.sync_repo.touch_meta(c.spreadsheet_id, TRANSACTIONS_SHEET)
        c.session.commit()
        c.progress("push", "done", c.summary["push"])
    except Exception as e:
        c.failed(e, log="Push failed", key="push", step="push")


def _tidy(c: _Cycle, sort_descending: bool) -> None:
    c.progress("tidy", "running", {})
    try:
        c.summary["compact"] = compact_and_sort(c.sheets, c.spreadsheet_id, descending=sort_descending)
        c.progress("tidy", "done", c.summary["compact"])
    except Exception as e:
        c.failed(e, log="Sheet compaction failed", key="compact", step="tidy")


def _months(c: _Cycle) -> None:
    c.progress("months", "running", {})
    try:
        periods_mod.ensure_periods_for_transactions(c.session)
        discovered = periods_mod.discover_sheet_periods(c.session, c.sheets, c.spreadsheet_id)
        c.summary["periods_discovered"] = discovered
        c.session.commit()
        c.progress("months", "done", {"found": len(discovered)})
    except Exception as e:
        c.failed(e, log="Period discovery failed", key="periods", step="months")


def _reports(c: _Cycle, give_way: Callable[[], bool]) -> bool:
    """The report tabs, only when something they show may have changed; then
    the Config tab. Returns whether anything changed."""
    session, summary = c.session, c.summary
    # Regenerating every report tab costs ~5 Sheets API writes each (21 tabs at the
    # time of writing) - firing that on every cycle regardless of whether anything
    # actually changed is what was blowing through the 60-writes-per-minute-per-user
    # quota on quiet cycles that had nothing to report. Only run it when something
    # this cycle could plausibly have changed what a report would show.
    pull_counts = summary.get("pull") or {}
    push_counts = summary.get("push") or {}
    # A saved view created since its last (or first-ever) sync has no tab
    # yet - cheap to check, and self-correcting: once regenerate_all() sets
    # its sheet_gid, this stops being true for it.
    unsynced_view_exists = session.scalar(select(SavedView.id).where(SavedView.sheet_gid.is_(None)).limit(1)) is not None
    app_settings = AppSettingRepository(session)
    # Read before the tabs are written: a currency chosen meanwhile then differs
    # from this, and the next cycle writes them again.
    # The same when a new month begins and another one is merged into its year.
    written_for = f"{c.spreadsheet_id} {currency.get(session).code} {periods_mod.first_separate_month()}"
    data_changed = (
        pull_counts.get("created", 0) > 0
        or pull_counts.get("updated", 0) > 0
        or pull_counts.get("conflict", 0) > 0
        or push_counts.get("pushed", 0) > 0
        or bool(summary["periods_discovered"])
        or unsynced_view_exists
        or app_settings.get(REPORTS_WRITTEN_KEY) != written_for
    )
    if data_changed:
        c.progress("reports", "running", {})
        app_settings.clear(REPORTS_WRITTEN_KEY)
        session.commit()
        tx_repo = TransactionRepository(session)
        # Not sent this cycle (the Sheet couldn't be read, say): no reason to stop.
        left_over = 0 if summary["push"] else tx_repo.count_waiting()[0]
        try:
            result = reports_mod.regenerate_all(
                session, c.sheets, c.spreadsheet_id,
                on_tab=lambda done, total: c.progress("reports", "running", {"done": done, "total": total}),
                # A change made meanwhile shouldn't wait minutes for this.
                should_stop=lambda: give_way() or tx_repo.count_waiting()[0] > left_over,
            )
            if result is None:
                summary["reports"] = REPORTS_PAUSED
                c.progress("reports", "skipped", {"paused": True})
            else:
                summary["reports"] = result
                for year in result.get("years_not_merged", []):
                    c.sync_repo.log(f"The Sheet has a tab called {year} that isn't one of this app's reports, so it was left alone "
                                    f"and the months of {year} keep their own tabs. Rename it to have them merged.", LogLevel.warn)
                app_settings.set(REPORTS_WRITTEN_KEY, written_for)
                session.commit()
                c.progress("reports", "done", {})
        except Exception as e:
            c.failed(e, log="Report regeneration failed", key="reports", step="reports")
    else:
        c.progress("reports", "skipped", {})
        summary["reports"] = "skipped (nothing changed this cycle)"
    if summary["reports"] != REPORTS_PAUSED:
        try:
            # Settings (category colours, budgets, chart colours, balances...)
            # change no transaction: their tab on its own, when it differs.
            reports_mod.config_tab_if_changed(session, c.sheets, c.spreadsheet_id)
        except Exception as e:
            c.failed(e, log="Couldn't write the Config tab", key="config")
    return data_changed


def _tab_order(c: _Cycle, tab_sort_descending: bool) -> None:
    c.progress("tab_order", "running", {})
    try:
        # Runs after report regeneration so any dated tab created THIS cycle
        # (a newly-discovered period) is already present to be placed in order,
        # rather than staying out of place until the next cycle catches it.
        c.summary["tab_order"] = periods_mod.reorder_period_tabs(
            c.session, c.sheets, c.spreadsheet_id, descending=tab_sort_descending)
        c.progress("tab_order", "done", {})
    except Exception as e:
        c.failed(e, log="Period tab reorder failed", key="tab_order", step="tab_order")


def _remove_empty_default_tab(c: _Cycle) -> None:
    """Google's "Sheet1", left empty, once the app's own tabs are there. Only
    if it holds nothing at all and isn't the only tab; looked at once per
    Sheet, so the regular round costs no extra call."""
    app_settings = AppSettingRepository(c.session)
    if app_settings.get(DEFAULT_TAB_CHECKED_KEY) == c.spreadsheet_id:
        return
    try:
        tabs = c.sheets.get_sheets(c.spreadsheet_id)
        names = {t.title for t in tabs}
        if TRANSACTIONS_SHEET not in names:
            return  # not made yet: look again next time
        empty = [t for t in tabs if t.title in DEFAULT_TAB_NAMES and not any(
            any(str(cell).strip() for cell in row) for row in c.sheets.get_rows(c.spreadsheet_id, t.title))]
        if empty and len(tabs) > len(empty):
            c.sheets.delete_sheets(c.spreadsheet_id, [t.sheet_id for t in empty])
            c.summary["removed_tabs"] = [t.title for t in empty]
        app_settings.set(DEFAULT_TAB_CHECKED_KEY, c.spreadsheet_id)
        c.session.commit()
    except Exception:
        logger.exception("Couldn't look at the empty default tab")  # harmless: tried again next time


def _log_cycle(c: _Cycle, data_changed: bool) -> None:
    # pull() still has to run every cycle regardless (it's the only way to notice
    # something added outside the app - the mobile quick-add form, a manual sheet
    # edit) - but a cycle that finds and pushes nothing doesn't need to log
    # "complete" every time either; that was drowning real activity in noise on
    # the Logs page. Errors always log, changed or not. A compaction pass that
    # actually removed or reordered rows counts as activity too, even though
    # it never touches the DB and so doesn't warrant regenerating reports.
    summary = c.summary
    compact_result = summary.get("compact") or {}
    compact_changed = compact_result.get("removed_blank", 0) > 0 or compact_result.get("reordered", False)
    tab_order_changed = (summary.get("tab_order") or {}).get("reordered", False)
    if data_changed or compact_changed or tab_order_changed or summary["errors"]:
        level = LogLevel.error if summary["errors"] else LogLevel.info
        c.sync_repo.log(f"Sync cycle complete: {dict(summary)}", level)
    c.session.commit()


def run_sync_cycle(session: Session, sheets: GoogleSheetsService, spreadsheet_id: str,
                    sort_descending: bool = True, tab_sort_descending: bool = True,
                    progress: Progress = _no_progress,
                    give_way: Callable[[], bool] = lambda: False) -> SyncSummary:
    """Pull, push, tidy the Sheet, months, report tabs, tab order, in that
    order. `give_way`: something more urgent wants to sync, so leave the
    report tabs for another time."""
    c = _Cycle(session, sheets, spreadsheet_id, progress)
    # A profile's database knows its own Sheet: never pair its data with
    # another one. That once put one profile's settings in another's Config
    # tab, and the phone showed them.
    own = AppSettingRepository(session).get(SPREADSHEET_ID_KEY)
    if own and own != spreadsheet_id:
        logger.error("Not syncing: this profile's data belongs to another Sheet")
        c.summary["errors"].append(WRONG_SHEET)
        return c.summary
    pull_result = _pull(c)
    _push(c, pull_result, sort_descending)
    _tidy(c, sort_descending)
    _months(c)
    data_changed = _reports(c, give_way)
    _tab_order(c, tab_sort_descending)
    _remove_empty_default_tab(c)
    _log_cycle(c, data_changed)
    return c.summary
