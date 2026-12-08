from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast
from uuid import uuid4

from jsonschema import Draft7Validator, ValidationError
from maibot_sdk import Tool

from .config import MinecraftConfig
from .host import WorkerSupervisor
from .automation import AUTOMATION_SCHEMA, AutomationPlans

if TYPE_CHECKING:
    from .tasks import TaskScheduler


_BRIDGE = json.loads((Path(__file__).resolve().parents[1] / "protocol/bridge.schema.json").read_text(encoding="utf-8"))
_PAYLOADS = {
    "navigate": "navigatePayload", "interact": "interactPayload", "mine": "minePayload",
    "place": "placePayload", "inventory_action": "inventoryActionPayload",
    "craft_process": "craftProcessPayload", "combat": "combatPayload",
    "collect_and_deliver": "collectAndDeliverPayload", "build_structure": "buildStructurePayload",
    "chat_action": "chatActionPayload",
    "redstone_inspect": "redstoneInspectPayload", "redstone_operate": "redstoneOperatePayload",
    "automation_monitor": "automationMonitorPayload", "farm_maintenance": "farmMaintenancePayload",
}
_PERMISSIONS = {
    "navigate": "allow_movement", "interact": "allow_interaction", "mine": "allow_mining",
    "place": "allow_placement", "build_structure": "allow_placement",
    "inventory_action": "allow_inventory", "craft_process": "allow_crafting",
    "combat": "allow_combat", "collect_and_deliver": "allow_collection",
    "redstone_inspect": "allow_redstone", "redstone_operate": "allow_redstone",
    "automation_monitor": "allow_redstone", "farm_maintenance": "allow_farming",
    "automation_build": "allow_placement", "automation_run": "allow_redstone",
}
_DESCRIPTIONS = {
    "observe_self": "观察自身位置、生命、饥饿、速度、危险和当前动作。",
    "observe_entities": "筛选已加载的附近实体摘要，最多32个、最远32格。",
    "inspect_blocks": "检查自身周围3×3×3已加载方块的有界摘要。",
    "inspect_inventory": "检查玩家库存物品、空槽和快捷栏。",
    "inspect_environment": "观察服务器、维度、附近方块和危险摘要。",
    "inspect_task": "查看当前任务、已完成步骤、checkpoint和最近错误。",
    "navigate": "在距离限制内导航到目标坐标，不破坏或搭建路径。",
    "interact": "在触及范围内激活方块或打开、关闭容器。",
    "mine": "采掘触及范围内的一个方块，并验证方块改变。",
    "place": "使用现有材料在一个坐标放置方块。",
    "inventory_action": "装备、丢弃、移动库存物品或选择快捷栏。",
    "craft_process": "按可用配方与材料进行有界数量的合成。",
    "combat": "对可触及实体进行有限次攻击或停止攻击。",
    "collect_and_deliver": "收集指定掉落物，再前往目标坐标交付现有物品。",
    "build_structure": "按给定顺序放置最多64个方块，失败即停止并返回进度。",
    "chat_action": "发送1–256字的公共频道单行聊天，不允许服务器命令。",
    "task_control": "查看、暂停、恢复或取消当前任务；不重放结果不确定的步骤。",
    "redstone_inspect": "检查最多32个已加载近处方块的红石状态属性。",
    "redstone_operate": "把近处拉杆或按钮设置为明确的通电状态并验证。",
    "automation_monitor": "验证装置方块/信号与可选容器容量，异常时暂停任务。",
    "farm_maintenance": "仅收割成熟的受支持作物并用现有种子立即补种。",
    "automation_build": "按已安装的signal-lamp蓝图检查材料、逐块建造并保存验证checkpoint。",
    "automation_run": "验证signal-lamp装置并循环开关1至6次，受总时长限制。",
    "inspect_health": "读取worker就绪状态、请求耗时、重启和事件计数，不包含连接配置。",
}
_EMPTY = {"type": "object", "properties": {}, "additionalProperties": False}
_TASK_CONTROL_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["operation"],
    "properties": {"operation": {"enum": ["inspect", "pause", "resume", "cancel"]}},
}
_OBSERVATIONS = {
    "observe_self": _EMPTY,
    "observe_entities": {
        "type": "object", "additionalProperties": False,
        "properties": {
            "radius": {"type": "number", "minimum": 1, "maximum": 32},
            "name": {"type": "string", "minLength": 1, "maxLength": 128},
            "entity_type": {"type": "string", "minLength": 1, "maxLength": 64},
        },
    },
    "inspect_blocks": {
        "type": "object", "additionalProperties": False,
        "properties": {"name": {"type": "string", "minLength": 1, "maxLength": 128}},
    },
    "inspect_inventory": {
        "type": "object", "additionalProperties": False,
        "properties": {"name": {"type": "string", "minLength": 1, "maxLength": 128}},
    },
    "inspect_environment": _EMPTY,
    "inspect_task": _EMPTY,
}
_SCHEMAS = {
    **_OBSERVATIONS,
    "task_control": _TASK_CONTROL_SCHEMA,
    "inspect_health": _EMPTY,
    "automation_build": {**AUTOMATION_SCHEMA, "properties": {key: value for key, value in AUTOMATION_SCHEMA["properties"].items() if key != "cycles"}},
    "automation_run": AUTOMATION_SCHEMA,
    **{
        name: {
            **_BRIDGE["$defs"][payload],
            "$defs": {key: _BRIDGE["$defs"][key] for key in ("vector3", "placePayload", "blockPosition", "automationCheck")},
        }
        for name, payload in _PAYLOADS.items()
    },
}


