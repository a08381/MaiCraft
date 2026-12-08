from __future__ import annotations

import json
import logging
import re
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, NonNegativeInt, ValidationError


class RequestStatistics(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    completed: int = Field(default=0, ge=0)
    succeeded: int = Field(default=0, ge=0)
    failed: int = Field(default=0, ge=0)
    cancelled: int = Field(default=0, ge=0)
    timed_out: int = Field(default=0, ge=0)
    total_ms: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    maximum_ms: float = Field(default=0.0, ge=0, allow_inf_nan=False)


class WorkerStatistics(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    format_version: int = Field(default=1, ge=1, le=1)
    sessions: int = Field(default=0, ge=0)
    restarts: int = Field(default=0, ge=0)
    events: dict[str, NonNegativeInt] = Field(default_factory=dict, max_length=32)
    requests: dict[str, RequestStatistics] = Field(default_factory=dict, max_length=64)


class WorkerTelemetry:
    def __init__(self, logger: logging.Logger, secrets: list[str], path: Path | None) -> None:
        self._logger = logger
        self._secrets = sorted({value for value in secrets if value}, key=len, reverse=True)
        self._path = path
        self.statistics = WorkerStatistics()
        if path is not None and path.exists():
            try:
                self.statistics = WorkerStatistics.model_validate_json(path.read_text(encoding="utf-8"))
            except (OSError, ValidationError):
                self.audit("statistics_reset", code="invalid_statistics")

    def redact(self, text: str) -> str:
        for value in self._secrets:
            text = text.replace(value, "[REDACTED]")
        text = re.sub(r"(?i)(https?://)[^\s/@]+:[^\s/@]+@", r"\1[REDACTED]@", text)
        text = re.sub(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]+", r"\1[REDACTED]", text)
        text = re.sub(
            r"(?i)((?:password|(?:access_|refresh_)?token|api[_-]key|secret|authorization)[\s\"']*[:=][\s\"']*)[^\s,;\"'}]+",
            r"\1[REDACTED]", text,
        )
        return text

    def audit(self, stage: str, **fields: str | int | float | bool | None) -> None:
        safe = {
            key: "[REDACTED]" if re.search(r"(?i)password|token|secret|authorization|proxy|host", key)
            else self.redact(value)[:512] if isinstance(value, str) else value
            for key, value in fields.items()
        }
        self._logger.info("maicraft.audit %s", json.dumps(
            {"timestamp_ms": int(time.time() * 1000), "stage": stage, **safe},
            ensure_ascii=False, separators=(",", ":"),
        ))

    def completed(self, action: str, outcome: Literal["succeeded", "failed", "cancelled", "timed_out"], elapsed_ms: float) -> None:
        if action not in self.statistics.requests and len(self.statistics.requests) >= 63:
            action = "other"
        statistics = self.statistics.requests.setdefault(action, RequestStatistics())
        statistics.completed += 1
        setattr(statistics, outcome, getattr(statistics, outcome) + 1)
        statistics.total_ms += elapsed_ms
        statistics.maximum_ms = max(statistics.maximum_ms, elapsed_ms)

    def save(self) -> None:
        if self._path is None:
            return
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text(self.statistics.model_dump_json(indent=2), encoding="utf-8")
            temporary.replace(self._path)
        except OSError:
            self.audit("statistics_write_failed", code="statistics_io_error")
