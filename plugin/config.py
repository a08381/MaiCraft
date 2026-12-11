from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from maibot_sdk import PluginConfigBase


class PluginSection(BaseModel):
    model_config = ConfigDict(validate_assignment=True, extra="forbid")

    config_version: str = "1.0"
    enabled: bool = True


class ConnectionConfig(BaseModel):
    model_config = ConfigDict(validate_assignment=True, extra="forbid")

    enabled: bool = False
    host: str = Field(default="127.0.0.1", min_length=1)
    port: int = Field(default=25565, ge=1, le=65535)
    username: str = Field(default="MaiCraft", min_length=1, max_length=16)
    auth: Literal["offline", "microsoft"] = "offline"
    version: str = "26.3"
    edition: Literal["java"] = "java"
    release: Literal["release"] = "release"
    experimental: bool = False
    actions_enabled: bool = False
    profiles_folder: str = ""
    stream_id: str = "minecraft:public"
    chat_cooldown_ms: int = Field(default=250, ge=0, le=60000)
    proxy_url: str = Field(default="", pattern=r"^(http://[^/@\s]+/?|)$")
    login_password_env: str = Field(default="", pattern=r"^([A-Za-z_][A-Za-z0-9_]*|)$")
    login_timeout_ms: int = Field(default=30000, ge=100, le=120000)
    microsoft_timeout_ms: int = Field(default=900000, ge=100, le=1200000)

    @model_validator(mode="after")
    def validate_microsoft_options(self) -> "ConnectionConfig":
        if self.auth == "microsoft" and self.proxy_url:
            raise ValueError("Microsoft 认证当前仅支持直连，请清空 proxy_url")
        if self.auth == "microsoft" and self.login_password_env:
            raise ValueError("Microsoft 认证不能同时配置服务器密码登录")
        return self


class WorkerConfig(BaseModel):
    model_config = ConfigDict(validate_assignment=True, extra="forbid")

    auto_build: bool = True
    request_timeout_ms: int = Field(default=5000, ge=100, le=120000)
    startup_timeout_ms: int = Field(default=10000, ge=100, le=120000)
    stop_timeout_ms: int = Field(default=5000, ge=100, le=120000)
    max_restarts: int = Field(default=2, ge=0, le=10)
    restart_delay_ms: int = Field(default=1000, ge=0, le=120000)


class BehaviorConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    relay_chat: bool = True
    action_timeout_ms: int = Field(default=30000, ge=100, le=120000)
    require_mention_for_actions: bool = True
    mention_names: list[str] = Field(default_factory=lambda: ["麦", "麦麦"])
    reply_cooldown_ms: int = Field(default=3000, ge=0, le=60000)
    max_reply_chars: int = Field(default=160, ge=16, le=256)
    history_messages: int = Field(default=12, ge=1, le=32)
    report_actions: bool = True
    tone: str = Field(default="简短、自然，像一起玩游戏的群友", max_length=200)


class ReactiveConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = True
    sample_ms: int = Field(default=100, ge=50, le=1000)
    hostile_distance: float = Field(default=5, ge=1, le=16)
    low_health: float = Field(default=8, ge=1, le=20)
    low_hunger: float = Field(default=6, ge=0, le=20)
    action_ms: int = Field(default=750, ge=100, le=3000)
    cooldown_ms: int = Field(default=2000, ge=100, le=30000)


class ModelsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    planner_task: str = Field(default="planner", min_length=1)
    replyer_task: str = Field(default="replyer", min_length=1)
    planner_timeout_ms: int = Field(default=20000, ge=100, le=120000)
    replyer_timeout_ms: int = Field(default=15000, ge=100, le=120000)
    max_tokens: int = Field(default=1200, ge=64, le=4096)


class PermissionsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_player_ids: list[str] = Field(default_factory=list)
    allowed_stream_ids: list[str] = Field(default_factory=list)
    allow_movement: bool = False
    allow_interaction: bool = False
    allow_mining: bool = False
    allow_placement: bool = False
    allow_inventory: bool = False
    allow_crafting: bool = False
    allow_combat: bool = False
    allow_collection: bool = False
    allow_redstone: bool = False
    allow_farming: bool = False
    allow_commands: Literal[False] = False


class AutomationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    max_duration_ms: int = Field(default=60000, ge=1000, le=120000)


class MinecraftConfig(PluginConfigBase):
    model_config = ConfigDict(validate_assignment=True, extra="forbid")

    plugin: PluginSection = Field(default_factory=PluginSection)
    connection: ConnectionConfig = Field(default_factory=ConnectionConfig)
    worker: WorkerConfig = Field(default_factory=WorkerConfig)
    behavior: BehaviorConfig = Field(default_factory=BehaviorConfig)
    reactive: ReactiveConfig = Field(default_factory=ReactiveConfig)
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    permissions: PermissionsConfig = Field(default_factory=PermissionsConfig)
    automation: AutomationConfig = Field(default_factory=AutomationConfig)
