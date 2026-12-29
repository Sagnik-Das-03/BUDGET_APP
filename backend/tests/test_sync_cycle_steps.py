"""run_sync_cycle runs its steps in order, and a step that fails is logged,
noted and shown as failed while the steps after it still run."""
from sqlalchemy import select

from app.core import errors
from app.models import SyncLog
from app.sync import engine


def test_a_failed_step_is_logged_and_the_rest_still_run(session, sheets, monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("Sheets said no")

    monkeypatch.setattr(engine, "compact_and_sort", broken)
    steps = []
    summary = engine.run_sync_cycle(session, sheets, "s", progress=lambda *step: steps.append(step[:2]))

    assert summary["errors"] == [f"compact: {errors.SOMETHING}"]  # the details go to the log
    assert ("tidy", "failed") in steps
    order = [s for s, state in steps if state in ("done", "failed", "skipped")]
    assert order == ["pull", "push", "tidy", "months", "reports", "tab_order"]
    logged = [m for (m,) in session.execute(select(SyncLog.message))]
    assert "Sheet compaction failed: Sheets said no" in logged
    assert any(m.startswith("Sync cycle complete") for m in logged)


def test_a_failed_pull_sends_nothing(session, sheets, monkeypatch):
    def broken(*_, **__):
        raise RuntimeError("timed out")

    monkeypatch.setattr(engine, "pull", broken)
    steps = []
    summary = engine.run_sync_cycle(session, sheets, "s", progress=lambda *step: steps.append(step[:2]))
    assert summary["errors"][0] == f"pull: {errors.SOMETHING}" and summary["push"] is None
    assert ("push", "skipped") in steps
