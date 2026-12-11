import asyncio
import json
import logging
import shutil
import sys

import pytest
from jsonschema import ValidationError

from test_plugin import ROOT, load_entrypoint
from test_state import read_frames


def event(name, sequence, payload):
    return {
        "version": 1, "kind": "event", "event": name,
        "sequence": sequence, "timestamp": 1000, "payload": payload,
    }


def supervisor(tmp_path, received, states, *, root=ROOT, **worker_options):
    load_entrypoint()
    config = sys.modules["maicraft_entry.plugin.config"]

    async def on_event(frame):
        received.append(frame)

    async def on_state(online):
        states.append(online)

    return sys.modules["maicraft_entry.plugin.host"].WorkerSupervisor(
        root, tmp_path,
        config.ConnectionConfig(
            auth="microsoft", username="AccountCache", version="1.21.1",
            profiles_folder=str(tmp_path / "profiles"), microsoft_timeout_ms=600,
        ),
        config.WorkerConfig(**worker_options), logging.getLogger("maicraft.microsoft-test"),
        on_event, on_state, telemetry_path=tmp_path / "statistics.json",
    )


def worker_runtime(tmp_path, script):
    runtime = tmp_path / "runtime"
    (runtime / "protocol").mkdir(parents=True)
    (runtime / "worker" / "dist").mkdir(parents=True)
    shutil.copyfile(ROOT / "protocol" / "bridge.schema.json", runtime / "protocol" / "bridge.schema.json")
    (runtime / "worker" / "dist" / "index.js").write_text(script, encoding="utf-8")
    return runtime


def test_device_prompt_is_operator_only_and_duplicate_is_not_relogged(tmp_path, caplog):
    async def scenario():
        received, states = [], []
        worker = supervisor(tmp_path, received, states)
        prompt = event("microsoft_device_code", 1, {
            "verification_uri": "https://www.microsoft.com/link", "user_code": "ABCD-EFGH", "expires_in": 900,
        })
        await read_frames(worker, [prompt, prompt, event("authentication", 2, {"state": "waiting"})])
        worker.telemetry.save()
        messages = [record.getMessage() for record in caplog.records]
        operator_prompts = [message for message in messages if "ABCD-EFGH" in message]
        assert len(operator_prompts) == 1
        assert "https://www.microsoft.com/link" in operator_prompts[0] and "900" in operator_prompts[0]
        assert [frame["event"] for frame in received] == ["authentication"]
        assert worker.events.queue.qsize() == 1
        assert (await worker.events.queue.get()).event == "authentication"
        assert states == [] and not worker.online
        assert worker.state.sequence == 2
        assert "microsoft_device_code" not in worker.telemetry.statistics.events
        assert "ABCD-EFGH" not in json.dumps(worker.diagnostics())
        assert "ABCD-EFGH" not in (tmp_path / "statistics.json").read_text(encoding="utf-8")
        assert all("ABCD-EFGH" not in message for message in messages if message.startswith("maicraft.audit "))

    caplog.set_level(logging.INFO, logger="maicraft.microsoft-test")
    asyncio.run(scenario())


@pytest.mark.parametrize("private_field", ["device_code", "accessToken"])
def test_private_device_fields_are_rejected_at_stdout_boundary(tmp_path, caplog, private_field):
    async def scenario():
        received = []
        worker = supervisor(tmp_path, received, [])
        with pytest.raises(ValidationError):
            await read_frames(worker, [event("microsoft_device_code", 1, {
                "verification_uri": "https://www.microsoft.com/link", "user_code": "ABCD-EFGH",
                "expires_in": 900, private_field: "private-field-must-not-escape",
            })])
        assert received == [] and worker.events.queue.empty()
        assert "private-field-must-not-escape" not in caplog.text and "ABCD-EFGH" not in caplog.text
        assert not (tmp_path / "statistics.json").exists()

    asyncio.run(scenario())


def test_device_prompt_sequence_cannot_be_reused_by_public_event(tmp_path):
    async def scenario():
        received = []
        worker = supervisor(tmp_path, received, [])
        with pytest.raises(ValueError, match="序号|同序号|冲突"):
            await read_frames(worker, [
                event("microsoft_device_code", 1, {
                    "verification_uri": "https://www.microsoft.com/link", "user_code": "ABCD-EFGH", "expires_in": 900,
                }),
                event("authentication", 1, {"state": "authenticated"}),
            ])
        assert received == [] and worker.events.queue.empty() and not worker.online

    asyncio.run(scenario())


