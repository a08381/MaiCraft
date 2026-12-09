import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager

import pytest
from maibot_sdk import PluginContext
from maibot_sdk.context import PluginPaths

from test_plugin import load_entrypoint


@asynccontextmanager
async def running_tools(
    tmp_path, prepared_worker, version="1.21.1", restricted=False, *, llm=None, allowed_stream_ids=None, chat_cooldown_ms=1000, automation=False,
):
    runtime_root, data_dir = prepared_worker
    server = await asyncio.create_subprocess_exec(
        "node", str(runtime_root / "worker/dist/scripts/test-server.js"),
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        env={**os.environ, "MAICRAFT_TEST_VERSION": version, "MAICRAFT_TEST_AUTOMATION": "1" if automation else "0"},
    )
    assert server.stdout is not None
    plugin = load_entrypoint().create_plugin()

    async def rpc(method, plugin_id, payload):
        if method == "cap.call":
            return await llm(payload)
        return {"accepted": True}

    plugin._set_context(PluginContext(
        "maicraft.minecraft-adapter", rpc_call=rpc,
        paths=PluginPaths(data_dir=data_dir, runtime_dir=tmp_path / "runtime"),
    ))
    try:
        address = json.loads(await asyncio.wait_for(server.stdout.readline(), 10))
        config = plugin.get_default_config()
        config["connection"].update({
            "enabled": True, "port": address["port"], "version": version,
            "experimental": version == "26.3", "chat_cooldown_ms": chat_cooldown_ms,
            "actions_enabled": automation,
        })
        config["worker"].update({"max_restarts": 0, "stop_timeout_ms": 1000, "request_timeout_ms": 10000})
        config["reactive"]["enabled"] = False
        config["automation"]["enabled"] = automation
        if automation:
            config["permissions"].update({"allow_placement": True, "allow_redstone": True, "allow_farming": True})
        config["permissions"]["allowed_player_ids"] = ["Owner"] if restricted else []
        config["permissions"]["allowed_stream_ids"] = allowed_stream_ids or []
        config["models"]["enabled"] = llm is not None
        config["behavior"]["reply_cooldown_ms"] = 0
        plugin.set_plugin_config(config)
        await plugin.on_load()
        assert plugin._worker is not None and plugin._worker.online
        if automation:
            async with asyncio.timeout(5):
                while json.loads(await server.stdout.readline()).get("event") != "movement_ready":
                    pass
        await plugin._worker.request("observe", {})
        yield plugin, server
    finally:
        await plugin.on_unload()
        server.terminate()
        await asyncio.wait_for(server.wait(), 5)


@pytest.mark.parametrize("version", ["1.21.1", "26.3"])
def test_real_tools_sdk_scope_permissions_and_schema(tmp_path, version, prepared_worker):
    async def scenario():
        async with running_tools(tmp_path, prepared_worker, version) as (plugin, _):
            context = {"platform": "minecraft", "group_id": "minecraft:public", "user_id": "Tester"}
            components = {item["name"]: item for item in plugin.get_components() if item["type"] == "TOOL"}
            assert {"observe_self", "task_control"} <= components.keys()
            assert not {"navigate", "mine", "place", "combat"} & components.keys()
            assert components["observe_self"]["platforms"] == ["minecraft"]
            assert components["observe_self"]["chat_scope"] == "group"
            assert not {"group_id", "user_id", "platform"} & components["observe_self"]["metadata"]["parameters_raw"]["properties"].keys()
            observed = await plugin.observe_self(**context)
            assert observed["success"] and observed["result"]["health"] == 20
            entities = await plugin.observe_entities(radius=4, **context)
            assert entities["success"] and "entities" in entities["result"]
            invalid = await plugin.observe_entities(radius=33, **context)
            assert invalid["success"] is False and invalid["code"] == "invalid_arguments"
            wrong_stream = await plugin.observe_self(**{**context, "group_id": "another-server"})
            assert wrong_stream["code"] == "wrong_stream"
            denied = await plugin.mine(position={"x": 8, "y": 63, "z": 8}, **context)
            assert denied["code"] == "permission_denied"
            catalog = {tool["name"] for tool in plugin._executor.catalog()}
            assert {"observe_self", "task_control"} <= catalog and "mine" not in catalog
            inspection = await plugin.task_control(operation="inspect", **context)
            assert inspection["success"] and inspection["result"]["status"] == "idle"
            unknown = await plugin._executor.execute("eval", {"code": "anything"}, "Tester", "minecraft:public")
            assert unknown["code"] == "invalid_arguments"

    asyncio.run(scenario())


