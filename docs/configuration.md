# 配置

配置由 MaiBot Runner 管理，仓库只提供 [config.example.toml](../config.example.toml)。插件使用 Pydantic 严格校验，未知键会被拒绝；保存后重载会先停止旧 worker，再按新配置准备缓存和连接。

## 最小启用示例

```toml
[connection]
enabled = true
host = "minecraft.example.org"
port = 25565
username = "MaiCraft"
auth = "offline"
version = "1.21.1"
stream_id = "minecraft:public"
actions_enabled = false

[worker]
auto_build = true

[behavior]
relay_chat = true
```

26.3 原生适配仍需显式设置 `version = "26.3"` 和 `experimental = true`。Microsoft 账号使用下述设备码登录流程。

## 配置分组

| 分组 | 关键键 | 说明 |
| --- | --- | --- |
| `[plugin]` | `config_version`、`enabled` | 插件配置版本和总开关 |
| `[connection]` | `enabled`、`host`、`port`、`username`、`auth`、`version`、`experimental`、`stream_id` | Minecraft 连接和版本门禁；`edition=java`、`release=release` 固定 |
| `[connection]` | `actions_enabled`、`profiles_folder`、`proxy_url`、`login_password_env`、`login_timeout_ms`、`microsoft_timeout_ms`、`chat_cooldown_ms` | 行动、认证、HTTP CONNECT 代理和聊天节流 |
| `[worker]` | `auto_build`、`request_timeout_ms`、`startup_timeout_ms`、`stop_timeout_ms`、`max_restarts`、`restart_delay_ms` | 缓存构建、IPC 超时和重启预算 |
| `[behavior]` | `relay_chat`、`require_mention_for_actions`、`mention_names`、`action_timeout_ms`、`reply_cooldown_ms`、`max_reply_chars`、`history_messages`、`report_actions`、`tone` | 群聊入口、行动触发和公开回复 |
| `[reactive]` | `enabled`、`sample_ms`、`hostile_distance`、`low_health`、`low_hunger`、`action_ms`、`cooldown_ms` | 本地危险检测采样和避险动作 |
| `[models]` | `enabled`、`planner_task`、`replyer_task`、`planner_timeout_ms`、`replyer_timeout_ms`、`max_tokens` | Host Planner/Replyer 任务和预算 |
| `[permissions]` | `allowed_player_ids`、`allowed_stream_ids`、`allow_movement`、`allow_interaction`、`allow_mining`、`allow_placement`、`allow_inventory`、`allow_crafting`、`allow_combat`、`allow_collection`、`allow_redstone`、`allow_farming` | 身份白名单和按能力开关；`allow_commands` 固定为 `false` |
| `[automation]` | `enabled`、`max_duration_ms` | 蓝图与有界自动化总预算 |

## 开关关系

连接默认关闭。要开放普通行动，必须同时满足：

```text
connection.enabled = true
connection.actions_enabled = true
permissions.allow_<对应能力> = true
```

模型工具还需要 `models.enabled=true`、Host 中存在对应任务，并通过玩家/频道授权。蓝图需要 `automation.enabled=true`、行动开启、`allow_placement=true`、`allow_redstone=true`，且只能使用仓库中已安装并通过校验的蓝图。

## 密码和代理

不要把密码写入 TOML。将 `login_password_env` 设置为环境变量名，再在启动 Runner 的同一进程环境中设置密码；worker 只读取该变量，日志和 IPC 会脱敏。登录只响应精确的服务端系统提示，错误密码或超时会终止会话。

`proxy_url` 为空表示直连；填写 `http://proxy.example:8080` 形式的 HTTP CONNECT 地址时，连接失败不会回退直连。代理凭据应由部署环境管理，避免写进仓库。

## Microsoft 登录

在 `[connection]` 中设置：

```toml
auth = "microsoft"
username = "MaiCraft"
proxy_url = ""
login_password_env = ""
microsoft_timeout_ms = 900000
profiles_folder = ""
```

`username` 是 1–16 字符的本地账号缓存标识，同一账号后续启动保持此值；它不决定真实游戏名。取得 Java profile 并出生后，网关账号、自己的聊天过滤、提及识别和回复历史均使用真实 Java 玩家名。

首次登录或缓存已失效时，管理员日志会显示 Microsoft 官方设备登录地址、用户设备码和有效期。请在该页面使用拥有 Minecraft Java 版的账号完成授权。设备提示只提供给管理员，不进入 Minecraft 聊天、模型上下文、公开事件队列或工具诊断。授权等待期间网关保持离线；取得真实 Java 会话并出生后才上线。

`microsoft_timeout_ms` 默认 `900000`（15 分钟），允许 `100–1200000` 毫秒；Supervisor 的启动等待在普通 `worker.startup_timeout_ms` 之外增加此授权预算。Microsoft 入口当前仅支持直连，`proxy_url` 必须为空，也不能同时配置服务器密码登录。认证失败、超时或取消会终止当前会话，不会按重启预算反复弹出设备码；处理原因后显式重新启用连接或重载插件再试。

授权凭据会持久保存在 `profiles_folder`，供后续启动及刷新复用。空值使用 `ctx.paths.data_dir/microsoft-profiles`；相对路径以 Host 数据目录为基准，绝对路径使用指定目录。目录应放在源码树外；缓存中包含凭据，不应提交到仓库。退出账号或切换授权前先停止连接，再删除相应缓存目录；保留缓存时无需每次手动授权。

## 数据目录和缓存

worker 构建缓存、`task-checkpoint.json`、`worker-statistics.json`、默认 Microsoft 凭据缓存和运行日志位于 `ctx.paths.data_dir`，不会写入源码目录。输入源码、协议、锁文件或 vendor 变化会生成新的哈希缓存；`auto_build=false` 只允许运行匹配当前输入的已完成缓存。

完整默认值、字段范围和版本字段请以 [config.example.toml](../config.example.toml) 与 [宿主契约](host-contract.md) 为准。安装、构建、升级和回滚见 [发布文档](release.md)。





