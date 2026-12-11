from __future__ import annotations

import asyncio
import re
import time
from collections import deque
from contextlib import suppress
from pathlib import Path
from typing import Literal, cast
from uuid import uuid4

from maibot_sdk import MaiBotPlugin, MessageGateway
from pydantic import BaseModel, Field, ValidationError

from .config import MinecraftConfig
from .host import WorkerSupervisor
from .planner import ActDecision, MinecraftPlanner, ReplyDecision
from .replyer import MinecraftReplyer
from .tasks import TaskScheduler
from .tools import MinecraftTools, ToolExecutor
from .worker_build import prepare_worker


class TextSegment(BaseModel):
    type: Literal["text"]
    data: str


class GroupInfo(BaseModel):
    group_id: str


class MessageInfo(BaseModel):
    group_info: GroupInfo


class OutboundMessage(BaseModel):
    platform: Literal["minecraft"]
    message_info: MessageInfo
    raw_message: list[TextSegment] = Field(min_length=1)


class MinecraftPlugin(MinecraftTools, MaiBotPlugin):
    config_model = MinecraftConfig

    def __init__(self) -> None:
        super().__init__()
        self._worker: WorkerSupervisor | None = None
        self._gateway_ready = False
        self._active: MinecraftConfig
        self._executor: ToolExecutor | None = None
        self._scheduler: TaskScheduler | None = None
        self._conversation: asyncio.Task[None] | None = None
        self._action_report: asyncio.Task[None] | None = None
        self._messages: asyncio.Queue[tuple[str, str, str, str]] = asyncio.Queue(maxsize=32)
        self._history: deque[dict[str, str]] = deque(maxlen=12)

    @property
    def _username(self) -> str:
        return self._worker.username if self._worker is not None else self._active.connection.username

    async def on_load(self) -> None:
        self._active = cast(MinecraftConfig, self.config)
        self._history = deque(maxlen=self._active.behavior.history_messages)
        await self._update_gateway_state(False)
        if not self._active.connection.enabled:
            self.ctx.logger.info("MaiCraft / 麦的世界 已加载；Minecraft 连接已禁用")
            return
        self.ctx.paths.runtime_dir.mkdir(parents=True, exist_ok=True)
        try:
            runtime_root = await asyncio.to_thread(
                prepare_worker,
                Path(__file__).resolve().parent.parent,
                self.ctx.paths.data_dir,
                auto_build=self._active.worker.auto_build,
                logger=self.ctx.logger,
            )
        except (OSError, RuntimeError) as exc:
            self.ctx.logger.error("Minecraft worker 准备失败: %s", exc)
            await self.on_unload()
            return
        connection = self._active.connection.model_copy(update={
            "profiles_folder": str((self.ctx.paths.data_dir / (
                self._active.connection.profiles_folder or "microsoft-profiles"
            )).resolve()),
        })
        self._worker = WorkerSupervisor(
            runtime_root, self.ctx.paths.runtime_dir,
            connection, self._active.worker, self.ctx.logger,
            self._on_worker_event, self._update_gateway_state,
            self._active.reactive,
            telemetry_path=self.ctx.paths.data_dir / "worker-statistics.json",
        )
        self._executor = ToolExecutor(self._worker, self._active, self.ctx.logger)
        self._scheduler = TaskScheduler(self._executor, self.ctx.paths.data_dir, self.ctx.logger)
        if self._active.models.enabled:
            self._conversation = asyncio.create_task(self._run_conversation(), name="maicraft-conversation")
        try:
            await self._worker.start()
        except (OSError, RuntimeError, TimeoutError) as exc:
            self.ctx.logger.error("Minecraft 未就绪: %s", exc)
            await self.on_unload()

    async def on_unload(self) -> None:
        if self._scheduler is not None:
            self._scheduler.pause("plugin_unloaded")
        if self._action_report is not None:
            self._action_report.cancel()
            with suppress(asyncio.CancelledError):
                await self._action_report
            self._action_report = None
        if self._conversation is not None:
            self._conversation.cancel()
            with suppress(asyncio.CancelledError):
                await self._conversation
            self._conversation = None
        while not self._messages.empty():
            self._messages.get_nowait()
            self._messages.task_done()
        self._executor = None
        self._scheduler = None
        if self._worker is not None:
            await self._worker.stop()
        await self._update_gateway_state(False)
        self._worker = None
        self.ctx.logger.info("MaiCraft / 麦的世界 已卸载，worker 已回收")

    async def on_config_update(self, scope: str, config_data: dict[str, object], version: str) -> None:
        del config_data, version
        if scope == "self":
            await self.on_unload()
            await self.on_load()

    @MessageGateway(
        "duplex", name="minecraft_gateway", platform="minecraft",
        protocol="mineflayer", scope="public",
    )
    async def send_to_platform(
        self,
        message: dict[str, object],
        route: dict[str, object] | None = None,
        metadata: dict[str, object] | None = None,
        **kwargs: object,
    ) -> dict[str, object]:
        del route, metadata, kwargs
        worker = self._worker
        if worker is None or not self._gateway_ready or not self._active.behavior.relay_chat:
            return {"success": False, "error": "Minecraft 聊天网关尚未就绪或已禁用"}
        try:
            outbound = OutboundMessage.model_validate(message)
        except ValidationError:
            return {"success": False, "error": "仅接受 Minecraft 公共频道的纯文本 MessageDict"}
        if outbound.message_info.group_info.group_id != self._active.connection.stream_id:
            return {"success": False, "error": "消息不属于当前 Minecraft 公共频道"}
        if self._active.permissions.allowed_stream_ids and self._active.connection.stream_id not in self._active.permissions.allowed_stream_ids:
            return {"success": False, "error": "当前 Minecraft 频道未获得授权"}
        text = "".join(segment.data for segment in outbound.raw_message)
        if not text or len(text) > 256 or "\n" in text or "\r" in text or text.startswith("/"):
            return {"success": False, "error": "聊天须为 1–256 字单行文本，且不能是服务器命令"}
        submission_id = uuid4().hex
        try:
            await worker.request("chat_action", {"text": text}, cancellation_id=submission_id)
        except RuntimeError as exc:
            return {"success": False, "error": str(exc)}
        return {"success": True, "external_message_id": submission_id}

    async def _on_worker_event(self, frame: dict[str, object]) -> None:
        if frame["event"] == "danger" and self._scheduler is not None:
            if cast(dict[str, object], frame["payload"])["danger"] is not None:
                self._scheduler.pause("danger")
        if frame["event"] != "chat" or not self._active.behavior.relay_chat:
            return
        if self._active.permissions.allowed_stream_ids and self._active.connection.stream_id not in self._active.permissions.allowed_stream_ids:
            return
        payload = cast(dict[str, object], frame["payload"])
        username = cast(str, payload["username"])
        if username == self._username:
            return
        player_id = cast(str, payload.get("uuid", username))
        if self._active.permissions.allowed_player_ids and player_id not in self._active.permissions.allowed_player_ids:
            return
        assert self._worker is not None
        external_id = f"{self._worker.session_id}:{frame['sequence']}"
        if self._active.models.enabled:
            if self._messages.full():
                self.ctx.logger.warning("Minecraft 消息队列已满 id=%s", external_id)
                return
            self._messages.put_nowait((external_id, player_id, username, cast(str, payload["message"])))
            return
        accepted = await self.ctx.gateway.route_message(
            gateway_name="minecraft_gateway",
            message={
                "message_id": external_id, "platform": "minecraft",
                "account_id": self._username, "scope": "public",
                "timestamp": cast(int, frame["timestamp"]) / 1000,
                "message_info": {
                    "user_info": {"user_id": player_id, "user_nickname": username},
                    "group_info": {
                        "group_id": self._active.connection.stream_id,
                        "group_name": "Minecraft 公共聊天",
                    },
                    "additional_config": {},
                },
                "raw_message": [{"type": "text", "data": payload["message"]}],
            },
            route_metadata={
                "self_id": self._username,
                "connection_id": self._active.connection.stream_id,
                "server": f"{self._active.connection.host}:{self._active.connection.port}",
                "dimension": payload["dimension"], "player_id": player_id,
            },
            external_message_id=external_id, dedupe_key=external_id,
        )
        if not accepted:
            self.ctx.logger.warning("Host 未接收入站 Minecraft 消息 id=%s", external_id)

    async def _run_conversation(self) -> None:
        planner = MinecraftPlanner(self.ctx, self._active.models)
        replyer = MinecraftReplyer(self.ctx, self._active.models, self._active.behavior, self._send_reply)
        seen: deque[str] = deque(maxlen=128)
        while True:
            event_id, player_id, username, text = await self._messages.get()
            try:
                if event_id in seen:
                    continue
                seen.append(event_id)
                worker = self._worker
                assert worker is not None and self._executor is not None and self._scheduler is not None
                if not worker.online or not event_id.startswith(worker.session_id + ":"):
                    continue
                mentioned = any(re.search(
                    rf"(?<![\w])@?{re.escape(name)}(?![A-Za-z0-9_])", text, re.IGNORECASE,
                ) for name in [self._username, *self._active.behavior.mention_names])
                snapshot = worker.state.snapshot
                self._history.append({"speaker": username, "text": text[:512]})
                context: dict[str, object] = {
                    "message": {"speaker": username, "text": text[:512], "mentioned": mentioned},
                    "history": list(self._history),
                    "require_mention_for_actions": self._active.behavior.require_mention_for_actions,
                    "state": {key: snapshot[key] for key in (
                        "dimension", "position", "health", "hunger", "entities", "inventory", "danger",
                    )} if snapshot is not None else None,
                    "task": self._scheduler.inspect(), "tools": self._executor.catalog(),
                }
                session_id = worker.session_id
                started = time.monotonic()
                decision = await planner.decide(context)
                worker.audit("planner_result", event_id=event_id, mode=decision.mode, elapsed_ms=round((time.monotonic() - started) * 1000, 3))
                if not worker.online or worker.session_id != session_id:
                    continue
                if isinstance(decision, ActDecision):
                    if self._active.behavior.require_mention_for_actions and not mentioned:
                        continue
                    if len(decision.tool_calls) == 1 and decision.tool_calls[0].name == "task_control":
                        if decision.tool_calls[0].arguments.get("operation") == "resume":
                            if self._action_report is None or self._action_report.done():
                                self._action_report = asyncio.create_task(self._execute_plan(
                                    decision, player_id, event_id, session_id, replyer,
                                ), name="maicraft-action-report")
                            continue
                        result = await self._executor.execute(
                            "task_control", decision.tool_calls[0].arguments, player_id, self._active.connection.stream_id,
                        )
                        if self._active.behavior.report_actions and decision.report:
                            await replyer.reply(event_id, {"result": {
                                "success": result["success"], "status": self._scheduler.inspect().get("status"),
                            }}, fallback="任务状态已更新。" if result["success"] else "当前任务无法执行这个操作。")
                        continue
                    if snapshot is None or worker.state.snapshot is None or worker.state.snapshot["danger"] is not None:
                        if mentioned:
                            await replyer.reply(event_id, {"result": "正在避险，暂时不能行动。"}, fallback="正在避险，等安全后再说。")
                        continue
                    if self._action_report is not None and not self._action_report.done():
                        continue
                    self._action_report = asyncio.create_task(self._execute_plan(
                        decision, player_id, event_id, session_id, replyer,
                    ), name="maicraft-action-report")
                    continue
                if isinstance(decision, ReplyDecision) and mentioned:
                    await replyer.reply(event_id, {
                        "speaker": username, "message": text[:512], "history": list(self._history),
                        "reply_context": decision.reply_context,
                    }, fallback="这次没理解清楚，请再说具体一点。")
            except (RuntimeError, OSError) as exc:
                self.ctx.logger.warning("Minecraft 消息处理失败 id=%s type=%s", event_id, type(exc).__name__)
            finally:
                self._messages.task_done()

    async def _execute_plan(
        self, decision: ActDecision, player_id: str, event_id: str,
        session_id: str, replyer: MinecraftReplyer,
    ) -> None:
        assert self._worker is not None and self._scheduler is not None
        try:
            if len(decision.tool_calls) == 1 and decision.tool_calls[0].name == "task_control":
                assert self._executor is not None
                result = await self._executor.execute(
                    "task_control", decision.tool_calls[0].arguments, player_id, self._active.connection.stream_id,
                )
            else:
                result = await self._scheduler.submit(
                    [call.model_dump() for call in decision.tool_calls], player_id, self._active.connection.stream_id,
                    source_event_id=event_id,
                )
            if self._active.behavior.report_actions and decision.report and self._worker.session_id == session_id and self._worker.online:
                await replyer.reply(event_id, {"result": {
                    "success": result["success"], "status": self._scheduler.inspect().get("status"),
                }}, fallback="行动已完成。" if result["success"] else "行动暂停了，可以查看任务状态。")
        except (RuntimeError, OSError) as exc:
            self.ctx.logger.warning("Minecraft 任务处理失败 event=%s type=%s", event_id, type(exc).__name__)

    async def _send_reply(self, event_id: str, text: str) -> bool:
        worker = self._worker
        if worker is None or not worker.online or not event_id.startswith(worker.session_id + ":"):
            return False
        result = await self.send_to_platform({
            "platform": "minecraft",
            "message_info": {"group_info": {"group_id": self._active.connection.stream_id}},
            "raw_message": [{"type": "text", "data": text}],
        })
        if result["success"]:
            self._history.append({"speaker": self._username, "text": text})
        worker.audit("reply_send", event_id=event_id, trace_id=cast(str, result.get("external_message_id", "")), sent=bool(result["success"]))
        return bool(result["success"])

    async def _update_gateway_state(self, ready: bool) -> None:
        self._gateway_ready = False
        if not ready and self._scheduler is not None:
            self._scheduler.pause("connection_lost")
        try:
            accepted = await self.ctx.gateway.update_state(
                "minecraft_gateway", ready=ready, platform="minecraft",
                account_id=self._username, scope="public",
                metadata={"group_id": self._active.connection.stream_id},
            )
        except RuntimeError as exc:
            self.ctx.logger.error("Host 网关状态更新失败: %s", exc)
            return
        self._gateway_ready = ready and accepted
        if not accepted:
            self.ctx.logger.warning("Host 未接受 Minecraft 网关状态 ready=%s", ready)


def create_plugin() -> MinecraftPlugin:
    return MinecraftPlugin()