def test_sdk_mutation_registration_requires_version_and_explicit_permission():
    plugin = load_entrypoint().create_plugin()
    config = plugin.get_default_config()
    config["connection"].update({"actions_enabled": True, "version": "26.3", "experimental": False})
    config["permissions"]["allow_mining"] = True
    plugin.set_plugin_config(config)
    assert "mine" not in {component["name"] for component in plugin.get_components()}
    config["connection"]["experimental"] = True
    plugin.set_plugin_config(config)
    names = {component["name"] for component in plugin.get_components()}
    assert "mine" in names and "place" not in names


def test_sdk_spoof_cannot_authorize_restricted_player(tmp_path, prepared_worker):
    async def scenario():
        async with running_tools(tmp_path, prepared_worker, restricted=True) as (plugin, _):
            rejected = await plugin.observe_self(platform="minecraft", group_id="minecraft:public", user_id="Owner")
            assert rejected["code"] == "context_unverified"
            verified = await plugin._executor.execute("observe_self", {}, "Owner", "minecraft:public")
            assert verified["success"]
            denied = await plugin._executor.execute("observe_self", {}, "Intruder", "minecraft:public")
            assert denied["code"] == "permission_denied"

    asyncio.run(scenario())


def test_real_task_checkpoints_validate_whole_plan_and_do_not_replay_cancelled_chat(tmp_path, prepared_worker):
    async def scenario():
        async with running_tools(tmp_path, prepared_worker) as (plugin, server):
            executor = plugin._executor
            scheduler = plugin._scheduler
            assert executor is not None and scheduler is not None
            invalid = await scheduler.submit([
                {"name": "chat_action", "arguments": {"text": "must never send"}},
                {"name": "mine", "arguments": {"position": {"x": "bad", "y": 63, "z": 8}}},
            ], "Tester", "minecraft:public")
            assert invalid["code"] == "invalid_plan" and scheduler.inspect()["status"] == "idle"
            unauthorized = await scheduler.submit([
                {"name": "chat_action", "arguments": {"text": "denied plan must never send"}},
                {"name": "mine", "arguments": {"position": {"x": 8, "y": 63, "z": 8}}},
            ], "Tester", "minecraft:public")
            assert unauthorized["code"] == "permission_denied" and scheduler.inspect()["status"] == "idle"
            completed = await scheduler.submit([
                {"name": "observe_self", "arguments": {}},
                {"name": "inspect_inventory", "arguments": {}},
            ], "Tester", "minecraft:public")
            assert completed["success"] and completed["result"]["completed"] == 2
            checkpoint = json.loads((prepared_worker[1] / "task-checkpoint.json").read_text(encoding="utf-8"))
            assert checkpoint["status"] == "completed" and checkpoint["in_flight"] is False
            await executor.execute("chat_action", {"text": "prime cooldown"}, "Tester", "minecraft:public")
            assert json.loads(await asyncio.wait_for(server.stdout.readline(), 5))["message"] == "prime cooldown"
            submission = asyncio.create_task(scheduler.submit([
                {"name": "chat_action", "arguments": {"text": "paused before submission"}},
                {"name": "chat_action", "arguments": {"text": "must not follow"}},
            ], "Tester", "minecraft:public"))
            async with asyncio.timeout(5):
                while not scheduler.inspect().get("in_flight") or not plugin._worker._pending:
                    await asyncio.sleep(0.01)
            assert (await executor.execute("task_control", {"operation": "pause"}, "Tester", "minecraft:public"))["success"]
            paused = await asyncio.wait_for(submission, 5)
            assert paused["code"] == "paused" and paused["result"]["completed"] == 0
            assert (await scheduler.resume("Tester", "minecraft:public"))["code"] == "cannot_resume"
            assert not plugin._worker._pending
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(server.stdout.readline(), 1.1)

    asyncio.run(scenario())


def test_task_external_cancellation_stops_owned_child_and_does_not_hang_unload(tmp_path, prepared_worker):
    async def scenario():
        async with running_tools(tmp_path, prepared_worker) as (plugin, server):
            executor = plugin._executor
            scheduler = plugin._scheduler
            await executor.execute("chat_action", {"text": "prime"}, "Tester", "minecraft:public")
            await asyncio.wait_for(server.stdout.readline(), 5)
            submission = asyncio.create_task(scheduler.submit([
                {"name": "chat_action", "arguments": {"text": "cancel on unload"}},
            ], "Tester", "minecraft:public"))
            async with asyncio.timeout(5):
                while not scheduler.inspect().get("in_flight") or not plugin._worker._pending:
                    await asyncio.sleep(0.01)
            submission.cancel()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(submission, 5)
            assert scheduler._runner is None
            assert scheduler.inspect()["status"] == "paused"
            assert not plugin._worker._pending
            await asyncio.wait_for(plugin.on_unload(), 5)

    asyncio.run(scenario())


