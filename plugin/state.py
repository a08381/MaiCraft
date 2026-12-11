from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from typing import Literal, TypedDict, cast


class Vector3(TypedDict):
    x: float
    y: float
    z: float


class ConnectionState(TypedDict):
    state: Literal["connecting", "online", "dead", "disconnected"]
    authenticated: bool


class ServerState(TypedDict):
    host: str
    port: int
    version: str


class PlayerState(TypedDict):
    username: str
    uuid: str | None


class EntityState(TypedDict):
    id: int
    name: str
    type: str
    username: str | None
    position: Vector3
    velocity: Vector3
    distance: float


class InventoryItem(TypedDict):
    slot: int
    name: str
    count: int


class InventoryState(TypedDict):
    items: list[InventoryItem]
    empty_slots: int
    selected_slot: int | None


class BlockState(TypedDict):
    position: Vector3
    name: str
    state_id: int


class TaskState(TypedDict):
    request_id: str
    action: str
    status: Literal["running", "interrupted"]
    started_at: int


class DangerState(TypedDict):
    reason: str
    priority: int
    detected_at: int


class BotSnapshot(TypedDict):
    snapshot_version: Literal[1]
    revision: int
    captured_at: int
    connection: ConnectionState
    server: ServerState
    player: PlayerState
    dimension: str
    position: Vector3 | None
    velocity: Vector3 | None
    health: float | None
    hunger: float | None
    entities: list[EntityState]
    inventory: InventoryState
    blocks: list[BlockState]
    task: TaskState | None
    danger: DangerState | None


@dataclass
class BotState:
    session_id: str = ""
    online: bool = False
    sequence: int = 0
    snapshot: BotSnapshot | None = None


@dataclass(frozen=True)
class BotEvent:
    session_id: str
    sequence: int
    timestamp: int
    event: str
    payload: dict[str, object]


class EventBus:
    def __init__(self) -> None:
        self.queue: asyncio.Queue[BotEvent] = asyncio.Queue(maxsize=128)
        self._seen: deque[tuple[int, str]] = deque(maxlen=128)
        self._sequence = 0
        self.session_id = ""
        self.dropped = 0

    def reset(self, session_id: str) -> None:
        while not self.queue.empty():
            self.queue.get_nowait()
            self.queue.task_done()
        self._seen.clear()
        self._sequence = 0
        self.session_id = session_id
        self.dropped = 0

    def publish(self, frame: dict[str, object], *, enqueue: bool = True) -> bool:
        sequence = cast(int, frame["sequence"])
        event = cast(str, frame["event"])
        if (sequence, event) in self._seen:
            return False
        if sequence <= self._sequence:
            raise ValueError("IPC 事件序号倒序或同序号事件冲突")
        self._sequence = sequence
        self._seen.append((sequence, event))
        if not enqueue:
            return True
        if self.queue.full():
            self.queue.get_nowait()
            self.queue.task_done()
            self.dropped += 1
        self.queue.put_nowait(BotEvent(
            self.session_id, sequence, cast(int, frame["timestamp"]),
            event, cast(dict[str, object], frame["payload"]),
        ))
        return True
