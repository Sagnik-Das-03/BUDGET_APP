# Budget Tracker

## Testing

- Test with the `demo` account only, on the desktop and on the phone. Never add,
  edit, approve, delete or sync anything in another account: those hold real
  money data and real Google Sheets.
- If `demo` can't cover something, use a throwaway copy with its own
  `BUDGET_TRACKER_HOME` and no Google settings, or the simulated phone
  (`backend/tests/android_host.py`), not a real account.
- Automated tests run on temporary databases and fake Sheets.
