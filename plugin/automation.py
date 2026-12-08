from __future__ import annotations

import hashlib
from collections import Counter
from pathlib import Path
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, model_validator


class BlockPosition(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    x: int = Field(ge=-30000000, le=30000000)
    y: int = Field(ge=-2048, le=2048)
    z: int = Field(ge=-30000000, le=30000000)


class BlueprintBlock(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    item: str = Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")
    offset: BlockPosition
    face: Literal["up", "down", "north", "south", "east", "west"]
    depends_on: list[str]
    properties: dict[str, bool | int | str]


class AutomationCheckpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    kind: Literal["automation_build", "automation_run"]
    blueprint: Literal["signal-lamp"]
    origin: BlockPosition
    digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Blueprint(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal[1]
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    minecraft_versions: list[Literal["1.21.1", "26.3"]] = Field(min_length=1)
    coordinate_system: Literal["relative_xyz"]
    materials: dict[str, int]
    hazards: list[str] = Field(max_length=0)
    pause_points: list[str]
    recovery: Literal["verify_before_resume"]
    blocks: list[BlueprintBlock] = Field(min_length=2, max_length=15)
    switch: str
    output: str
    output_property: Literal["lit"]

    @model_validator(mode="after")
    def validate_graph(self) -> Blueprint:
        seen: set[str] = set()
        positions: set[tuple[int, int, int]] = set()
        for block in self.blocks:
            if block.id in seen or not set(block.depends_on) <= seen:
                raise ValueError("blueprint IDs/dependency order are invalid")
            position = (block.offset.x, block.offset.y, block.offset.z)
            if position in positions or max(abs(value) for value in position) > 8:
                raise ValueError("blueprint offsets must be unique and within eight blocks")
            seen.add(block.id)
            positions.add(position)
        if self.materials != dict(Counter(block.item for block in self.blocks)):
            raise ValueError("blueprint material list does not match placements")
        if set(self.pause_points) != seen:
            raise ValueError("every placement must have a pause/checkpoint point")
        by_id = {block.id: block for block in self.blocks}
        if self.switch not in seen or self.output not in seen:
            raise ValueError("blueprint switch/output must reference installed components")
        if by_id[self.switch].item != "lever" or by_id[self.output].item != "redstone_lamp":
            raise ValueError("signal automation requires a lever and a redstone lamp")
        return self


class AutomationPlans:
    def __init__(self, root: Path) -> None:
        self.blueprints = {
            blueprint.id: blueprint for blueprint in (
                Blueprint.model_validate_json(path.read_text(encoding="utf-8"))
                for path in sorted((root / "blueprints").glob("*.json"))
            )
        }

    def expand(
        self, name: str, arguments: dict[str, object], version: str,
    ) -> tuple[list[dict[str, object]], dict[str, object]]:
        blueprint = self.blueprints.get(cast(str, arguments["blueprint"]))
        if blueprint is None or version not in blueprint.minecraft_versions:
            raise ValueError("blueprint is not installed for this Minecraft version")
        origin = BlockPosition.model_validate(arguments["origin"])
        positions = {
            block.id: {"x": origin.x + block.offset.x, "y": origin.y + block.offset.y, "z": origin.z + block.offset.z}
            for block in blueprint.blocks
        }
        checks = [{"position": positions[block.id], "block": block.item, "properties": block.properties} for block in blueprint.blocks]
        steps: list[dict[str, object]] = []
        if name == "automation_build":
            for block, check in zip(blueprint.blocks, checks):
                steps.extend([
                    {"name": "place", "arguments": {"position": positions[block.id], "item": block.item, "face": block.face}},
                    {"name": "automation_monitor", "arguments": {"checks": [check]}},
                ])
        if name == "automation_run":
            steps.append({"name": "automation_monitor", "arguments": {"checks": checks}})
            for _ in range(cast(int, arguments.get("cycles", 1))):
                for powered in (True, False):
                    steps.extend([
                        {"name": "redstone_operate", "arguments": {"position": positions[blueprint.switch], "powered": powered}},
                        {"name": "automation_monitor", "arguments": {"checks": [{
                            "position": positions[blueprint.output], "block": "redstone_lamp",
                            "properties": {blueprint.output_property: powered},
                        }]}},
                    ])
        return steps, {
            "kind": name, "blueprint": blueprint.id, "origin": origin.model_dump(),
            "digest": hashlib.sha256(blueprint.model_dump_json().encode()).hexdigest(),
        }

    def reconcile_plan(self, metadata: dict[str, object], steps: list[dict[str, object]], version: str) -> bool:
        if metadata.get("kind") != "automation_build":
            return False
        expected, current = self.expand("automation_build", metadata, version)
        return current == metadata and expected == steps


AUTOMATION_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["blueprint", "origin"],
    "properties": {
        "blueprint": {"type": "string", "enum": ["signal-lamp"]},
        "origin": {"type": "object", "additionalProperties": False, "required": ["x", "y", "z"], "properties": {
            "x": {"type": "integer", "minimum": -29999992, "maximum": 29999992},
            "y": {"type": "integer", "minimum": -2032, "maximum": 2032},
            "z": {"type": "integer", "minimum": -29999992, "maximum": 29999992},
        }},
        "cycles": {"type": "integer", "minimum": 1, "maximum": 6},
    },
}