def test_older_public_event_cannot_conflict_after_private_prompt(tmp_path):
    async def scenario():
        received = []
        worker = supervisor(tmp_path, received, [])
        with pytest.raises(ValueError, match="序号|同序号|冲突"):
            await read_frames(worker, [
                event("authentication", 1, {"state": "waiting"}),
                event("microsoft_device_code", 2, {
                    "verification_uri": "https://www.microsoft.com/link", "user_code": "ABCD-EFGH", "expires_in": 900,
                }),
                event("spawn", 1, {"username": "RealJavaPlayer", "dimension": "overworld"}),
            ])
        assert [frame["event"] for frame in received] == ["authentication"]
        assert worker.events.queue.qsize() == 1 and not worker.online
        assert worker.username == "AccountCache"

    asyncio.run(scenario())


def test_microsoft_ready_requires_spawn_and_authentication_with_real_profile_name(tmp_path):
    async def scenario():
        received, states = [], []
        worker = supervisor(tmp_path, received, states)
        await read_frames(worker, [
            event("ready", 1, {"capabilities": ["chat_action", "observe"], "minecraft_version": "1.21.1", "experimental": False}),
            event("authentication", 2, {"state": "waiting"}),
            event("spawn", 3, {"username": "RealJavaPlayer", "dimension": "overworld"}),
            event("authentication", 4, {"state": "submitted"}),
        ])
        assert not worker.online and states == []
        assert worker.username == "RealJavaPlayer"
        await read_frames(worker, [event("authentication", 5, {"state": "authenticated"})])
        assert worker.online and states == [True]
        await read_frames(worker, [event("disconnected", 6, {"reason": "test-end"})])
        assert not worker.online and states == [True, False]

    asyncio.run(scenario())


def test_microsoft_authorization_window_extends_worker_startup_timeout(tmp_path):
    runtime = worker_runtime(tmp_path, """
const config = JSON.parse(process.env.MAICRAFT_WORKER_CONFIG);
function emit(event, sequence, payload) {
  process.stdout.write(JSON.stringify({ version: 1, kind: 'event', event, sequence, timestamp: Date.now(), payload }) + '\\n');
}
emit('ready', 1, { capabilities: ['chat_action', 'observe'], minecraft_version: config.version, experimental: false });
emit('authentication', 2, { state: 'waiting' });
setTimeout(() => {
  emit('authentication', 3, { state: 'authenticated' });
  emit('spawn', 4, { username: 'RealJavaPlayer', dimension: 'overworld' });
}, 250);
process.stdin.on('data', () => process.exit(0));
""")

    async def scenario():
        states = []
        worker = supervisor(tmp_path, [], states, root=runtime, startup_timeout_ms=100, stop_timeout_ms=1000)
        try:
            await worker.start()
            assert worker.online and worker.username == "RealJavaPlayer" and states == [True]
            assert worker.telemetry.statistics.sessions == 1
        finally:
            await worker.stop()
        assert worker._process is None and not worker.online

    asyncio.run(scenario())


@pytest.mark.parametrize("failure", ["error", "deadline", "authenticated_eof"])
def test_unauthenticated_microsoft_failure_does_not_restart(tmp_path, failure):
    script = """
function emit(event, sequence, payload) {
  process.stdout.write(JSON.stringify({ version: 1, kind: 'event', event, sequence, timestamp: Date.now(), payload }) + '\\n');
}
emit('ready', 1, { capabilities: ['chat_action', 'observe'], minecraft_version: '1.21.1', experimental: false });
emit('authentication', 2, { state: 'waiting' });
setInterval(() => {}, 1000);
"""
    if failure == "error":
        script += "emit('error', 3, { code: 'microsoft_auth_failed', message: 'Microsoft authentication failed', retryable: false });\n"
    if failure == "authenticated_eof":
        script += "emit('authentication', 3, { state: 'authenticated' }); setTimeout(() => process.exit(0), 20);\n"
    runtime = worker_runtime(tmp_path, script)

    async def scenario():
        worker = supervisor(
            tmp_path, [], [], root=runtime, startup_timeout_ms=100, stop_timeout_ms=1000,
            max_restarts=2, restart_delay_ms=0,
        )
        with pytest.raises((RuntimeError, TimeoutError)):
            await worker.start()
        assert not worker.online and worker._process is None
        assert worker.telemetry.statistics.sessions == 1 and worker.telemetry.statistics.restarts == 0

    asyncio.run(scenario())
