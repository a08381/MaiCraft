from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections.abc import Awaitable, Callable
from contextlib import suppress
from pathlib import Path
from typing import Literal, cast
from uuid import uuid4

from jsonschema import Draft7Validator, ValidationError

from .config import ConnectionConfig, ReactiveConfig, WorkerConfig
from .state import BotSnapshot, BotState, EventBus
from .telemetry import WorkerTelemetry

EventHandler = Callable[[dict[str, object]], Awaitable[None]]
StateHandler = Callable[[bool], Awaitable[None]]
MAX_FRAME_BYTES = 65536


class WorkerSupervisor:
    def __init__(
        self,
        root: Path,
        runtime_dir: Path,
        connection: ConnectionConfig,
        config: WorkerConfig,
        logger: logging.Logger,
        on_event: EventHandler,
        on_state: StateHandler,
        reactive: ReactiveConfig | None = None,
        telemetry_path: Path | None = None,
    ) -> None:
        self._root = root
        self._runtime_dir = runtime_dir
        self._connection = connection
        self._config = config
        self._logger = logger
        self._on_event = on_event
        self._on_state = on_state
        self._reactive = reactive or ReactiveConfig()
        self._startup_timeout = (
            config.startup_timeout_ms + (connection.microsoft_timeout_ms if connection.auth == "microsoft" else 0)
        ) / 1000
        self.telemetry = WorkerTelemetry(logger, [
            connection.host, f"{connection.host}:{connection.port}", connection.proxy_url,
            connection.profiles_folder, connection.login_password_env,
            os.environ.get(connection.login_password_env, ""),
        ], telemetry_path)
        self._process: asyncio.subprocess.Process | None = None
        self._task: asyncio.Task[None] | None = None
        self._write_lock = asyncio.Lock()
        self._pending: dict[str, tuple[str, asyncio.Future[dict[str, object]]]] = {}
        schema = json.loads((root / "protocol" / "bridge.schema.json").read_text(encoding="utf-8"))
        self._validator = Draft7Validator({
            "$defs": schema["$defs"],
            "oneOf": [{"$ref": "#/$defs/response"}, {"$ref": "#/$defs/event"}],
        })
        self._snapshot_validator = Draft7Validator({
            "$defs": schema["$defs"], "$ref": "#/$defs/botSnapshot",
        })
        self.state = BotState()
        self.events = EventBus()
        self._online = asyncio.Event()
        self._first_online: asyncio.Future[None] | None = None
        self._ready_received = False
        self._spawned = False
        self._authenticated = False
        self._closing = False
        self._fatal = False
        self.username = connection.username
        self.session_id = ""
        self.capabilities: set[str] = set()

    @property
    def online(self) -> bool:
        return self._online.is_set()

    def diagnostics(self) -> dict[str, object]:
        process = self._process
        snapshot = self.state.snapshot
        return {
            "session_id": self.session_id,
            "readiness": {
                "process_running": process is not None and process.returncode is None,
                "ready": self._ready_received, "spawned": self._spawned,
                "authenticated": self._authenticated, "online": self.online,
                "closing": self._closing, "fatal": self._fatal,
            },
            "capabilities": sorted(self.capabilities),
            "pending_requests": len(self._pending),
            "snapshot_revision": snapshot["revision"] if snapshot is not None else None,
            "snapshot_age_ms": max(0, int(time.time() * 1000) - snapshot["captured_at"]) if snapshot is not None else None,
            "event_sequence": self.state.sequence, "events_dropped": self.events.dropped,
            "statistics": self.telemetry.statistics.model_dump(mode="json"),
        }

    def audit(self, stage: str, **fields: str | int | float | bool | None) -> None:
        self.telemetry.audit(stage, session_id=self.session_id, **fields)

    async def start(self) -> None:
        self._first_online = asyncio.get_running_loop().create_future()
        self._task = asyncio.create_task(self._run(), name="maicraft-worker")
        try:
            await asyncio.wait_for(asyncio.shield(self._first_online), self._startup_timeout)
        except (OSError, RuntimeError, TimeoutError, asyncio.CancelledError):
            await self.stop()
            raise

    async def request(
        self, action: str, payload: dict[str, object], *, cancellation_id: str | None = None,
        timeout_ms: int | None = None, trace_id: str | None = None,
    ) -> dict[str, object]:
        process = self._process
        if process is None or process.returncode is not None:
            raise RuntimeError("Node worker 未运行")
        if action not in {"health", "cancel", "shutdown"} and not self.online:
            raise RuntimeError("Minecraft 尚未完成 ready/spawn/authentication")
        request_id = uuid4().hex
        cancellation_id = cancellation_id or request_id
        trace_id = trace_id or cancellation_id
        timeout_ms = self._config.request_timeout_ms if timeout_ms is None else timeout_ms
        future: asyncio.Future[dict[str, object]] = asyncio.get_running_loop().create_future()
        self._pending[request_id] = (action, future)
        started = time.monotonic()
        outcome: Literal["succeeded", "failed", "cancelled", "timed_out"] = "failed"
        code = "worker_error"
        self.audit("ipc_request", request_id=request_id, trace_id=trace_id, action=action)
        try:
            async with asyncio.timeout(timeout_ms / 1000):
                await self._send(process, {
                    "version": 1, "kind": "request", "request_id": request_id,
                    "action": action, "payload": payload, "cancellation_id": cancellation_id,
                    "deadline_ms": int(time.time() * 1000) + timeout_ms,
                })
                result = await future
                outcome = "succeeded"
                code = "ok"
                return result
        except TimeoutError:
            outcome = "timed_out"
            code = "deadline_exceeded"
            await self._cancel(process, cancellation_id)
            raise RuntimeError(f"deadline_exceeded: worker 请求超时: {action}；已提交的操作结果可能未确认") from None
        except asyncio.CancelledError:
            outcome = "cancelled"
            code = "cancelled"
            await self._cancel(process, cancellation_id)
            raise
        except RuntimeError as exc:
            candidate = str(exc).partition(":")[0]
            code = candidate if candidate.isascii() and candidate.replace("_", "").isalnum() else "worker_error"
            if code == "deadline_exceeded":
                outcome = "timed_out"
            if code == "cancelled":
                outcome = "cancelled"
            raise
        finally:
            elapsed_ms = round((time.monotonic() - started) * 1000, 3)
            self.telemetry.completed(action, outcome, elapsed_ms)
            self.audit("ipc_result", request_id=request_id, trace_id=trace_id, action=action, code=code, elapsed_ms=elapsed_ms)
            self._pending.pop(request_id, None)
            if not future.done():
                future.cancel()
            self.telemetry.save()

    async def stop(self) -> None:
        self._closing = True
        process = self._process
        if process is not None and process.returncode is None:
            with suppress(RuntimeError, TimeoutError):
                async with asyncio.timeout(self._config.stop_timeout_ms / 1000):
                    await self._send(process, {
                        "version": 1, "kind": "request", "request_id": uuid4().hex,
                        "action": "shutdown", "payload": {},
                        "deadline_ms": int(time.time() * 1000) + self._config.stop_timeout_ms,
                    })
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        if self._first_online is not None and not self._first_online.done():
            self._first_online.cancel()
        self.telemetry.save()

    async def _send(self, process: asyncio.subprocess.Process, frame: dict[str, object]) -> None:
        raw = (json.dumps(frame, ensure_ascii=False) + "\n").encode()
        if len(raw) > MAX_FRAME_BYTES:
            raise RuntimeError("IPC 请求超过 64 KiB")
        async with self._write_lock:
            if self._process is not process or process.returncode is not None:
                raise RuntimeError("Node worker 会话已结束")
            assert process.stdin is not None
            try:
                process.stdin.write(raw)
                await process.stdin.drain()
            except (OSError, ConnectionError) as exc:
                raise RuntimeError("Node worker 写入失败") from exc

    async def _cancel(self, process: asyncio.subprocess.Process, cancellation_id: str) -> None:
        with suppress(RuntimeError, TimeoutError):
            async with asyncio.timeout(1):
                await self._send(process, {
                    "version": 1, "kind": "request", "request_id": uuid4().hex,
                    "action": "cancel", "payload": {"cancellation_id": cancellation_id},
                    "deadline_ms": int(time.time() * 1000) + 1000,
                })

    async def _run(self) -> None:
        assert self._first_online is not None
        for attempt in range(self._config.max_restarts + 1):
            self.telemetry.statistics.sessions += 1
            self.telemetry.statistics.restarts += int(attempt > 0)
            self.session_id = uuid4().hex
            self.capabilities.clear()
            self.state = BotState(session_id=self.session_id)
            self.events.reset(self.session_id)
            self._ready_received = False
            self._spawned = False
            self._authenticated = False
            self.username = self._connection.username
            readers: list[asyncio.Task[None]] = []
            online_task: asyncio.Task[bool] | None = None
            reached_online = False
            failure = RuntimeError("Node worker 已断开")
            try:
                worker_path = self._root / "worker" / "dist" / "index.js"
                if not worker_path.is_file():
                    self._fatal = True
                    raise RuntimeError("data_dir 中的 Node worker 构建缓存缺失；请启用 worker.auto_build 后重新加载连接")
                environment = os.environ.copy()
                environment["MAICRAFT_WORKER_CONFIG"] = json.dumps({
                    "reactive": self._reactive.model_dump(mode="json"),
                    **{
                    key: value for key, value in self._connection.model_dump(mode="json").items()
                    if key not in {"enabled", "stream_id"}
                    },
                })
                self._process = await asyncio.create_subprocess_exec(
                    "node", str(worker_path), stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                    cwd=self._runtime_dir, env=environment, limit=MAX_FRAME_BYTES,
                )
                self.audit("worker_started", attempt=attempt)
                readers = [asyncio.create_task(self._read_stdout()), asyncio.create_task(self._read_stderr())]
                online_task = asyncio.create_task(self._online.wait())
                done, _ = await asyncio.wait(
                    {readers[0], online_task}, timeout=self._startup_timeout,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if readers[0] in done:
                    await readers[0]
                    raise RuntimeError("Node worker 在 ready/spawn/authentication 前退出")
                if online_task not in done:
                    raise RuntimeError("Node worker 未在期限内完成 ready/spawn/authentication")
                reached_online = True
                if not self._first_online.done():
                    self._first_online.set_result(None)
                await readers[0]
            except asyncio.CancelledError:
                # The fixed Runner cancels tracked tasks before calling on_unload.
                if not self._closing:
                    self._closing = True
                    if self._process is not None and self._process.returncode is None:
                        with suppress(RuntimeError, TimeoutError):
                            async with asyncio.timeout(self._config.stop_timeout_ms / 1000):
                                await self._send(self._process, {
                                    "version": 1, "kind": "request", "request_id": uuid4().hex,
                                    "action": "shutdown", "payload": {},
                                    "deadline_ms": int(time.time() * 1000) + self._config.stop_timeout_ms,
                                })
                raise
            except (OSError, RuntimeError, ValueError, ValidationError) as exc:
                if (
                    self._connection.auth == "microsoft" and not reached_online
                    or self._connection.login_password_env and not self._authenticated
                ):
                    self._fatal = True
                failure = RuntimeError(self.telemetry.redact(
                    f"IPC 协议校验失败 path={exc.json_path} constraint={exc.validator}"
                    if isinstance(exc, ValidationError) else str(exc)
                ))
                self._logger.error("worker 会话结束: %s", failure)
                self.audit("worker_failed", code="session_failed")
            finally:
                self._fail_pending(failure)
                self.state.snapshot = None
                self._ready_received = False
                self._spawned = False
                self._authenticated = False
                await self._set_online(False)
                process = self._process
                if process is not None:
                    if not self._closing and process.returncode is None:
                        process.terminate()
                    try:
                        await asyncio.wait_for(process.wait(), self._config.stop_timeout_ms / 1000)
                    except TimeoutError:
                        process.kill()
                        await process.wait()
                    self.audit("worker_stopped", return_code=process.returncode)
                if online_task is not None:
                    online_task.cancel()
                for reader in readers:
                    reader.cancel()
                await asyncio.gather(*readers, *([online_task] if online_task is not None else []), return_exceptions=True)
                self._process = None
                self.telemetry.save()
            if self._closing or self._fatal or attempt == self._config.max_restarts:
                if not self._first_online.done():
                    self._first_online.set_exception(failure)
                return
            await asyncio.sleep(self._config.restart_delay_ms / 1000)

    async def _read_stdout(self) -> None:
        assert self._process is not None and self._process.stdout is not None
        async for raw in self._process.stdout:
            if len(raw) > MAX_FRAME_BYTES:
                raise ValueError("IPC 响应超过 64 KiB")
            frame = json.loads(raw)
            self._validator.validate(frame)
            await self._dispatch(cast(dict[str, object], frame))

    async def _read_stderr(self) -> None:
        assert self._process is not None and self._process.stderr is not None
        async for raw in self._process.stderr:
            line = raw.decode(errors="replace").rstrip()
            self._logger.info("worker session=%s: %s", self.session_id, self.telemetry.redact(line))

    async def _dispatch(self, frame: dict[str, object]) -> None:
        if frame["kind"] == "response":
            pending = self._pending.get(cast(str, frame["request_id"]))
            if pending is None or pending[1].done():
                return
            action, future = pending
            if frame["ok"]:
                if action == "observe":
                    self._snapshot_validator.validate(frame["result"])
                    self.state.snapshot = cast(BotSnapshot, frame["result"])
                future.set_result(cast(dict[str, object], frame["result"]))
                return
            error = cast(dict[str, object], frame["error"])
            future.set_exception(RuntimeError(self.telemetry.redact(f"{error['code']}: {error['message']}")))
            return
        if frame["event"] == "microsoft_device_code":
            if not self.events.publish(frame, enqueue=False):
                return
            self.state.sequence = cast(int, frame["sequence"])
            payload = cast(dict[str, object], frame["payload"])
            self._logger.warning(
                "Microsoft 设备授权：打开 %s，输入 %s；有效期 %s 秒。请使用拥有 Minecraft Java 版的账号。",
                payload["verification_uri"], payload["user_code"], payload["expires_in"],
            )
            return
        if not self.events.publish(frame):
            return
        self.state.sequence = cast(int, frame["sequence"])
        event = frame["event"]
        statistics = self.telemetry.statistics.events
        statistics[cast(str, event)] = statistics.get(cast(str, event), 0) + 1
        payload = cast(dict[str, object], frame["payload"])
        self.audit(
            "worker_event", event=cast(str, event), sequence=self.state.sequence,
        )
        if event == "task_progress" and payload["task"] is not None:
            task = cast(dict[str, object], payload["task"])
            self.audit("worker_action", request_id=cast(str, task["request_id"]), action=cast(str, task["action"]), code=cast(str, task["status"]))
        if event == "danger" and payload["danger"] is not None:
            danger = cast(dict[str, object], payload["danger"])
            self.audit(
                "danger", request_id=cast(str | None, payload["interrupted_request_id"]),
                reason=cast(str, danger["reason"]), reaction=cast(str, payload["action"]),
                reaction_dispatch_ms=max(0, cast(int, frame["timestamp"]) - cast(int, danger["detected_at"])),
            )
        if event == "snapshot":
            payload = cast(dict[str, object], frame["payload"])
            self.state.snapshot = cast(BotSnapshot, payload["snapshot"])
            self._logger.info(
                "worker 状态 session=%s sequence=%s revision=%s changed=%s",
                self.session_id, frame["sequence"],
                self.state.snapshot["revision"], payload["changed"],
            )
        if event == "ready":
            self._ready_received = True
            self.capabilities = set(cast(list[str], cast(dict[str, object], frame["payload"])["capabilities"]))
        if event == "spawn":
            self.username = cast(str, payload["username"])
            self._spawned = True
        if event == "authentication":
            payload = cast(dict[str, object], frame["payload"])
            self._authenticated = payload["state"] in {"not_required", "authenticated"}
        if event in {"death", "respawn", "kicked", "disconnected", "error"}:
            self._spawned = False
            self.state.snapshot = None
        if event == "state_changed" and cast(dict[str, object], frame["payload"])["state"] != "online":
            self.state.snapshot = None
        if event in {"kicked", "disconnected"}:
            if (self._connection.auth == "microsoft" or self._connection.login_password_env) and not self._authenticated:
                self._fatal = True
            self._authenticated = False
        await self._set_online(self._ready_received and self._spawned and self._authenticated)
        await self._on_event(frame)
        if event == "error":
            error = cast(dict[str, object], frame["payload"])
            self._fatal = not error["retryable"]
            raise RuntimeError(f"{error['code']}: {error['message']}")

    async def _set_online(self, online: bool) -> None:
        self.state.online = online
        if self.online == online:
            return
        if online:
            self._online.set()
        if not online:
            self._online.clear()
        self.audit("gateway_readiness", online=online)
        await self._on_state(online)

    def _fail_pending(self, error: Exception) -> None:
        for _, future in self._pending.values():
            if not future.done():
                future.set_exception(error)
        self._pending.clear()