@dataclass(frozen=True)
class PreparedTool:
    name: str
    arguments: dict[str, object]


class ToolInputError(ValueError):
    pass


class ToolExecutor:
    def __init__(self, worker: WorkerSupervisor, config: MinecraftConfig, logger: logging.Logger) -> None:
        self.worker = worker
        self.config = config
        self.logger = logger
        self.scheduler: TaskScheduler | None = None
        self.automation = AutomationPlans(Path(__file__).resolve().parents[1])
        self._lock = asyncio.Lock()
        self._validators = {name: Draft7Validator(schema) for name, schema in _SCHEMAS.items()}

    def catalog(self) -> list[dict[str, object]]:
        return [
            {"name": name, "description": _DESCRIPTIONS[name], "parameters": schema}
            for name, schema in _SCHEMAS.items()
            if name in {"inspect_task", "task_control", "inspect_health"} or (
                name in _OBSERVATIONS and "observe" in self.worker.capabilities
            ) or (
                name == "chat_action" and self.config.behavior.relay_chat and name in self.worker.capabilities
            ) or (
                name in _PERMISSIONS and name in self.worker.capabilities
                and self.config.connection.actions_enabled and getattr(self.config.permissions, _PERMISSIONS[name])
            ) or (
                name in {"automation_build", "automation_run"} and self.config.automation.enabled
                and self.config.connection.actions_enabled and self.config.permissions.allow_redstone
                and getattr(self.config.permissions, _PERMISSIONS[name])
                and {"place", "automation_monitor", "redstone_operate"} <= self.worker.capabilities
            )
        ]

    def prepare(self, name: str, arguments: dict[str, object]) -> PreparedTool:
        validator = self._validators.get(name)
        if validator is None:
            raise ToolInputError("工具未注册")
        try:
            validator.validate(arguments)
        except ValidationError as exc:
            raise ToolInputError(f"参数不符合工具合同: {exc.json_path} ({exc.validator})") from None
        return PreparedTool(name, arguments)

    def authorize(self, player_id: str, stream_id: str) -> dict[str, object] | None:
        if stream_id != self.config.connection.stream_id or (
            self.config.permissions.allowed_stream_ids and stream_id not in self.config.permissions.allowed_stream_ids
        ):
            return {"success": False, "code": "wrong_stream", "content": "工具不属于当前 Minecraft 频道", "error": "wrong_stream"}
        if self.config.permissions.allowed_player_ids and player_id not in self.config.permissions.allowed_player_ids:
            return {"success": False, "code": "permission_denied", "content": "该玩家没有控制权限", "error": "permission_denied"}
        return None

    async def execute(
        self, name: str, arguments: dict[str, object], player_id: str, stream_id: str,
    ) -> dict[str, object]:
        try:
            prepared = self.prepare(name, arguments)
        except ToolInputError as exc:
            return {"success": False, "code": "invalid_arguments", "content": str(exc), "error": str(exc)}
        return await self.run(prepared, player_id, stream_id)

    async def run(self, tool: PreparedTool, player_id: str, stream_id: str, *, trace_id: str | None = None) -> dict[str, object]:
        denied = self.authorize(player_id, stream_id)
        if denied is not None:
            return denied
        if tool.name == "inspect_health":
            result = self.worker.diagnostics()
            if self.worker.online:
                try:
                    result["worker"] = await self.worker.request("health", {}, trace_id=trace_id)
                except RuntimeError:
                    return {"success": False, "code": "not_connected", "content": "诊断时worker已断开", "error": "not_connected"}
            return {"success": True, "code": "ok", "content": "诊断状态已读取", "result": result}
        if tool.name in {"automation_build", "automation_run"}:
            if not self.config.automation.enabled:
                return {"success": False, "code": "permission_denied", "content": "自动化尚未启用", "error": "permission_denied"}
            assert self.scheduler is not None
            return await self.scheduler.submit([{"name": tool.name, "arguments": tool.arguments}], player_id, stream_id)
        if tool.name == "task_control":
            if self.scheduler is None:
                return {"success": False, "code": "not_ready", "content": "任务调度器尚未就绪", "error": "not_ready"}
            if tool.arguments["operation"] == "inspect":
                return {"success": True, "code": "ok", "content": "任务状态已读取", "result": self.scheduler.inspect()}
            if tool.arguments["operation"] == "cancel":
                return self.scheduler.cancel()
            if tool.arguments["operation"] == "pause":
                self.scheduler.pause("用户暂停")
                return {"success": True, "code": "paused", "content": "任务已暂停", "result": self.scheduler.inspect()}
            return await self.scheduler.resume(player_id, stream_id)
        if tool.name in _PERMISSIONS and (
            not self.config.connection.actions_enabled or not getattr(self.config.permissions, _PERMISSIONS[tool.name])
        ):
            return {"success": False, "code": "permission_denied", "content": "此行动尚未获得配置授权", "error": "permission_denied"}
        if tool.name == "chat_action" and not self.config.behavior.relay_chat:
            return {"success": False, "code": "permission_denied", "content": "Minecraft 聊天已禁用", "error": "permission_denied"}
        if tool.name == "inspect_task":
            result = self.scheduler.inspect() if self.scheduler is not None else {"status": "idle"}
            return {"success": True, "code": "ok", "content": "任务状态已读取", "result": result}
        if not self.worker.online:
            return {"success": False, "code": "not_connected", "content": "Minecraft 尚未在线", "error": "not_connected"}
        action = "observe" if tool.name in _OBSERVATIONS else tool.name
        session_id = self.worker.session_id
        operation_id = uuid4().hex
        trace_id = trace_id or operation_id
        self.logger.info("tool 开始 id=%s tool=%s player=%s session=%s", operation_id, tool.name, player_id, session_id)
        try:
            async with asyncio.timeout(self.config.behavior.action_timeout_ms / 1000):
                if tool.name in _PERMISSIONS:
                    async with self._lock:
                        if self.worker.session_id != session_id:
                            return {"success": False, "code": "session_changed", "content": "会话已改变，旧行动未提交", "error": "session_changed"}
                        snapshot = self.worker.state.snapshot
                        if snapshot is not None and snapshot["danger"] is not None:
                            return {"success": False, "code": "safety_interrupted", "content": "危险尚未解除，行动已暂停", "error": "safety_interrupted"}
                        health = await self.worker.request("health", {})
                        if action not in cast(list[str], health["capabilities"]):
                            return {"success": False, "code": "capability_unavailable", "content": "当前服务器版本未开放此行动", "error": "capability_unavailable"}
                        if not self.worker.online or self.worker.session_id != session_id:
                            return {"success": False, "code": "session_changed", "content": "会话已改变，旧行动未提交", "error": "session_changed"}
                        if self.worker.state.snapshot is not None and self.worker.state.snapshot["danger"] is not None:
                            return {"success": False, "code": "safety_interrupted", "content": "危险尚未解除，行动已暂停", "error": "safety_interrupted"}
                        result = await self.worker.request(
                            action, tool.arguments, cancellation_id=operation_id,
                            timeout_ms=self.config.behavior.action_timeout_ms,
                            trace_id=trace_id,
                        )
                if tool.name not in _PERMISSIONS:
                    result = await self.worker.request(action, {} if action == "observe" else tool.arguments, cancellation_id=operation_id, trace_id=trace_id)
        except TimeoutError:
            return {"success": False, "code": "deadline_exceeded", "content": "行动超时，已停止后续步骤", "error": "deadline_exceeded"}
        except RuntimeError as exc:
            code = str(exc).partition(":")[0]
            self.logger.info("tool 失败 id=%s tool=%s code=%s", operation_id, tool.name, code)
            return {"success": False, "code": code, "content": "行动未完成，已停止后续步骤", "error": str(exc)}
        if tool.name == "observe_self":
            result = {key: result[key] for key in ("player", "position", "velocity", "health", "hunger", "task", "danger")}
        if tool.name == "observe_entities":
            result = {"entities": [
                entity for entity in cast(list[dict[str, object]], result["entities"])
                if cast(float, entity["distance"]) <= tool.arguments.get("radius", 32)
                and ("name" not in tool.arguments or entity["name"] == tool.arguments["name"])
                and ("entity_type" not in tool.arguments or entity["type"] == tool.arguments["entity_type"])
            ]}
        if tool.name == "inspect_blocks":
            result = {"blocks": [
                block for block in cast(list[dict[str, object]], result["blocks"])
                if "name" not in tool.arguments or block["name"] == tool.arguments["name"]
            ]}
        if tool.name == "inspect_inventory" and "name" in tool.arguments:
            inventory = cast(dict[str, object], result["inventory"])
            result = {"inventory": {**inventory, "items": [
                item for item in cast(list[dict[str, object]], inventory["items"])
                if item["name"] == tool.arguments["name"]
            ]}}
        if tool.name == "inspect_inventory" and "name" not in tool.arguments:
            result = {"inventory": result["inventory"]}
        if tool.name == "inspect_environment":
            result = {key: result[key] for key in ("server", "dimension", "blocks", "danger")}
        if tool.name == "automation_monitor" and not result["ready"]:
            return {"success": False, "code": "automation_blocked", "content": "装置检查未通过，任务已暂停", "error": "automation_blocked", "result": result}
        self.logger.info("tool 完成 id=%s tool=%s session=%s trace=%s", operation_id, tool.name, session_id, trace_id)
        return {"success": True, "code": "ok", "content": f"{tool.name} 已完成", "result": result}