def test_disallowed_stream_never_enters_dedicated_conversation(tmp_path, prepared_worker):
    async def scenario():
        calls = []

        async def llm(payload):
            calls.append(payload["args"]["task_name"])
            return {"success": True, "response": '{"mode":"reply","reason":"mentioned","reply_context":"问好"}'}

        async with running_tools(tmp_path, prepared_worker, llm=llm, allowed_stream_ids=["another-stream"]) as (plugin, server):
            await asyncio.wait_for(plugin._messages.join(), 5)
            assert calls == []
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(server.stdout.readline(), 0.2)

    asyncio.run(scenario())


def test_resumed_task_keeps_conversation_free_for_following_cancel(tmp_path, prepared_worker):
    async def scenario():
        calls = 0
        cancelled = asyncio.Event()
        active = {}

        async def llm(payload):
            nonlocal calls
            if payload["args"]["task_name"] == "replyer":
                return {"success": True, "response": "任务状态更新了。"}
            calls += 1
            if calls == 1:
                return {"success": True, "response": '{"mode":"ignore","reason":"initial"}'}
            operation = "resume" if calls == 2 else "cancel"
            if operation == "cancel":
                async with asyncio.timeout(1):
                    while not active["plugin"]._scheduler.inspect()["in_flight"] or not active["plugin"]._worker._pending:
                        await asyncio.sleep(0.01)
                cancelled.set()
            return {"success": True, "response": json.dumps({
                "mode": "act", "reason": "explicit_control", "report": False,
                "tool_calls": [{"name": "task_control", "arguments": {"operation": operation}}],
            })}

        async with running_tools(tmp_path, prepared_worker, llm=llm, chat_cooldown_ms=5000) as (plugin, server):
            active["plugin"] = plugin
            await asyncio.wait_for(plugin._messages.join(), 5)
            scheduler = plugin._scheduler
            task_module = sys.modules["maicraft_entry.plugin.tasks"]
            scheduler._checkpoint = task_module.TaskCheckpoint(
                task_id="checkpoint-resume", status="paused",
                steps=[task_module.TaskStep(name="chat_action", arguments={"text": "resumed chat must cancel"})],
                player_id="Tester", stream_id="minecraft:public", session_id=plugin._worker.session_id,
                dimension=plugin._worker.state.snapshot["dimension"],
            )
            scheduler._save()
            await plugin._executor.execute("chat_action", {"text": "prime resume cooldown"}, "Tester", "minecraft:public")
            assert json.loads(await asyncio.wait_for(server.stdout.readline(), 5))["message"] == "prime resume cooldown"
            server.stdin.write(b"chat\nchat\n")
            await server.stdin.drain()
            await asyncio.wait_for(cancelled.wait(), 1.5)
            await asyncio.wait_for(plugin._messages.join(), 5)
            async with asyncio.timeout(5):
                while scheduler._runner is not None:
                    await asyncio.sleep(0.01)
            assert scheduler.inspect()["status"] == "cancelled"
            assert scheduler.inspect()["completed"] == 0
            assert not plugin._worker._pending

    asyncio.run(scenario())


def test_runner_cancels_supervisor_before_unload_gracefully_reaps_worker(tmp_path, prepared_worker):
    async def scenario():
        async with running_tools(tmp_path, prepared_worker, chat_cooldown_ms=5000) as (plugin, server):
            worker = plugin._worker
            await worker.request("chat_action", {"text": "prime runner shutdown"})
            assert json.loads(await asyncio.wait_for(server.stdout.readline(), 5))["message"] == "prime runner shutdown"
            queued = asyncio.create_task(worker.request("chat_action", {"text": "must not survive runner shutdown"}))
            async with asyncio.timeout(5):
                while not worker._pending:
                    await asyncio.sleep(0.01)
            process = worker._process
            supervisor_task = worker._task
            readers = [
                task for task in asyncio.all_tasks()
                if task.get_coro().__qualname__ in {
                    "WorkerSupervisor._read_stdout", "WorkerSupervisor._read_stderr",
                }
            ]
            assert process is not None and supervisor_task is not None and len(readers) == 2
            supervisor_task.cancel()
            for reader in readers:
                reader.cancel()
            await asyncio.wait_for(asyncio.gather(supervisor_task, *readers, return_exceptions=True), 5)
            with pytest.raises(RuntimeError):
                await asyncio.wait_for(queued, 5)
            assert process.returncode == 0
            assert worker._process is None and not worker.online
            assert not worker._pending
            await asyncio.wait_for(worker.stop(), 5)
            assert worker._task is None
            with pytest.raises(TimeoutError):
                await asyncio.wait_for(server.stdout.readline(), 0.2)

    asyncio.run(scenario())
