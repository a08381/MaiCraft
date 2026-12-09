import asyncio
import json
import sys
import time

import pytest

from test_plugin import ROOT, load_entrypoint
from test_tools_tasks import running_tools


def test_blueprint_graph_materials_and_compiled_bounds():
    load_entrypoint()
    module = sys.modules["maicraft_entry.plugin.automation"]
    blueprint = json.loads((ROOT / "blueprints/signal-lamp.json").read_text(encoding="utf-8"))
    assert module.Blueprint.model_validate(blueprint).id == "signal-lamp"
    for invalid in (
        {**blueprint, "materials": {"lever": 2}},
        {**blueprint, "hazards": ["lava"]},
        {**blueprint, "pause_points": []},
        {**blueprint, "blocks": list(reversed(blueprint["blocks"]))},
        {**blueprint, "switch": "missing"},
    ):
        with pytest.raises(ValueError):
            module.Blueprint.model_validate(invalid)
    plans = module.AutomationPlans(ROOT)
    steps, metadata = plans.expand("automation_build", {"blueprint": "signal-lamp", "origin": {"x": 0, "y": 64, "z": 0}}, "26.3")
    assert [step["name"] for step in steps] == ["place", "automation_monitor", "place", "automation_monitor"]
    assert plans.reconcile_plan(metadata, steps, "26.3")
    assert not plans.reconcile_plan(metadata, list(reversed(steps)), "26.3")
    cycles, _ = plans.expand("automation_run", {"blueprint": "signal-lamp", "origin": {"x": 0, "y": 64, "z": 0}, "cycles": 6}, "26.3")
    assert len(cycles) == 25
    task_module = sys.modules["maicraft_entry.plugin.tasks"]
    with pytest.raises(ValueError):
        task_module.TaskCheckpoint(
            task_id="invalid", status="paused", steps=steps, completed=5,
            player_id="Tester", stream_id="minecraft:public", session_id="old", dimension="overworld",
        )
    with pytest.raises(ValueError):
        task_module.TaskCheckpoint(
            task_id="invalid", status="paused", steps=steps, automation={"kind": "automation_build"},
            player_id="Tester", stream_id="minecraft:public", session_id="old", dimension="overworld",
        )


def test_corrupt_persisted_checkpoint_refused_without_effects(tmp_path, prepared_worker):
    async def scenario():
        async with running_tools(tmp_path, prepared_worker) as (plugin, _):
            path = prepared_worker[1] / "task-checkpoint.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('{"password":"must-not-log","automation":{"kind":"automation_build"}}', encoding="utf-8")
            scheduler = sys.modules["maicraft_entry.plugin.tasks"].TaskScheduler(plugin._executor, path.parent, plugin.ctx.logger)
            assert scheduler.inspect() == {"status": "invalid_checkpoint"}
            assert (await scheduler.resume("Tester", "minecraft:public"))["code"] == "not_paused"
            assert path.read_text(encoding="utf-8").startswith('{"password"')
            assert not plugin._worker._pending

    asyncio.run(scenario())


@pytest.mark.parametrize("version", ["1.21.1", "26.3"])
def test_live_automation_preflight_monitor_and_verified_recovery(tmp_path, version, prepared_worker):
    async def scenario():
        async with running_tools(tmp_path, prepared_worker, version, automation=True) as (plugin, server):
            executor = plugin._executor
            scheduler = plugin._scheduler
            args = {"blueprint": "signal-lamp", "origin": {"x": 10, "y": 64, "z": 8}}
            missing = await executor.execute("automation_build", args, "Tester", "minecraft:public")
            assert missing["code"] == "paused"
            assert missing["result"]["completed"] == 0 and missing["result"]["error"] == "missing_material"
            assert missing["result"]["last_result"]["missing"] == {"redstone_lamp": 1, "lever": 1}
            scheduler.cancel()
            invalid = await executor.execute("automation_run", {**args, "cycles": 7}, "Tester", "minecraft:public")
            assert invalid["code"] == "invalid_arguments"
            mixed = await scheduler.submit([
                {"name": "chat_action", "arguments": {"text": "must not send"}},
                {"name": "automation_build", "arguments": args},
            ], "Tester", "minecraft:public")
            assert mixed["code"] == "invalid_plan"
            server.stdin.write(b"automation-fixture\n")
            await server.stdin.drain()
            async with asyncio.timeout(5):
                while not any(block["name"] == "wheat" for block in plugin._worker.state.snapshot["blocks"]):
                    await asyncio.sleep(0.02)
            monitored = await executor.execute("automation_monitor", {"checks": [{"position": {"x": 11, "y": 64, "z": 8}, "block": "redstone_lamp", "properties": {"lit": False}}]}, "Tester", "minecraft:public")
            assert monitored["success"]
            blocked = await scheduler.submit([{"name": "automation_monitor", "arguments": {"checks": [{"position": {"x": 11, "y": 64, "z": 8}, "block": "diamond_block"}], "verify_timeout_ms": 100}}], "Tester", "minecraft:public")
            assert blocked["code"] == "paused" and blocked["result"]["uncertain"] is False, blocked
            scheduler.cancel()
            task_module = sys.modules["maicraft_entry.plugin.tasks"]
            steps, metadata = executor.automation.expand("automation_build", args, version)
            scheduler._checkpoint = task_module.TaskCheckpoint(
                task_id="interrupted-blueprint", status="paused", steps=steps,
                player_id="Tester", stream_id="minecraft:public", session_id="old-session",
                dimension=plugin._worker.state.snapshot["dimension"], uncertain=True,
                automation=metadata, deadline_ms=int(time.time() * 1000) + 10000,
            )
            scheduler._prepared = []
            scheduler._save()
            recovered = await scheduler.resume("Tester", "minecraft:public")
            assert recovered["code"] == "paused" and recovered["result"]["completed"] == 1
            assert recovered["result"]["uncertain"] is False
            assert recovered["result"]["session_id"] == plugin._worker.session_id
            assert recovered["result"]["last_result"]["missing"] == {"lever": 1}
            diagnostics = await executor.execute("inspect_health", {}, "Tester", "minecraft:public")
            assert diagnostics["result"]["readiness"]["online"]
            assert diagnostics["result"]["statistics"]["requests"]["redstone_inspect"]["succeeded"] >= 1

    asyncio.run(scenario())