class MinecraftTools:
    _executor: ToolExecutor | None
    _scheduler: TaskScheduler | None

    def get_components(self) -> list[dict[str, object]]:
        config = cast(MinecraftConfig, self.config)
        allowed = {
            name for name, permission in _PERMISSIONS.items()
            if config.connection.actions_enabled and getattr(config.permissions, permission)
            and (config.connection.version == "1.21.1" or (
                config.connection.version == "26.3" and config.connection.experimental
            ))
            and (name not in {"automation_build", "automation_run"} or (config.automation.enabled and config.permissions.allow_redstone))
        }
        return [
            component for component in super().get_components()
            if component["type"] != "TOOL" or component["name"] not in _PERMISSIONS
            or component["name"] in allowed
        ]

    async def _run_tool(self, name: str, values: dict[str, object]) -> dict[str, object]:
        executor = self._executor
        if executor is None:
            return {"success": False, "code": "not_connected", "content": "Minecraft 工具尚未就绪", "error": "not_connected"}
        # The fixed Host lets model arguments override injected identity fields.
        if executor.config.permissions.allowed_player_ids:
            return {"success": False, "code": "context_unverified", "content": "受限玩家控制请通过 Minecraft 入站消息发起", "error": "context_unverified"}
        context = {key: values.pop(key, "") for key in ("user_id", "group_id", "platform", "stream_id", "chat_id")}
        if context["platform"] != "minecraft" or not isinstance(context["user_id"], str) or not isinstance(context["group_id"], str):
            return {"success": False, "code": "invalid_context", "content": "缺少 Minecraft 调用上下文", "error": "invalid_context"}
        return await executor.execute(name, values, context["user_id"], context["group_id"])


def _register_tool(name: str):
    @Tool(name, description=_DESCRIPTIONS[name], parameters=_SCHEMAS[name], platforms=["minecraft"], chat_scope="group")
    async def invoke(self: MinecraftTools, **kwargs: object) -> dict[str, object]:
        return await self._run_tool(name, kwargs)

    return invoke


for _name in _SCHEMAS:
    setattr(MinecraftTools, _name, _register_tool(_name))
