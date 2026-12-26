"""A profile's sync can be switched off: nothing syncs it until it's back on."""
from app.sync import scheduler


def test_switched_off_nothing_syncs_and_its_changes_wait(monkeypatch):
    cycles = []
    monkeypatch.setattr(scheduler, "is_credentials_configured", lambda: True)
    monkeypatch.setattr(scheduler, "_current_spreadsheet_id", "sheet-1")
    monkeypatch.setattr(scheduler, "sheet_owner", lambda *a: None)
    monkeypatch.setattr(scheduler, "run_sync_cycle", lambda *a, **k: cycles.append(1) or {})
    monkeypatch.setattr(scheduler, "run_soon", lambda: None)
    scheduler.set_off(True)
    assert scheduler.is_off()
    assert scheduler.run_once() == {"off": True}  # the timer and the last sync on closing alike
    assert cycles == [] and scheduler.get_status()["state"] == "off"
    scheduler.set_off(False)
    assert not scheduler.is_off()


def test_another_profile_switched_off_is_left_out_of_the_hourly_round(monkeypatch):
    from app.sync import profiles
    monkeypatch.setattr(scheduler, "is_off", lambda name=None: name == "Asha-SBI")
    users = [{"username": "Asha-SBI"}, {"username": "Asha-HDFC"}]
    monkeypatch.setattr(profiles.registry, "list_users", lambda: users)
    monkeypatch.setattr(profiles.registry, "stored_active", lambda: "Ravi")
    monkeypatch.setattr(profiles, "_sheet", lambda user: "sheet")
    queued = []
    monkeypatch.setattr(profiles, "sync_soon", lambda names: queued.extend(names))
    profiles.sync_others()
    assert queued == ["Asha-HDFC"]
    assert scheduler.sync_profile("Asha-SBI") is None  # asked anyway: nothing is sent
