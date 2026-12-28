"""docker-compose.dev.yml is a development copy: it must never reach the real
data, backend/.env or Google settings, and serves this computer only."""
from pathlib import Path

import pytest
import yaml

from scripts import dev_container

ROOT = Path(__file__).resolve().parents[2]
# The only folders of this computer it may see: code, read-only.
CODE = {"./backend/app", "./backend/scripts", "./frontend/src", "./frontend/public", "./frontend/index.html"}


def test_the_dev_copy_never_touches_real_data_or_google():
    compose = yaml.safe_load((ROOT / "docker-compose.dev.yml").read_text(encoding="utf-8"))
    named = set(compose.get("volumes") or {})
    for name, service in compose["services"].items():
        assert "env_file" not in service, name
        for volume in service.get("volumes") or []:
            source = volume.split(":")[0]
            assert source in named or (source in CODE and volume.endswith(":ro")), f"{name}: {volume}"
        env = service.get("environment") or {}
        assert not [k for k in env if k.upper().startswith(dev_container.LEFT_OUT)], name
        for port in service.get("ports") or []:
            assert port.startswith("127.0.0.1:") and port.split(":")[1] not in ("8000", "8100"), f"{name}: {port}"
    assert list(compose["services"]) == ["dev"]  # one container
    assert compose["services"]["dev"]["environment"]["BUDGET_TRACKER_HOME"] == "/dev-home"
    for name, service in compose["services"].items():  # passwords only ever passed through, never written here
        for key, value in (service.get("environment") or {}).items():
            if "PASSWORD" in key.upper():
                assert value == "${" + key + ":-}", f"{name}: {key}"


@pytest.mark.parametrize("env", [
    {},
    {"DEV_CONTAINER": "1", "BUDGET_TRACKER_HOME": "/app/backend/data"},
    {"DEV_CONTAINER": "1", "BUDGET_TRACKER_HOME": "/dev-home", "GOOGLE_SERVICE_ACCOUNT_KEY_PATH": "/k.json"},
])
def test_the_seeding_script_refuses_outside_the_dev_container(env):
    with pytest.raises(SystemExit):
        dev_container.refuse_unless_dev_container(env)
    dev_container.refuse_unless_dev_container({"DEV_CONTAINER": "1", "BUDGET_TRACKER_HOME": "/dev-home"})
