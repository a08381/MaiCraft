import asyncio
import json
import logging
import sys

import pytest
from jsonschema import ValidationError

from test_plugin import ROOT, load_entrypoint


@pytest.fixture
def snapshot():
    return {
        "snapshot_version": 1, "revision": 1, "captured_at": 1000,
        "connection": {"state": "online", "authenticated": True},
        "server": {"host": "localhost", "port": 25565, "version": "26.3"},
        "player": {"username": "MaiCraft", "uuid": None},
        "dimension": "overworld", "position": {"x": 0, "y": 64, "z": 0},
        "velocity": {"x": 0, "y": 0, "z": 0}, "health": 20, "hunger": 20,
        "entities": [], "inventory": {"items": [], "empty_slots": 36, "selected_slot": 0},
        "blocks": [], "task": None, "danger": None,
    }


def supervisor(tmp_path, received):
    load_entrypoint()

    async def on_event(frame):
        received.append(frame)

    async def on_state(online):
        pass

    return sys.modules["maicraft_entry.plugin.host"].WorkerSupervisor(
        ROOT, tmp_path,
        sys.modules["maicraft_entry.plugin.config"].ConnectionConfig(),
        sys.modules["maicraft_entry.plugin.config"].WorkerConfig(),
        logging.getLogger("maicraft.state-test"), on_event, on_state,
    )


async def read_frames(worker, frames):
    process = await asyncio.create_subprocess_exec(
        sys.executable, "-c", "import sys; print('\\n'.join(sys.argv[1:]), flush=True)",
        *(json.dumps(frame) for frame in frames), stdout=asyncio.subprocess.PIPE,
    )
    worker._process = process
    try:
        await worker._read_stdout()
    finally:
        await process.wait()
        worker._process = None


def test_stdout_snapshot_replacement_and_event_deduplication(tmp_path, snapshot):
    async def scenario():
        received = []
        worker = supervisor(tmp_path, received)
        worker.session_id = "session-one"
        worker.state.session_id = worker.session_id
        worker.events.reset(worker.session_id)
        initial = {
            "version": 1, "kind": "event", "event": "snapshot", "sequence": 1,
            "timestamp": 1000, "payload": {"snapshot": snapshot, "changed": ["position"]},
        }
        moved = {
            **initial, "sequence": 2, "timestamp": 1001,
            "payload": {"snapshot": {**snapshot, "revision": 2, "position": {"x": 1, "y": 64, "z": 0}}, "changed": ["position"]},
        }
        await read_frames(worker, [initial, moved, initial, moved])
        assert worker.state.snapshot == moved["payload"]["snapshot"]
        assert worker.state.sequence == 2
        assert len(received) == worker.events.queue.qsize() == 2
        assert (await worker.events.queue.get()).session_id == "session-one"
        assert (await worker.events.queue.get()).sequence == 2
        await worker._dispatch({
            "version": 1, "kind": "event", "event": "disconnected", "sequence": 3,
            "timestamp": 1002, "payload": {"reason": "test-end"},
        })
        assert worker.state.snapshot is None
        assert worker.state.online is False

    asyncio.run(scenario())


@pytest.mark.parametrize("changes", [{"snapshot_version": 0}, {"health": "invalid"}, {"raw_bot": {}}])
def test_invalid_snapshot_is_rejected_at_stdout_boundary(tmp_path, snapshot, changes):
    async def scenario():
        received = []
        worker = supervisor(tmp_path, received)
        with pytest.raises(ValidationError):
            await read_frames(worker, [{
                "version": 1, "kind": "event", "event": "snapshot", "sequence": 1,
                "timestamp": 1000, "payload": {"snapshot": {**snapshot, **changes}, "changed": ["health"]},
            }])
        assert worker.state.snapshot is None
        assert worker.events.queue.empty()
        assert received == []

    asyncio.run(scenario())


@pytest.mark.parametrize("valid", [False, True])
def test_observe_result_uses_snapshot_boundary(tmp_path, snapshot, valid):
    async def scenario():
        worker = supervisor(tmp_path, [])
        future = asyncio.get_running_loop().create_future()
        worker._pending["observe-one"] = ("observe", future)
        response = {
            "version": 1, "kind": "response", "request_id": "observe-one", "ok": True,
            "result": {**snapshot, "snapshot_version": 1 if valid else 0},
        }
        try:
            if valid:
                await read_frames(worker, [response])
                assert future.result() == snapshot
                assert worker.state.snapshot == snapshot
                assert worker.events.queue.empty()
                return
            with pytest.raises(ValidationError):
                await read_frames(worker, [response])
            assert not future.done()
            assert worker.state.snapshot is None
        finally:
            future.cancel()
            worker._pending.clear()

    asyncio.run(scenario())


def test_event_bus_bounds_conflicts_and_session_reset(tmp_path):
    worker = supervisor(tmp_path, [])
    worker.events.reset("first")
    for sequence in range(1, 130):
        assert worker.events.publish({
            "sequence": sequence, "timestamp": 1000,
            "event": "chat", "payload": {"username": "Tester", "message": "hello", "dimension": "overworld"},
        })
    assert worker.events.queue.qsize() == 128
    assert worker.events.dropped == 1
    assert worker.events.queue.get_nowait().sequence == 2
    assert not worker.events.publish({"sequence": 128, "timestamp": 1000, "event": "chat", "payload": {}})
    with pytest.raises(ValueError, match="事件冲突"):
        worker.events.publish({"sequence": 129, "timestamp": 1000, "event": "spawn", "payload": {}})
    with pytest.raises(ValueError, match="倒序"):
        worker.events.publish({"sequence": 1, "timestamp": 1000, "event": "chat", "payload": {}})
    worker.events.reset("second")
    assert worker.events.queue.empty()
    assert worker.events.dropped == 0
    assert worker.events.publish({"sequence": 1, "timestamp": 1001, "event": "spawn", "payload": {}})
    assert worker.events.queue.get_nowait().session_id == "second"
