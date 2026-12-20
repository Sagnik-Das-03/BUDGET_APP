# Budget Tracker

## Testing

- Test with the `demo` account only, on the desktop and on the phone. Never add,
  edit, approve, delete or sync anything in another account: those hold real
  money data and real Google Sheets.
- If `demo` can't cover something, use a throwaway copy with its own
  `BUDGET_TRACKER_HOME` and no Google settings, or the simulated phone
  (`backend/tests/android_host.py`), not a real account.
- Automated tests run on temporary databases and fake Sheets.

## Branches

- `master` always holds a version that works. Don't commit to it directly: start
  a branch from it for each change, `feature/<name>`, `fix/<name>` or
  `docs/<name>`.
- When it is tested, push the branch and open a pull request to `master` that
  says what changed and how it was tested. Merge it only when the user says yes,
  with a merge commit (not squash or rebase).
  Keep the branch on GitHub; delete only the local one.
- Tag each checkpoint: after a merge that adds or fixes something the user
  would notice, put the next annotated tag on `master`
  (`git tag -a v1.1 -m "..."`) and push it together with `master`.
- Both apps show the version next to their name, read from that tag when they
  are built: tag first, then build the frontend and the Android app.
- Never rewrite or force-push what is on GitHub.
