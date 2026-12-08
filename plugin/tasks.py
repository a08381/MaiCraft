from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter
from pathlib import Path
from typing import Literal, cast
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .automation import AutomationCheckpoint
from .tools import PreparedTool, ToolExecutor, ToolInputError


class TaskStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str
    arguments: dict[str, object] = Field(default_factory=dict)


class TaskPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    steps: list[TaskStep] = Field(min_length=1, max_length=32)


class TaskCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    task_id: str
    status: Literal["running", "paused", "completed", "failed", "cancelled"]
    steps: list[TaskStep]
    completed: int = Field(default=0, ge=0)
    player_id: str
    stream_id: str
    session_id: str
    dimension: str
    in_flight: bool = False
    uncertain: bool = False
    error: str = ""
    last_result: dict[str, object] = Field(default_factory=dict)
    automation: dict[str, object] = Field(default_factory=dict)
    deadline_ms: int = 0
    source_event_id: str = ""

    @field_validator("automation")
    @classmethod
    def validate_automation(cls, value: dict[str, object]) -> dict[str, object]:
        return AutomationCheckpoint.model_validate(value).model_dump() if value else value

    @model_validator(mode="after")
    def validate_progress(self) -> TaskCheckpoint:
        if not 1 <= len(self.steps) <= 32 or self.completed > len(self.steps):
            raise ValueError("checkpoint step/progress bounds are invalid")
        return self


