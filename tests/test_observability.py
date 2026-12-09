import asyncio
import json
import logging
import os
import sys

import pytest

from test_plugin import load_entrypoint


def test_aggregate_statistics_roundtrip_and_redacted_audit(tmp_path, caplog):
    load_entrypoint()
    telemetry_type = sys.modules["maicraft_entry.plugin.telemetry"].WorkerTelemetry
    path = tmp_path / "worker-statistics.json"
    logger = logging.getLogger("maicraft.telemetry-test")
    telemetry = telemetry_type(logger, ["private.server", "top-secret"], path)
    caplog.set_level(logging.INFO, logger=logger.name)
    telemetry.audit(
        "tool_result", trace_id="message:7", task_id="task:1", request_id="ipc:2",
        api_token="never-log-this", host="private.server",
        reason="private.server password=top-secret access_token=other-token Bearer abc.def.ghi http://user:pass@proxy.invalid",
    )
    telemetry.completed("observe", "succeeded", 4.5)
    telemetry.completed("observe", "timed_out", 20.0)
    telemetry.statistics.events["danger"] = 1
    telemetry.save()
    restored = telemetry_type(logger, [], path)
    assert restored.statistics.model_dump() == telemetry.statistics.model_dump()
    assert restored.statistics.requests["observe"].completed == 2
    assert restored.statistics.requests["observe"].maximum_ms == 20
    assert not path.with_suffix(".tmp").exists()
    record = json.loads(caplog.records[-1].getMessage().removeprefix("maicraft.audit "))
    assert record["trace_id"] == "message:7" and record["task_id"] == "task:1"
    assert record["api_token"] == record["host"] == "[REDACTED]"
    for secret in ("private.server", "top-secret", "other-token", "abc.def.ghi", "user:pass", "never-log-this"):
        assert secret not in caplog.text
        assert secret not in path.read_text(encoding="utf-8")


def test_invalid_saved_statistics_are_reset_without_raw_content(tmp_path, caplog):
    load_entrypoint()
    telemetry_type = sys.modules["maicraft_entry.plugin.telemetry"].WorkerTelemetry
    path = tmp_path / "worker-statistics.json"
    path.write_text('{"raw_password":"must-not-log"}', encoding="utf-8")
    caplog.set_level(logging.INFO)
    telemetry = telemetry_type(logging.getLogger("maicraft.telemetry-test"), [], path)
    assert telemetry.statistics.sessions == 0
    assert "invalid_statistics" in caplog.text
    assert "must-not-log" not in caplog.text
    telemetry.save()
    assert "raw_password" not in path.read_text(encoding="utf-8")


def test_request_statistics_keep_a_bounded_overflow_bucket():
    load_entrypoint()
    telemetry_type = sys.modules["maicraft_entry.plugin.telemetry"].WorkerTelemetry
    telemetry = telemetry_type(logging.getLogger("maicraft.telemetry-test"), [], None)
    for index in range(100):
        telemetry.completed(f"invalid_action_{index}", "failed", 1.0)
    assert len(telemetry.statistics.requests) == 64
    assert telemetry.statistics.requests["other"].failed == 37
    assert sum(item.completed for item in telemetry.statistics.requests.values()) == 100


def test_real_supervisor_readiness_correlation_metrics_and_restart(tmp_path, caplog, prepared_worker):
    runtime_root, _ = prepared_worker

    async def scenario():
        load_entrypoint()
        host = sys.modules["maicraft_entry.plugin.host"]
        config = sys.modules["maicraft_entry.plugin.config"]
        server = await asyncio.create_subprocess_exec(
            "node", str(runtime_root / "worker/dist/scripts/test-server.js"),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            env={**os.environ, "MAICRAFT_TEST_VERSION": "1.21.1"},
        )
        assert server.stdout is not None
        address = json.loads(await asyncio.wait_for(server.stdout.readline(), 10))
        online_states = asyncio.Queue()

        async def on_event(frame):
            pass

        async def on_state(online):
            await online_states.put(online)

        path = tmp_path / "data/worker-statistics.json"
        connection = config.ConnectionConfig(
            version="1.21.1", port=address["port"], chat_cooldown_ms=1000,
            profiles_folder=str(tmp_path / "profiles"),
        )
        options = config.WorkerConfig(restart_delay_ms=20, stop_timeout_ms=1000)
        worker = host.WorkerSupervisor(
            runtime_root, tmp_path, connection, options, logging.getLogger("maicraft.telemetry-real"),
            on_event, on_state, telemetry_path=path,
        )
        assert not any(worker.diagnostics()["readiness"].values())
        try:
            await worker.start()
            assert await asyncio.wait_for(online_states.get(), 5)
            assert (await worker.request("health", {}, trace_id="message:seven"))["connected"]
            await worker.request("observe", {}, cancellation_id="task:two:step:one")
            assert worker.diagnostics()["snapshot_revision"] is not None
            await worker.request("chat_action", {"text": "first chat payload must stay private"})
            with pytest.raises(RuntimeError, match="deadline_exceeded"):
                await worker.request("chat_action", {"text": "queued timeout payload"}, timeout_ms=100)
            cancelled = asyncio.create_task(worker.request("chat_action", {"text": "queued cancellation payload"}))
            await asyncio.sleep(0.03)
            cancelled.cancel()
            with pytest.raises(asyncio.CancelledError):
                await cancelled
            process = worker._process
            session = worker.session_id
            assert process is not None
            process.kill()
            assert not await asyncio.wait_for(online_states.get(), 5)
            assert await asyncio.wait_for(online_states.get(), 10)
            assert worker.session_id != session
            diagnostics = worker.diagnostics()
            assert diagnostics["readiness"]["online"]
            assert all(isinstance(value, bool) for value in diagnostics["readiness"].values())
            assert diagnostics["pending_requests"] == 0
            assert diagnostics["statistics"]["sessions"] == 2
            assert diagnostics["statistics"]["restarts"] == 1
            assert diagnostics["statistics"]["events"]["ready"] == 2
            assert diagnostics["statistics"]["requests"]["chat_action"]["timed_out"] == 1
            assert diagnostics["statistics"]["requests"]["chat_action"]["cancelled"] == 1
        finally:
            await worker.stop()
            server.terminate()
            await asyncio.wait_for(server.wait(), 5)
        assert worker.diagnostics()["readiness"]["process_running"] is False
        assert path.is_file()
        restored = host.WorkerSupervisor(
            runtime_root, tmp_path, connection, options, logging.getLogger("maicraft.telemetry-restored"),
            on_event, on_state, telemetry_path=path,
        )
        assert restored.diagnostics()["statistics"] == worker.diagnostics()["statistics"]
        audit = [json.loads(record.getMessage().removeprefix("maicraft.audit ")) for record in caplog.records if record.getMessage().startswith("maicraft.audit ")]
        correlated = [record for record in audit if record.get("trace_id") == "message:seven"]
        assert [record["stage"] for record in correlated] == ["ipc_request", "ipc_result"]
        assert correlated[0]["request_id"] == correlated[1]["request_id"]
        assert correlated[1]["code"] == "ok" and correlated[1]["elapsed_ms"] >= 0
        assert any(record.get("trace_id") == "task:two:step:one" for record in audit)
        for payload in ("first chat payload", "queued timeout payload", "queued cancellation payload"):
            assert payload not in caplog.text
            assert payload not in path.read_text(encoding="utf-8")

    caplog.set_level(logging.INFO)
    asyncio.run(scenario())
