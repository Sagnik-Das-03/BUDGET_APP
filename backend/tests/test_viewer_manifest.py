from app.sync import reports
from app.security.user_registry import UserRegistry


def test_manifest_names_accounts_and_skips_trashed_ones(tmp_path, sheets, monkeypatch):
    reg = UserRegistry(tmp_path / "reg.yaml")
    monkeypatch.setattr(reports, "registry", reg)
    reg.add_account("Asha", "asha-pw")
    reg.add_account("Gone", "gone-pw")
    for name, account in [("admin", None), ("Asha-SBI", "Asha"), ("Gone-SBI", "Gone"), ("Solo", None)]:
        reg.add_user(name, f"{name}.db", "own-pw")
        reg.set_spreadsheet_id(name, f"sheet-{name}")
        if account:
            reg.set_tenant_account(name, account)
    reg.soft_delete_account("Gone")

    reports.regenerate_viewer_manifest(sheets, "manifest")

    rows = {r[0]: r for r in sheets.values["Viewers"][1:]}
    # A trashed account's profile used to be published with an empty hash -
    # open to anyone on the phone's network.
    assert set(rows) == {"Asha-SBI", "Solo"}
    assert rows["Asha-SBI"][2:] == [reg.get_account("Asha")["password_hash"], "Asha"]
    assert rows["Solo"][2:] == [reg.get_user("Solo")["password_hash"], ""]
