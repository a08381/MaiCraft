from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from collections.abc import Callable
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from plugin.config import MinecraftConfig
from plugin.host import WorkerSupervisor
from plugin.state import BotSnapshot
from plugin.tasks import TaskScheduler
from plugin.tools import ToolExecutor
from plugin.worker_build import prepare_worker


async def run(root: Path, port: int) -> None:
    server = root / "vanilla-offline"
    results: list[dict[str, object]] = []
    events: list[dict[str, object]] = []
    scheduler: TaskScheduler | None = None

    async def command(text: str) -> str:
        marker = f"PHASE8_{uuid4().hex}"
        offset = (server / "server.log").stat().st_size
        with (server / "commands.jsonl").open("a", encoding="utf-8") as output:
            output.write(f"{text}\nsay {marker}\n")
        async with asyncio.timeout(15):
            while True:
                output = (server / "server.log").read_bytes()[offset:].decode("utf-8", errors="replace")
                if marker in output:
                    return output
                await asyncio.sleep(0.05)

    async def snapshot_when(predicate: Callable[[BotSnapshot], bool]) -> BotSnapshot:
        async with asyncio.timeout(15):
            while True:
                snapshot = worker.state.snapshot
                if snapshot is not None and predicate(snapshot):
                    return snapshot
                await asyncio.sleep(0.025)

    def passed(name: str, **evidence: object) -> None:
        results.append({"name": name, "status": "passed", **evidence})
        print(f"PASS {name}", flush=True)

    async def on_event(frame: dict[str, object]) -> None:
        events.append(frame)
        if frame["event"] == "danger" and frame["payload"]["danger"] is not None and scheduler is not None:
            scheduler.pause("danger")

    async def on_state(online: bool) -> None:
        if not online and scheduler is not None:
            scheduler.pause("connection_lost")

    config = MinecraftConfig.model_validate({
        "connection": {"enabled": True, "port": port, "username": "Phase8Bot", "version": "26.3", "experimental": True, "actions_enabled": True, "profiles_folder": str(root / "profiles")},
        "worker": {"startup_timeout_ms": 60000, "request_timeout_ms": 30000, "max_restarts": 1, "restart_delay_ms": 100},
        "reactive": {"cooldown_ms": 300},
        "permissions": {"allowed_player_ids": ["acceptance"], **{f"allow_{domain}": True for domain in (
            "movement", "interaction", "mining", "placement", "inventory", "crafting", "combat", "collection",
        )}},
    })
    worker = WorkerSupervisor(
        await asyncio.to_thread(prepare_worker, Path(__file__).resolve().parents[2], root / "data"),
        root, config.connection, config.worker,
        logging.getLogger("maicraft.phase8"), on_event, on_state, config.reactive,
    )
    executor = ToolExecutor(worker, config, logging.getLogger("maicraft.phase8"))

    async def tool(name: str, arguments: dict[str, object]) -> dict[str, object]:
        result = await executor.execute(name, arguments, "acceptance", config.connection.stream_id)
        assert result["success"], result
        return result["result"]

    try:
        await command("setworldspawn 0 64 0")
        await command("forceload add -16 -16 16 16")
        await command("gamerule minecraft:natural_health_regeneration false")
        await worker.start()
        await command("fill -16 63 -16 16 63 16 minecraft:stone")
        await command("fill -16 64 -16 16 68 16 minecraft:air")
        await command("clear Phase8Bot")
        await command('kill @e[tag=maicraft_phase8]')
        await command("tp Phase8Bot 0.5 64 0.5")
        await snapshot_when(lambda state: state["position"] is not None and state["position"]["y"] == 64 and state["danger"] is None)
        scheduler = TaskScheduler(executor, root / "tasks", logging.getLogger("maicraft.phase8"))
        health = await worker.request("health", {})
        assert {"navigate", "mine", "place", "craft_process", "combat", "collect_and_deliver"} <= set(health["capabilities"])
        passed("native_product_capabilities", capabilities=health["capabilities"])

        for name in ("observe_self", "observe_entities", "inspect_blocks", "inspect_inventory", "inspect_environment", "inspect_task"):
            await tool(name, {})
        denied = await executor.execute("navigate", {"target": {"x": 1, "y": 64, "z": 0}}, "other", config.connection.stream_id)
        assert denied["code"] == "permission_denied"
        invalid = await executor.execute("navigate", {"target": {"x": 1, "y": 64, "z": 0}, "eval": "x"}, "acceptance", config.connection.stream_id)
        assert invalid["code"] == "invalid_arguments"
        passed("observations_and_permission_boundary")

        await tool("navigate", {"target": {"x": 3.5, "y": 64, "z": 0.5}, "range": 1})
        await tool("navigate", {"target": {"x": 0.5, "y": 64, "z": 0.5}, "range": 1})
        passed("bounded_navigation", position=worker.state.snapshot["position"])
        await command("tp Phase8Bot 0.5 64 0.5")
        await snapshot_when(lambda state: state["position"] is not None and state["position"]["x"] == 0.5)

        await command("give Phase8Bot cobblestone 8")
        await command("give Phase8Bot diamond_pickaxe 1")
        await snapshot_when(lambda state: any(item["name"] == "cobblestone" for item in state["inventory"]["items"]))
        await tool("place", {"position": {"x": 1, "y": 64, "z": 0}, "item": "cobblestone"})
        await tool("mine", {"position": {"x": 1, "y": 64, "z": 0}})
        await tool("build_structure", {"blocks": [
            {"position": {"x": 1, "y": 64, "z": 1}, "item": "cobblestone"},
            {"position": {"x": 1, "y": 65, "z": 1}, "item": "cobblestone"},
        ]})
        passed("place_mine_and_structure")
        await command("fill 1 64 1 1 65 1 minecraft:air")

        await tool("inventory_action", {"operation": "select", "slot": 0})
        await command("give Phase8Bot oak_log 1")
        await snapshot_when(lambda state: any(item["name"] == "oak_log" for item in state["inventory"]["items"]))
        await tool("craft_process", {"item": "oak_planks", "count": 4})
        await snapshot_when(lambda state: any(item["name"] == "oak_planks" and item["count"] >= 4 for item in state["inventory"]["items"]))
        passed("inventory_and_crafting")

        await command("setblock -1 64 0 minecraft:lever[face=floor,facing=north,powered=false]")
        await tool("interact", {"position": {"x": -1, "y": 64, "z": 0}, "operation": "activate"})
        output = await command("execute if block -1 64 0 minecraft:lever[powered=true] run say PHASE8_LEVER_POWERED")
        assert "PHASE8_LEVER_POWERED" in output
        await command("setblock -1 64 1 minecraft:chest")
        opened = await tool("interact", {"position": {"x": -1, "y": 64, "z": 1}, "operation": "open"})
        assert "window_id" in opened
        await tool("interact", {"position": {"x": -1, "y": 64, "z": 1}, "operation": "close"})
        passed("interaction_and_container")

        await command('summon minecraft:pig 2.5 64 0.5 {NoAI:1b,PersistenceRequired:1b,Tags:["maicraft_phase8"]}')
        snapshot = await snapshot_when(lambda state: any(entity["name"] == "pig" for entity in state["entities"]))
        pig = next(entity for entity in snapshot["entities"] if entity["name"] == "pig")
        await tool("combat", {"entity_id": pig["id"], "operation": "attack", "attacks": 1})
        passed("finite_combat", entity_id=pig["id"])
        await command('kill @e[tag=maicraft_phase8]')

        await command('summon minecraft:item 3.5 64 0.5 {Item:{id:"minecraft:apple",count:1},PickupDelay:0s,Tags:["maicraft_phase8"]}')
        snapshot = await snapshot_when(lambda state: any(entity["name"] == "item" and entity["position"]["x"] > 3 for entity in state["entities"]))
        item = next(entity for entity in snapshot["entities"] if entity["name"] == "item" and entity["position"]["x"] > 3)
        await tool("collect_and_deliver", {"entity_id": item["id"], "target": {"x": 0.5, "y": 64, "z": 0.5}, "item": "apple", "count": 1})
        passed("collect_and_deliver")

        await command("setblock 4 64 0 minecraft:dirt")
        compound = await scheduler.submit([
            {"name": "navigate", "arguments": {"target": {"x": 3.5, "y": 64, "z": 0.5}, "range": 1}},
            {"name": "mine", "arguments": {"position": {"x": 4, "y": 64, "z": 0}}},
            {"name": "navigate", "arguments": {"target": {"x": 4.5, "y": 64, "z": 0.5}, "range": 0}},
            {"name": "navigate", "arguments": {"target": {"x": 0.5, "y": 64, "z": 0.5}, "range": 1}},
            {"name": "inventory_action", "arguments": {"operation": "toss", "item": "dirt", "count": 1}},
        ], "acceptance", config.connection.stream_id)
        assert compound["success"], compound
        assert scheduler.inspect()["completed"] == 5
        saved = TaskScheduler(executor, root / "tasks", logging.getLogger("maicraft.phase8"))
        assert saved.inspect()["status"] == "completed"
        passed("compound_task_and_persisted_checkpoint", completed=5)

        before = len(events)
        started = time.time() * 1000
        running = asyncio.create_task(scheduler.submit([
            {"name": "navigate", "arguments": {"target": {"x": 12.5, "y": 64, "z": 0.5}, "range": 0}},
            {"name": "chat_action", "arguments": {"text": "SHOULD_NOT_EXECUTE_PHASE8"}},
        ], "acceptance", config.connection.stream_id))
        await asyncio.sleep(0.1)
        await command("damage Phase8Bot 13 minecraft:generic")
        paused = await running
        assert not paused["success"] and scheduler.inspect()["completed"] == 0, paused
        danger_events = [frame for frame in events[before:] if frame["event"] == "danger" and frame["payload"]["danger"] is not None]
        assert danger_events
        await asyncio.sleep(0.5)
        assert len([frame for frame in events[before:] if frame["event"] == "danger" and frame["payload"]["danger"] is not None]) == 1
        assert "SHOULD_NOT_EXECUTE_PHASE8" not in (server / "server.log").read_text(encoding="utf-8", errors="replace")
        passed("local_reactive_preemption_and_no_jitter", latency_ms=danger_events[0]["timestamp"] - started, danger=danger_events[0]["payload"])
        await command("effect give Phase8Bot minecraft:instant_health 1 5")
        await snapshot_when(lambda state: state["danger"] is None)
        resumed = await scheduler.resume("acceptance", config.connection.stream_id)
        assert resumed["code"] == "cannot_resume"
        passed("uncertain_step_not_replayed")
    finally:
        process = worker._process
        await worker.stop()
        (root / "evidence").mkdir(exist_ok=True)
        (root / "evidence" / "phase8-results.json").write_text(json.dumps({
            "results": results, "events": events, "worker_stopped": worker._process is None,
            "exit_code": process.returncode if process is not None else None,
        }, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--port", type=int, default=25566)
    arguments = parser.parse_args()
    asyncio.run(run(arguments.root.resolve(), arguments.port))
