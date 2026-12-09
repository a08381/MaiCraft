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

from plugin.config import ConnectionConfig, WorkerConfig
from plugin.host import WorkerSupervisor
from plugin.state import BotSnapshot
from plugin.worker_build import prepare_worker


async def run(root: Path, port: int) -> None:
    server_dir = root / "vanilla-offline"
    results: list[dict[str, object]] = []
    events: list[dict[str, object]] = []
    transitions: list[dict[str, object]] = []

    async def on_event(frame: dict[str, object]) -> None:
        events.append({**frame, "session_id": worker.session_id})

    async def on_state(online: bool) -> None:
        transitions.append({"session_id": worker.session_id, "online": online})

    worker = WorkerSupervisor(
        await asyncio.to_thread(prepare_worker, Path(__file__).resolve().parents[2], root / "data"), root,
        ConnectionConfig(
            enabled=True, port=port, username="Phase3Bot", version="26.3",
            experimental=True, profiles_folder=str(root / "profiles"),
        ),
        WorkerConfig(startup_timeout_ms=45000, restart_delay_ms=100, max_restarts=1),
        logging.getLogger("maicraft.phase3"), on_event, on_state,
    )

    async def command(text: str) -> None:
        marker = f"PHASE3_COMMAND_{uuid4().hex}"
        offset = (server_dir / "server.log").stat().st_size
        with (server_dir / "commands.jsonl").open("a", encoding="utf-8") as output:
            output.write(f"{text}\nsay {marker}\n")
        async with asyncio.timeout(15):
            while marker not in (server_dir / "server.log").read_bytes()[offset:].decode("utf-8", errors="replace"):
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

    try:
        await worker.start()
        initial = await snapshot_when(lambda state: state["health"] == 20 and len(state["blocks"]) == 27)
        assert initial["snapshot_version"] == 1
        assert initial["connection"] == {"state": "online", "authenticated": True}
        assert initial["server"]["version"] == "26.3"
        assert initial["player"]["username"] == "Phase3Bot"
        assert initial["task"] is None and initial["danger"] is None
        passed("spawn_snapshot", block_count=len(initial["blocks"]), revision=initial["revision"])

        await command("gamerule minecraft:natural_health_regeneration false")
        await command("fill -8 63 -8 8 63 8 minecraft:stone")
        await command("fill -8 64 -8 8 67 8 minecraft:air")
        await command("spawnpoint Phase3Bot 0 64 0")
        await command("tp Phase3Bot 4.5 64 4.5")
        await snapshot_when(lambda state: state["position"] is not None and state["position"]["x"] == 4.5 and state["position"]["y"] == 64)
        await command("tp Phase3Bot 0.5 64 0.5")
        moved = await snapshot_when(lambda state: state["position"] is not None and state["position"]["x"] == 0.5 and state["position"]["y"] == 64)
        assert moved["revision"] > initial["revision"]
        observed = await worker.request("observe", {})
        assert observed["position"] == moved["position"] and observed["snapshot_version"] == 1
        passed("movement_and_observe", position=moved["position"])

        await command("damage Phase3Bot 3 minecraft:generic")
        hurt = await snapshot_when(lambda state: state["health"] is not None and 0 < state["health"] <= 17)
        passed("health_changed", health=hurt["health"])

        await command('summon minecraft:pig 5.5 64 0.5 {NoAI:1b,Tags:["maicraft_phase3"]}')
        nearby = await snapshot_when(lambda state: any(entity["name"] == "pig" and entity["position"]["x"] == 5.5 for entity in state["entities"]))
        pig = next(entity for entity in nearby["entities"] if entity["name"] == "pig" and entity["position"]["x"] == 5.5)
        await command("tp @e[tag=maicraft_phase3] 2.5 64 0.5")
        approached = await snapshot_when(lambda state: any(entity["id"] == pig["id"] and entity["distance"] < pig["distance"] for entity in state["entities"]))
        distance = next(entity["distance"] for entity in approached["entities"] if entity["id"] == pig["id"])
        await command("kill @e[tag=maicraft_phase3]")
        await snapshot_when(lambda state: all(entity["id"] != pig["id"] for entity in state["entities"]))
        passed("entity_spawn_approach_remove", initial_distance=pig["distance"], approached_distance=distance)

        await command("item replace entity Phase3Bot hotbar.0 with minecraft:stone 4")
        inventory = await snapshot_when(lambda state: any(item["slot"] == 36 and item["name"] == "stone" and item["count"] == 4 for item in state["inventory"]["items"]))
        assert inventory["inventory"]["empty_slots"] == 35
        await command("clear Phase3Bot")
        await snapshot_when(lambda state: not state["inventory"]["items"])
        passed("inventory_add_remove", empty_slots_with_item=35)

        await command("setblock 1 64 1 minecraft:gold_block")
        await snapshot_when(lambda state: any(block["name"] == "gold_block" for block in state["blocks"]))
        await command("setblock 1 64 1 minecraft:air")
        await snapshot_when(lambda state: not any(block["name"] == "gold_block" for block in state["blocks"]))
        passed("block_changed")

        marker = f"MAICRAFT_PHASE3_{uuid4().hex}"
        await worker.request("chat_action", {"text": marker})
        async with asyncio.timeout(10):
            while not any(frame["event"] == "chat" and frame["payload"]["message"] == marker for frame in events):
                await asyncio.sleep(0.025)
        passed("public_chat_event")

        await command("kill Phase3Bot")
        async with asyncio.timeout(15):
            while not any(frame["event"] == "death" for frame in events) or not any(frame["event"] == "respawn" for frame in events):
                await asyncio.sleep(0.025)
        await snapshot_when(lambda state: worker.online and state["health"] == 20)
        passed("death_respawn")

        old_session = worker.session_id
        old_state = worker.state
        await command("kick Phase3Bot Phase3 reconnect acceptance")
        await snapshot_when(lambda state: worker.session_id != old_session and worker.online and state["connection"]["state"] == "online" and state["position"] is not None)
        assert old_state.online is False and old_state.snapshot is None
        assert worker.state.session_id == worker.session_id
        passed("reconnect_reset", old_state_cleared=True)

        for session in {frame["session_id"] for frame in events}:
            session_events = [frame for frame in events if frame["session_id"] == session]
            sequences = [frame["sequence"] for frame in session_events]
            assert sequences == sorted(set(sequences))
            snapshots = [frame["payload"] for frame in session_events if frame["event"] == "snapshot"]
            revisions = [payload["snapshot"]["revision"] for payload in snapshots]
            assert revisions == sorted(set(revisions))
            assert len(snapshots[0]["changed"]) == 13
        changed = sorted({field for frame in events if frame["event"] == "snapshot" for field in frame["payload"]["changed"]})
        passed("normalized_sequences", changed=changed, event_count=len(events))
    except (AssertionError, OSError, RuntimeError, TimeoutError) as error:
        results.append({"name": "acceptance_failure", "status": "failed", "error": str(error) or type(error).__name__})
        raise
    finally:
        process = worker._process
        await worker.stop()
        assert worker.state.snapshot is None and not worker.state.online
        report = {
            "finished_at": int(time.time() * 1000), "minecraft_version": "26.3",
            "snapshot_version": 1, "results": results, "transitions": transitions,
            "worker_exit_code": process.returncode if process is not None else None,
            "worker_stopped": worker._process is None,
        }
        (root / "evidence").mkdir(exist_ok=True)
        (root / "evidence" / "phase3-results.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify phase 3 against an isolated Vanilla server started by acceptance-vanilla.mjs.")
    parser.add_argument("root", type=Path)
    parser.add_argument("--port", type=int, default=25566)
    arguments = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    asyncio.run(run(arguments.root.resolve(), arguments.port))
