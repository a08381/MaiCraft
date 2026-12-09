from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from plugin.config import MinecraftConfig
from plugin.host import WorkerSupervisor
from plugin.tasks import TaskScheduler
from plugin.tools import ToolExecutor
from plugin.worker_build import prepare_worker


async def run(root: Path, port: int) -> None:
    server = root / "vanilla-offline"
    evidence = root / "evidence"
    evidence.mkdir(parents=True, exist_ok=True)
    (root / "runtime").mkdir(parents=True, exist_ok=True)
    results: list[dict[str, object]] = []
    timings: list[dict[str, object]] = []
    scheduler: TaskScheduler | None = None

    async def command(text: str) -> str:
        marker = f"PHASE12_{uuid4().hex}"
        offset = (server / "server.log").stat().st_size
        with (server / "commands.jsonl").open("a", encoding="utf-8") as output:
            output.write(f"{text}\nsay {marker}\n")
        async with asyncio.timeout(20):
            while True:
                output = (server / "server.log").read_bytes()[offset:].decode("utf-8", errors="replace")
                if marker in output:
                    return output
                await asyncio.sleep(0.05)

    async def until(predicate) -> None:
        async with asyncio.timeout(15):
            while not predicate():
                await asyncio.sleep(0.025)

    def passed(name: str, **details: object) -> None:
        results.append({"name": name, "status": "passed", **details})
        print(f"PASS {name}", flush=True)

    async def on_event(frame: dict[str, object]) -> None:
        if frame["event"] == "danger" and frame["payload"]["danger"] is not None and scheduler is not None:
            scheduler.pause("danger")

    async def on_state(online: bool) -> None:
        if not online and scheduler is not None:
            scheduler.pause("connection_lost")

    config = MinecraftConfig.model_validate({
        "connection": {"enabled": True, "port": port, "username": "Phase12Bot", "version": "26.3", "experimental": True, "actions_enabled": True, "profiles_folder": str(root / "profiles")},
        "worker": {"startup_timeout_ms": 60000, "request_timeout_ms": 10000, "max_restarts": 1, "restart_delay_ms": 100},
        "reactive": {"enabled": False},
        "automation": {"enabled": True, "max_duration_ms": 120000},
        "permissions": {"allowed_player_ids": ["acceptance"], "allow_redstone": True, "allow_placement": True, "allow_farming": True},
    })
    worker = WorkerSupervisor(
        await asyncio.to_thread(prepare_worker, Path(__file__).resolve().parents[2], root / "data"),
        root / "runtime", config.connection, config.worker,
        logging.getLogger("maicraft.phase12"), on_event, on_state, config.reactive,
        telemetry_path=evidence / "worker-statistics.json",
    )
    executor = ToolExecutor(worker, config, logging.getLogger("maicraft.phase12"))
    stream = config.connection.stream_id
    args = {"blueprint": "signal-lamp", "origin": {"x": 0, "y": 64, "z": 0}}

    async def tool(name: str, arguments: dict[str, object]) -> dict[str, object]:
        started = time.monotonic()
        result = await executor.execute(name, arguments, "acceptance", stream)
        timings.append({"tool": name, "success": result["success"], "elapsed_ms": round((time.monotonic() - started) * 1000, 3)})
        assert result["success"], result
        return result["result"]

    try:
        await command("setworldspawn 0 64 0")
        await command("forceload add -16 -16 32 16")
        await worker.start()
        await command("fill -8 63 -8 8 63 8 minecraft:stone")
        await command("fill -8 64 -8 8 68 8 minecraft:air")
        await command("tp Phase12Bot 0.5 64 0.5")
        await command("clear Phase12Bot")
        await until(lambda: worker.state.snapshot is not None and worker.state.snapshot["position"]["y"] == 64)
        scheduler = TaskScheduler(executor, root / "tasks", logging.getLogger("maicraft.phase12"))
        scheduler.cancel()
        if scheduler._runner is not None:
            await scheduler._runner
        names = {tool["name"] for tool in executor.catalog()}
        assert {"redstone_inspect", "redstone_operate", "automation_monitor", "automation_build", "automation_run", "farm_maintenance", "inspect_health"} <= names
        denied = await executor.execute("redstone_operate", {"position": {"x": 1, "y": 64, "z": 0}, "powered": True}, "other", stream)
        assert denied["code"] == "permission_denied"
        passed("phase9_catalog_and_permissions")

        missing = await executor.execute("automation_build", args, "acceptance", stream)
        assert missing["code"] == "paused" and missing["result"]["completed"] == 0
        assert missing["result"]["error"] == "missing_material"
        observed = await tool("redstone_inspect", {"positions": [{"x": 1, "y": 64, "z": 0}]})
        assert observed["components"][0]["name"] == "air"
        passed("blueprint_missing_material_has_no_effects")
        await command("give Phase12Bot redstone_lamp 1")
        await command("give Phase12Bot lever 1")
        await until(lambda: len(worker.state.snapshot["inventory"]["items"]) >= 2)
        built = await scheduler.resume("acceptance", stream)
        assert built["success"] and built["result"]["completed"] == 4, built
        output = await command("execute if block 1 65 0 minecraft:lever[powered=false] if block 1 64 0 minecraft:redstone_lamp[lit=false] run say BLUEPRINT_VERIFIED")
        assert "BLUEPRINT_VERIFIED" in output
        passed("blueprint_build_checkpoint_and_material_resume", completed=4)

        cycled = await tool("automation_run", {**args, "cycles": 2})
        assert cycled["status"] == "completed" and cycled["completed"] == 9
        passed("bounded_signal_loop_and_delayed_lamp_verification", cycles=2, steps=9)

        await command("setblock -1 64 0 minecraft:chest")
        monitor = {"checks": [{"position": {"x": -1, "y": 64, "z": 0}, "block": "chest"}], "container": {"x": -1, "y": 64, "z": 0}, "item": "cobblestone", "minimum_count": 1}
        blocked = await scheduler.submit([{"name": "automation_monitor", "arguments": monitor}], "acceptance", stream)
        assert blocked["code"] == "paused" and blocked["result"]["uncertain"] is False, blocked
        await command("item replace block -1 64 0 container.0 with minecraft:cobblestone 1")
        resumed = await scheduler.resume("acceptance", stream)
        assert resumed["success"], resumed
        for slot in range(27):
            await command(f"item replace block -1 64 0 container.{slot} with minecraft:cobblestone 64")
        full = await scheduler.submit([{"name": "automation_monitor", "arguments": monitor}], "acceptance", stream)
        assert full["code"] == "paused" and any(issue["code"] == "container_full" for issue in full["result"]["last_result"]["result"]["issues"]), full
        await command("item replace block -1 64 0 container.26 with minecraft:air")
        assert (await scheduler.resume("acceptance", stream))["success"]
        passed("container_underflow_full_pause_and_resume")

        await command("setblock -2 64 0 minecraft:hopper[facing=down]")
        await command('summon minecraft:item -1.5 65 0.5 {Item:{id:"minecraft:apple",count:1},PickupDelay:0s,Tags:["maicraft_phase12"]}')
        await asyncio.sleep(1)
        collected = await tool("automation_monitor", {"checks": [{"position": {"x": -2, "y": 64, "z": 0}, "block": "hopper"}], "container": {"x": -2, "y": 64, "z": 0}, "item": "apple", "minimum_count": 1})
        assert collected["container"]["count"] == 1
        passed("hopper_production_collection_monitor", count=1)

        await command("setblock 0 63 2 minecraft:farmland[moisture=7]")
        await command("setblock 0 64 2 minecraft:wheat[age=7]")
        await command("give Phase12Bot wheat_seeds 2")
        await until(lambda: any(item["name"] == "wheat_seeds" for item in worker.state.snapshot["inventory"]["items"]))
        crop = await tool("farm_maintenance", {"positions": [{"x": 0, "y": 64, "z": 2}], "replant": True})
        assert crop["harvested"] == crop["replanted"] == 1
        passed("mature_crop_harvest_and_replant", **crop)

        await command("fill 1 64 0 1 65 0 minecraft:air")
        await command("clear Phase12Bot")
        paused = await executor.execute("automation_build", args, "acceptance", stream)
        assert paused["code"] == "paused"
        old_session = worker.session_id
        await command("setblock 1 64 0 minecraft:redstone_lamp[lit=false]")
        scheduler._checkpoint.uncertain = True
        scheduler._save()
        assert worker._process is not None
        worker._process.kill()
        await until(lambda: worker.online and worker.session_id != old_session)
        await command("tp Phase12Bot 0.5 64 0.5")
        await command("give Phase12Bot lever 1")
        await until(lambda: worker.state.snapshot is not None and any(item["name"] == "lever" for item in worker.state.snapshot["inventory"]["items"]))
        scheduler = TaskScheduler(executor, root / "tasks", logging.getLogger("maicraft.phase12"))
        recovered = await scheduler.resume("acceptance", stream)
        assert recovered["success"] and recovered["result"]["completed"] == 4, recovered
        passed("persisted_blueprint_reconciles_after_real_worker_restart", checkpoint=4, replayed_lamp=False)

        before = await tool("inspect_health", {})
        baseline = before["pending_requests"]
        for _ in range(50):
            await tool("redstone_inspect", {"positions": [{"x": 1, "y": 64, "z": 0}]})
        after = await tool("inspect_health", {})
        assert after["pending_requests"] == baseline == 0
        assert after["statistics"]["restarts"] >= 1
        assert before["worker"]["runtime"]["listeners"] == after["worker"]["runtime"]["listeners"]
        memory_delta = after["worker"]["runtime"]["memory"]["rss"] - before["worker"]["runtime"]["memory"]["rss"]
        assert memory_delta < 64 * 1024 * 1024
        passed("readiness_persisted_metrics_and_50_request_stability", pending=0, rss_delta_bytes=memory_delta, listeners_stable=True, requests=after["statistics"]["requests"])
    finally:
        process = worker._process
        await worker.stop()
        (evidence / "phase12-results.json").write_text(json.dumps({
            "results": results, "timings": timings, "diagnostics": worker.diagnostics(),
            "worker_stopped": worker._process is None, "exit_code": process.returncode if process is not None else None,
        }, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--port", type=int, default=25566)
    arguments = parser.parse_args()
    asyncio.run(run(arguments.root.resolve(), arguments.port))
