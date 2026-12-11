import json
import sys

import pytest
from jsonschema import Draft7Validator

from test_plugin import ROOT, load_entrypoint


def test_microsoft_config_defaults_and_timeout_bounds():
    load_entrypoint()
    connection_type = sys.modules["maicraft_entry.plugin.config"].ConnectionConfig
    assert connection_type(auth="microsoft").microsoft_timeout_ms == 900000
    assert connection_type(auth="microsoft", microsoft_timeout_ms=1200000).microsoft_timeout_ms == 1200000
    for invalid in (99, 1200001):
        with pytest.raises(ValueError):
            connection_type(auth="microsoft", microsoft_timeout_ms=invalid)


@pytest.mark.parametrize("extra", [
    {"proxy_url": "http://proxy.example.org:8080"},
    {"login_password_env": "MINECRAFT_LOGIN_PASSWORD"},
])
def test_microsoft_auth_options_rejected_at_config_and_ipc_boundary(extra):
    load_entrypoint()
    connection_type = sys.modules["maicraft_entry.plugin.config"].ConnectionConfig
    with pytest.raises(ValueError):
        connection_type(auth="microsoft", **extra)
    schema = json.loads((ROOT / "protocol" / "bridge.schema.json").read_text(encoding="utf-8"))
    validator = Draft7Validator({"$defs": schema["$defs"], "$ref": "#/$defs/workerConfig"})
    candidate = connection_type(auth="microsoft", profiles_folder="/profiles").model_dump(
        exclude={"enabled", "stream_id"},
    )
    assert validator.is_valid(candidate)
    assert not validator.is_valid({**candidate, **extra})


def test_device_code_event_accepts_only_safe_prompt_fields():
    schema = json.loads((ROOT / "protocol" / "bridge.schema.json").read_text(encoding="utf-8"))
    validator = Draft7Validator({"$defs": schema["$defs"], "$ref": "#/$defs/event"})
    payload = {"verification_uri": "https://www.microsoft.com/link", "user_code": "ABCD-EFGH", "expires_in": 900}
    frame = {
        "version": 1, "kind": "event", "event": "microsoft_device_code",
        "sequence": 1, "timestamp": 1, "payload": payload,
    }
    assert validator.is_valid(frame)
    for invalid in (
        {**payload, "device_code": "private-device-code"},
        {**payload, "access_token": "private-access-token"},
        {**payload, "verification_uri": "https://example.org/link"},
        {**payload, "user_code": "ABCD\nEFGH"},
        {**payload, "expires_in": 0},
        {**payload, "expires_in": 1201},
    ):
        assert not validator.is_valid({**frame, "payload": invalid})
