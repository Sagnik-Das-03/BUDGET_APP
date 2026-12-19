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
- Once it is tested and the user says yes, merge it with
  `git merge --no-ff <branch>`, push `master`, and delete the branch.
- Tag a milestone with an annotated tag (`git tag -a v1.1 -m "..."`) when the
  user asks for one.
- Never rewrite or force-push what is on GitHub.