class TaskScheduler:
    def __init__(self, executor: ToolExecutor, data_dir: Path, logger: logging.Logger) -> None:
        self.executor = executor
        self.executor.scheduler = self
        self.logger = logger
        self._path = data_dir / "task-checkpoint.json"
        self._checkpoint: TaskCheckpoint | None = None
        self._prepared: list[PreparedTool] = []
        self._runner: asyncio.Task[dict[str, object]] | None = None
        self._load_error = ""
        if self._path.exists():
            try:
                if self._path.stat().st_size > 1048576:
                    raise ValueError("checkpoint_size_limit")
                self._checkpoint = TaskCheckpoint.model_validate_json(self._path.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                self._load_error = "invalid_checkpoint"
                self.logger.warning("task checkpoint refused type=%s", type(exc).__name__)
                return
            if self._checkpoint.status == "running":
                self._checkpoint.status = "paused"
                self._checkpoint.error = "插件已重新加载，须显式确认恢复"
                self._checkpoint.uncertain = self._checkpoint.in_flight
                self._checkpoint.in_flight = False
                self._save()

    def inspect(self) -> dict[str, object]:
        return self._checkpoint.model_dump(mode="json") if self._checkpoint is not None else {"status": self._load_error or "idle"}

    def _save(self) -> None:
        assert self._checkpoint is not None
        self._path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(self._checkpoint.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(self._path)

    async def submit(self, steps: list[dict[str, object]], player_id: str, stream_id: str, *, source_event_id: str = "") -> dict[str, object]:
        if self._runner is not None or (self._checkpoint is not None and self._checkpoint.status in {"running", "paused"}):
            return {"success": False, "code": "task_busy", "content": "已有运行中或暂停的任务，请先处理当前任务", "error": "task_busy"}
        denied = self.executor.authorize(player_id, stream_id)
        if denied is not None:
            return denied
        try:
            plan = TaskPlan.model_validate({"steps": steps})
            if any(step.name == "task_control" for step in plan.steps):
                raise ToolInputError("任务控制须独立调用，不能嵌入普通行动步骤")
            prepared = [self.executor.prepare(step.name, step.arguments) for step in plan.steps]
            available = {tool["name"] for tool in self.executor.catalog()}
            if any(tool.name not in available for tool in prepared):
                return {"success": False, "code": "permission_denied", "content": "计划包含未授权或未开放的工具，未执行任何步骤", "error": "permission_denied"}
            automation: dict[str, object] = {}
            if any(step.name in {"automation_build", "automation_run"} for step in plan.steps):
                if len(plan.steps) != 1:
                    raise ToolInputError("自动化计划须独立提交，以保存完整蓝图checkpoint")
                expanded, automation = self.executor.automation.expand(plan.steps[0].name, plan.steps[0].arguments, self.executor.config.connection.version)
                plan = TaskPlan.model_validate({"steps": expanded})
                prepared = [self.executor.prepare(step.name, step.arguments) for step in plan.steps]
                if any(tool.name not in available for tool in prepared):
                    return {"success": False, "code": "permission_denied", "content": "蓝图包含未授权的工具，未执行任何步骤", "error": "permission_denied"}
        except (ValidationError, ToolInputError, ValueError) as exc:
            self.logger.info("task 输入拒绝: %s", exc)
            return {"success": False, "code": "invalid_plan", "content": "行动计划不符合工具合同，未执行任何步骤", "error": "invalid_plan"}
        snapshot = self.executor.worker.state.snapshot
        if not self.executor.worker.online or snapshot is None:
            return {"success": False, "code": "not_connected", "content": "Minecraft 状态尚未就绪", "error": "not_connected"}
        self._checkpoint = TaskCheckpoint(
            task_id=uuid4().hex, status="running", steps=plan.steps,
            player_id=player_id, stream_id=stream_id, session_id=self.executor.worker.session_id,
            dimension=snapshot["dimension"],
            automation=automation,
            deadline_ms=int(time.time() * 1000) + self.executor.config.automation.max_duration_ms if automation else 0,
            source_event_id=source_event_id,
        )
        self._prepared = prepared
        self.executor.worker.audit("task_accepted", task_id=self._checkpoint.task_id, event_id=source_event_id, steps=len(prepared))
        self._save()
        return await self._run()

    async def _run(self) -> dict[str, object]:
        self._runner = asyncio.create_task(self._execute_steps(), name="maicraft-action-task")
        try:
            return await asyncio.shield(self._runner)
        except asyncio.CancelledError:
            self._runner.cancel()
            await self._runner
            raise
        finally:
            self._runner = None

    async def _execute_steps(self) -> dict[str, object]:
        checkpoint = self._checkpoint
        assert checkpoint is not None
        try:
            if checkpoint.automation.get("kind") == "automation_build":
                observed = await self.executor.worker.request("observe", {}, trace_id=checkpoint.task_id)
                inventory = cast(dict[str, object], observed["inventory"])
                available = Counter[str]()
                for item in cast(list[dict[str, object]], inventory["items"]):
                    available[cast(str, item["name"])] += cast(int, item["count"])
                required = Counter(cast(str, step.arguments["item"]) for step in checkpoint.steps[checkpoint.completed:] if step.name == "place")
                missing = {name: count - available[name] for name, count in required.items() if available[name] < count}
                inspection = await self.executor.run(self.executor.prepare("redstone_inspect", {"positions": [
                    step.arguments["position"] for step in checkpoint.steps[checkpoint.completed:] if step.name == "place"
                ]}), checkpoint.player_id, checkpoint.stream_id, trace_id=checkpoint.task_id) if required else {"success": True, "result": {"components": []}}
                if not inspection["success"]:
                    checkpoint.status = "paused"
                    checkpoint.error = str(inspection["code"])
                    return self._result()
                components = cast(dict[str, object], inspection["result"])["components"]
                if any(component["name"] not in {"air", "cave_air", "void_air", "short_grass", "tall_grass", "snow", "water"} for component in cast(list[dict[str, object]], components)):
                    checkpoint.status = "paused"
                    checkpoint.error = "blueprint_site_occupied"
                    return self._result()
                if missing:
                    checkpoint.status = "paused"
                    checkpoint.error = "missing_material"
                    checkpoint.last_result = {"missing": missing}
                    return self._result()
            for tool in self._prepared[checkpoint.completed:]:
                if checkpoint.deadline_ms and time.time() * 1000 >= checkpoint.deadline_ms:
                    checkpoint.status = "failed"
                    checkpoint.error = "automation_duration_exceeded"
                    break
                if self.executor.worker.session_id != checkpoint.session_id:
                    checkpoint.status = "paused" if checkpoint.automation.get("kind") == "automation_build" else "failed"
                    checkpoint.error = "worker 会话已改变，原任务不可自动恢复"
                    break
                checkpoint.in_flight = True
                self._save()
                async with asyncio.timeout(max(0, (checkpoint.deadline_ms / 1000) - time.time()) if checkpoint.deadline_ms else None):
                    result = await self.executor.run(tool, checkpoint.player_id, checkpoint.stream_id, trace_id=f"{checkpoint.task_id}:{checkpoint.completed}")
                checkpoint.in_flight = False
                checkpoint.last_result = result
                if self.executor.worker.session_id != checkpoint.session_id:
                    checkpoint.status = "paused" if checkpoint.automation.get("kind") == "automation_build" else "failed"
                    checkpoint.error = "worker 会话在执行期间改变，结果无法确认"
                    checkpoint.uncertain = True
                    break
                if not result["success"]:
                    checkpoint.status = "paused" if result["code"] in {"safety_interrupted", "missing_material", "inventory_full", "automation_blocked"} else "failed"
                    checkpoint.error = str(result["code"])
                    checkpoint.uncertain = result["code"] in {"deadline_exceeded", "session_changed", "safety_interrupted"}
                    if checkpoint.automation.get("kind") == "automation_build" and (not self.executor.worker.online or result["code"] in {"session_changed", "session_interrupted", "worker_stopping", "not_connected"}):
                        checkpoint.status = "paused"
                        checkpoint.uncertain = True
                    break
                checkpoint.completed += 1
                self._save()
                self.logger.info("task checkpoint id=%s completed=%s/%s", checkpoint.task_id, checkpoint.completed, len(checkpoint.steps))
                self.executor.worker.audit("task_checkpoint", task_id=checkpoint.task_id, event_id=checkpoint.source_event_id, completed=checkpoint.completed, total=len(checkpoint.steps))
            if checkpoint.completed == len(checkpoint.steps):
                checkpoint.status = "completed"
        except TimeoutError:
            checkpoint.status = "failed"
            checkpoint.error = "automation_duration_exceeded"
            checkpoint.uncertain = checkpoint.in_flight
            checkpoint.in_flight = False
        except RuntimeError:
            checkpoint.status = "paused"
            checkpoint.error = "connection_lost"
            checkpoint.uncertain = checkpoint.in_flight
            checkpoint.in_flight = False
        except asyncio.CancelledError:
            if checkpoint.status == "running":
                checkpoint.status = "paused"
                checkpoint.error = "任务调用被取消"
                checkpoint.uncertain = checkpoint.in_flight
            checkpoint.in_flight = False
        finally:
            self._save()
        return self._result()

    def _result(self) -> dict[str, object]:
        checkpoint = self._checkpoint
        assert checkpoint is not None
        return {
            "success": checkpoint.status == "completed", "code": checkpoint.status,
            "content": f"任务{checkpoint.status}，完成 {checkpoint.completed}/{len(checkpoint.steps)} 步",
            "result": self.inspect(),
        }

    def pause(self, reason: str) -> None:
        if self._checkpoint is None or self._checkpoint.status != "running":
            return
        self._checkpoint.status = "paused"
        self._checkpoint.error = reason
        self._checkpoint.uncertain = self._checkpoint.in_flight
        self._save()
        if self._runner is not None:
            self._runner.cancel()

    def cancel(self) -> dict[str, object]:
        if self._checkpoint is None or self._checkpoint.status not in {"running", "paused"}:
            return {"success": True, "code": "idle", "content": "没有待取消的任务", "result": self.inspect()}
        self._checkpoint.status = "cancelled"
        self._checkpoint.error = "用户取消"
        self._checkpoint.uncertain = self._checkpoint.in_flight
        self._save()
        if self._runner is not None:
            self._runner.cancel()
        return {"success": True, "code": "cancelled", "content": "任务已取消，后续步骤不会执行", "result": self.inspect()}

    async def resume(self, player_id: str, stream_id: str) -> dict[str, object]:
        denied = self.executor.authorize(player_id, stream_id)
        if denied is not None:
            return denied
        checkpoint = self._checkpoint
        if self._runner is not None or checkpoint is None or checkpoint.status != "paused":
            return {"success": False, "code": "not_paused", "content": "当前没有暂停的任务", "error": "not_paused"}
        if checkpoint.player_id != player_id or checkpoint.stream_id != stream_id:
            return {"success": False, "code": "permission_denied", "content": "只能恢复自己在本频道发起的任务", "error": "permission_denied"}
        if (checkpoint.uncertain or checkpoint.session_id != self.executor.worker.session_id) and not checkpoint.automation:
            checkpoint.status = "failed"
            checkpoint.error = "上一步完成状态或旧会话无法确认，禁止自动重放；请重新规划"
            self._save()
            return {"success": False, "code": "cannot_resume", "content": checkpoint.error, "error": "cannot_resume", "result": self.inspect()}
        if not self.executor.worker.online:
            return {"success": False, "code": "not_connected", "content": "Minecraft 尚未在线", "error": "not_connected"}
        try:
            snapshot = await self.executor.worker.request("observe", {})
        except RuntimeError:
            return {"success": False, "code": "not_connected", "content": "无法刷新 Minecraft 状态", "error": "not_connected"}
        if snapshot["dimension"] != checkpoint.dimension or snapshot["danger"] is not None:
            return {"success": False, "code": "unsafe_resume", "content": "维度已改变或危险尚未解除，任务保持暂停", "error": "unsafe_resume"}
        if checkpoint.automation:
            if not self.executor.config.automation.enabled:
                return {"success": False, "code": "permission_denied", "content": "自动化已禁用", "error": "permission_denied"}
            available = {tool["name"] for tool in self.executor.catalog()}
            if any(step.name not in available for step in checkpoint.steps):
                return {"success": False, "code": "permission_denied", "content": "蓝图权限已改变，保持暂停", "error": "permission_denied"}
            if checkpoint.deadline_ms and time.time() * 1000 >= checkpoint.deadline_ms:
                checkpoint.status = "failed"
                checkpoint.error = "automation_duration_exceeded"
                self._save()
                return {"success": False, "code": "cannot_resume", "content": "自动化总时长已到，请重新规划", "error": "cannot_resume"}
            if checkpoint.uncertain or checkpoint.session_id != self.executor.worker.session_id:
                valid = self.executor.automation.reconcile_plan(checkpoint.automation, [step.model_dump() for step in checkpoint.steps], self.executor.config.connection.version)
                if not valid:
                    return {"success": False, "code": "cannot_resume", "content": "仅原版建造蓝图允许核对后恢复；循环或已改变的蓝图须重新规划", "error": "cannot_resume"}
                placements = [(index, step) for index, step in enumerate(checkpoint.steps) if step.name == "place"]
                inspection = await self.executor.run(self.executor.prepare("redstone_inspect", {"positions": [step.arguments["position"] for _, step in placements]}), player_id, stream_id, trace_id=checkpoint.task_id)
                if not inspection["success"]:
                    return inspection
                components = cast(list[dict[str, object]], cast(dict[str, object], inspection["result"])["components"])
                completed = checkpoint.completed
                for (index, step), component in zip(placements, components):
                    if index < completed and component["name"] != step.arguments["item"]:
                        return {"success": False, "code": "cannot_resume", "content": "已完成蓝图方块已改变，保持暂停", "error": "cannot_resume"}
                    if index == completed and checkpoint.uncertain and component["name"] == step.arguments["item"]:
                        checkpoint.completed += 1
                checks = [
                    check for index, step in enumerate(checkpoint.steps)
                    if step.name == "automation_monitor" and index <= checkpoint.completed
                    for check in cast(list[dict[str, object]], step.arguments["checks"])
                ]
                if checks:
                    verified = await self.executor.run(self.executor.prepare("automation_monitor", {"checks": checks, "verify_timeout_ms": 100}), player_id, stream_id, trace_id=checkpoint.task_id)
                    if not verified["success"]:
                        return {"success": False, "code": "cannot_resume", "content": "已安装组件的状态未通过恢复核对，保持暂停", "error": "cannot_resume"}
                checkpoint.session_id = self.executor.worker.session_id
                checkpoint.uncertain = False
        if not self._prepared:
            try:
                self._prepared = [self.executor.prepare(step.name, step.arguments) for step in checkpoint.steps]
            except ToolInputError:
                checkpoint.status = "failed"
                checkpoint.error = "保存的工具计划已不符合当前合同"
                self._save()
                return {"success": False, "code": "cannot_resume", "content": checkpoint.error, "error": "cannot_resume"}
        checkpoint.status = "running"
        checkpoint.error = ""
        self._save()
        return await self._run()
