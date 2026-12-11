# MaiBot 宿主契约

## 锁定基线

本阶段按以下只读核对结果实现：

- MaiBot `8bcdd666dc6e490b41cadf0dd31532882bdea623`，版本 1.4.9，Python >=3.12。
- maibot-plugin-sdk `f9984673d7e6061832e9306cf0e0daaf375f0f91`，版本 2.23.0。
- SDK 的公开入口来自 `maibot_sdk`；插件不导入 MaiBot 私有 `src.*`。

目标环境及 MaiBot 1.4.9 验收均使用 Python >=3.12 的隔离环境。

## Runner 发现和生命周期

插件根目录必须同时包含 `_manifest.json` 与 `plugin.py`。Runner 将根 `plugin.py` 作为合成包入口加载并调用无参 `create_plugin()`。本项目的内部 Python 包使用相对导入，避免把根入口当作普通顶层模块导入。

插件类继承 `MaiBotPlugin`，声明 `config_model`，并实现：

```python
async def on_load(self) -> None: ...
async def on_unload(self) -> None: ...
async def on_config_update(self, scope: str, config_data: dict[str, object], version: str) -> None: ...
```

Runner 注入上下文后才能使用 `self.ctx`。配置由 SDK 的 `PluginConfigBase` 在边界校验；插件内部不重复校验同一配置。

## Gateway

Minecraft 使用 SDK 的 `@MessageGateway("duplex", platform="minecraft", protocol="mineflayer")` 声明公共聊天网关。worker 的 IPC 健康、Minecraft 登录和 `spawn` 是不同状态；只有 worker 协议 ready、Minecraft 已 spawn 且认证完成（或无需认证）时才调用 `ctx.gateway.update_state(..., ready=True)`。

入站通过 `ctx.gateway.route_message()` 传递 Host `MessageDict`，不是 SDK 的 `MaiMessages` 模型。最小字段为：

```json
{
  "message_id": "服务器会话和序号组成的稳定 ID",
  "platform": "minecraft",
  "message_info": {
    "user_info": {"user_id": "玩家稳定 ID", "user_nickname": "玩家名"},
    "group_info": {"group_id": "公共服务器频道", "group_name": "Minecraft 公共聊天"},
    "additional_config": {}
  },
  "raw_message": [{"type": "text", "data": "聊天正文"}]
}
```

`route_metadata` 包含 `self_id` 与 `connection_id`；`external_message_id` 和 `dedupe_key` 使用 worker session 与事件序号。Mineflayer 原始对象不跨越宿主边界。

Microsoft 登录配置中的 `username` 仅标识本地凭据缓存。Supervisor 在处理 `spawn` 时记录真实 Java 玩家名，再更新 gateway readiness；网关 `account_id`、路由 `self_id`、自己的聊天过滤、提及识别及回复历史均使用该会话的真实游戏名。

出站实现 `send_to_platform(message, route, metadata, **kwargs)`，只接受本服务器公共频道的纯文本消息，并返回 `success` 与 `external_message_id`。Mineflayer 的 `bot.chat()` 只表示本地提交，不表示服务器确认。

## 公开能力边界

阶段4–8注册 Minecraft 群聊范围的公开 SDK Tool，并声明 `llm.generate`。`models.enabled=true` 时分别使用 `ctx.llm.generate(task_name="planner")` / `task_name="replyer"`；任务名可配置。模型请求经过 Host 当前配置和授权，不创建第二套 Provider，也不导入 Planner/Replyer 私有实现。工具、任务和专用对话的完整边界见 [阶段4–8合同](phase4-8.md)。

## 配置、权限和 stream 映射

配置由 Runner 生成/加载，更新 `scope="self"` 时 SDK 先注入新配置，插件再停止旧 worker、加载新配置；不重复调用 `set_plugin_config()`。停止旧会话前仍使用旧账号和 stream 上报状态。

固定 Host 1.4.9 的结构化保存函数递归跳过 `key == "version"`，因此 `connection.version` 可能在响应中改变但未落盘，也不会触发配置回调。修改版本使用官方原始 TOML 入口 `PUT /api/webui/plugins/config/{plugin_id}/raw`；已实测保存 26.2 后产品门禁拒绝且 worker 为 0，恢复 26.3 后重新上线。不修改 Host 源码或重命名产品字段来绕过该差异。

| 分组 | 键与默认值 | 当前语义 |
| --- | --- | --- |
| plugin | `config_version="1.0"`, `enabled=true` | SDK 配置版本；`enabled` 是 Host 官方插件开关保留字段，与 `connection.enabled` 分开 |
| connection | `enabled=false`, `host="<server-host>"`, `port=<server-port>`, `username="MaiCraft"` | 默认不创建 Node 进程 |
| connection | `auth="offline"`, `version="26.3"`, `edition="java"`, `release="release"`, `experimental=false` | 1.21.1 可用；原生 26.3 需显式 `experimental=true`；其他版本在联网前拒绝；`auth="microsoft"` 使用 Xbox 设备码直连登录 |
| connection | `profiles_folder=""`, `stream_id="minecraft:public"`, `chat_cooldown_ms=250` | 空缓存目录解析到 `ctx.paths.data_dir/microsoft-profiles`，自定义相对路径也以 Host 数据目录为基准；频道 ID 在同一服务器重连后保持稳定 |
| connection | `proxy_url=""`, `login_password_env=""`, `login_timeout_ms=30000` | HTTP CONNECT 代理；仅配置密码环境变量名；确切系统登录提示触发一次 `/login`，认证失败/超时不重放 |
| connection | `microsoft_timeout_ms=900000` | Microsoft 设备授权预算，范围 100–1200000 毫秒；此模式要求代理与服务器密码登录配置为空 |
| worker | `request_timeout_ms=5000`, `startup_timeout_ms=10000`, `stop_timeout_ms=5000` | 请求、ready+spawn+authentication、停止等待上限；Microsoft 模式额外增加 `microsoft_timeout_ms`；服务器密码登录时 startup 应覆盖 login 等待 |
| worker | `max_restarts=2`, `restart_delay_ms=1000` | 每次加载最多启动 3 个顺序会话；每次先回收旧进程，不重放请求 |
| behavior | `relay_chat=true` | 入站/出站公共聊天开关 |
| connection | `actions_enabled=false` | 显式启用受限行动、物理步进和Pathfinder；仍需各行动权限 |
| reactive / models | `reactive.enabled=true`, `models.enabled=false` | 本地危险检测；专用Planner/Replyer路由默认关闭 |
| permissions | `allowed_player_ids=[]`, `allowed_stream_ids=[]`, 所有 `allow_*` 为false | 按UUID/玩家名过滤入站；行动按类别授权；不开放服务器命令 |
| automation | `enabled=false`, `max_duration_ms=60000` | 显式开启已安装蓝图建造与有限循环；仍需对应行动权限，范围见 [阶段9–12合同](phase9-12.md) |

| Minecraft | Host MessageDict / gateway |
| --- | --- |
| 本地账号 | `platform="minecraft"`, `account_id=实际Java玩家名`, `scope="public"`；Microsoft 配置的 `username` 仅是缓存标识 |
| 单服务器公共频道 | `message_info.group_info.group_id=connection.stream_id`；多服务器必须使用不同配置值 |
| 玩家身份 | `user_info.user_id=uuid`，无 UUID 时使用玩家名；`user_nickname=username` |
| 消息正文 | `raw_message=[{"type":"text","data":"正文"}]`，`data` 是字符串而不是对象 |
| 消息去重 | `session_id:sequence` 同时用于 message ID、external ID、dedupe key |
| 路由元数据 | `self_id`, `connection_id`, `server`, `dimension`, `player_id` |
| 出站 | 只接受 `platform=minecraft` 且 group_id 匹配的纯文本；1–256 字、无换行、非 `/` 开头；URL 中的 `/` 允许 |

manifest 使用 `plugin_type="adapter"`。Runner 的 `not_adapter` 分流会跳过它，须使用实际接纳 adapter 的 `trusted_or_adapter` 分流；不能改成 extension 或用 `force_plugin_compatibility` 绕过。当前普通能力为 `llm.generate`；gateway仍使用 SDK 专用 `host.route_message` / `host.update_message_gateway_state`，不能凭空添加 `gateway.*` 权限。

## Planner / Replyer 公开合同

SDK 2.23.0 的公开参数为：

```text
ctx.llm.generate(prompt, model="", temperature=None, max_tokens=None,
                 *, task_name=None, model_name="", **kwargs) -> dict
ctx.llm.generate_with_tools(prompt, tools, model="", temperature=None, max_tokens=None,
                            *, task_name=None, model_name="", **kwargs) -> dict
```

当前只调用 `generate`，显式传 `task_name`，读取Host `{success,response,...}`并在模型输出边界校验决策。固定Host能力入口不透传任意 `response_format`，因此不把模型结构约束当作已由provider保证。Replyer不传工具定义，生成结果经Minecraft gateway发送；真实Runner及配置模型回执见 [本轮验收](acceptance-phase8-2026-12-08.md)。

`models.enabled=false`保持Host普通聊天入站；true改用本插件32项消息队列和有界历史，避免Host普通聊天同时回复。工具由SDK `plugin.invoke_tool`调用；玩家白名单启用时因固定Host上下文可被参数覆盖，公开Tool返回 `context_unverified`，已验证Minecraft入站身份的专用路由仍可执行获授权行动。

候选事件为 `ON_MESSAGE`、`ON_PLAN`、`POST_LLM`；候选命名 Hook 为 `maisaka.planner.before_request`、`maisaka.planner.after_response`、`maisaka.replyer.before_request`、`maisaka.replyer.after_response`、`send_service.before_send`。目标 Host 的动态清单、payload、执行顺序、BLOCKING/OBSERVE、超时和 allow_abort 仍待运行时验证，不声明这些 Hook 已可用。`ctx.maisaka.reply.generate()` 也是后续候选，不等同于私有 ReplyerManager，且不会自动发送或写入历史。

## IPC v1 执行合同

单一 schema 为 `protocol/bridge.schema.json`，TS 类型由 `generate:types` 生成，`check:protocol` 检测漂移。Node 在环境配置和请求入口用 AJV 校验；Python 在 worker stdout 入口只接纳 response/event 并用同一 schema 校验，之后信任类型化边界。每行 UTF-8 JSON 加换行，最大 65536 字节；stdout 不承载日志，stderr 由 `ctx.logger` 收集。

- request：`version=1`, `kind=request`, `request_id`, `action`, `payload`, `deadline_ms`（绝对 Unix 毫秒），可带 `task_id`、`cancellation_id`。
- response：`version=1`, `kind=response`, `request_id`, `ok`，成功仅 `result`，失败仅 `error={code,message,retryable}`。
- event：`version=1`, `kind=event`, `event`, `sequence`（每会话递增，从1开始）、`timestamp`（Unix毫秒）、`payload`。

`microsoft_device_code` 仅携带 `{verification_uri,user_code,expires_in}`，登录地址由 schema 限制为 Microsoft 官方设备授权页。Supervisor 在发布普通事件前消费它，只写入管理员日志；不进入 `EventBus`、聊天 gateway、LLM 或工具诊断。access/refresh token、设备授权内部 secret 和证书密钥不跨 IPC。

基础动作 `health`, `observe`, `chat_action`, `cancel`, `shutdown`始终受连接状态约束；显式开启行动后增加 `navigate/interact/mine/place/inventory_action/craft_process/combat/collect_and_deliver/build_structure/redstone_inspect/redstone_operate/automation_monitor/farm_maintenance`。`automation_build`、`automation_run` 在Python侧编译为普通任务步骤，不是额外worker action。聊天成功 `result={submitted:true}` 仅表示本地提交；gateway返回本地关联ID。聊天冷却及行动可取消/超时，已提交的效果不撤回。health/observe不排在普通行动或聊天冷却之后；Python取消发送cancel，断开使旧请求失败且不重放。`observe`返回版本1完整有界快照，字段、去重与会话规则见 [状态协议](state-protocol.md)。

ready仅代表IPC和版本门禁通过；spawn表示游戏出生，authentication完成后才向Host上报ready。death/respawn等待重新spawn，kicked/error/disconnected/进程退出撤销readiness。配置/版本/代理错误和认证失败/超时不重试；可恢复退出按预算顺序重启。停止先shutdown、限时等待、再terminate/kill；旧进程回收后才创建新bot。`danger`与`task_progress`现发送严格schema摘要，并参与任务暂停及模型输入；任务checkpoint独立保存在Python侧。

密码只从worker进程环境读取，普通配置和IPC只带变量名。仅处理确切服务端登录提示，不响应玩家伪造提示、不自动注册。密码脱敏，公共聊天拒绝斜杠命令。CONNECT失败不直连回退。关闭 `actions_enabled` 时禁用物理步进及Pathfinder，不自动移动。

Microsoft 凭据由 worker 在 `profiles_folder` 持久缓存，目录位于源码树外。用户授权后可在后续启动复用或刷新；停止连接后删除对应缓存即可在下次连接重新授权。认证失败、超时或取消会回收进程，并阻止重启预算自动重复设备授权；管理员须处理原因后显式重新启用连接或重载插件。

## 调查来源（固定 commit）

- [MaiBot Python/版本基线](https://github.com/Mai-with-u/MaiBot/blob/8bcdd666dc6e490b41cadf0dd31532882bdea623/pyproject.toml)
- [Runner manifest 校验](https://github.com/Mai-with-u/MaiBot/blob/8bcdd666dc6e490b41cadf0dd31532882bdea623/src/plugin_runtime/runner/manifest_validator.py)
- [Runner 加载器](https://github.com/Mai-with-u/MaiBot/blob/8bcdd666dc6e490b41cadf0dd31532882bdea623/src/plugin_runtime/runner/plugin_loader.py)
- [官方 Telegram 入站 codec](https://github.com/Mai-with-u/MaiBot/blob/8bcdd666dc6e490b41cadf0dd31532882bdea623/src/plugins/built_in/telegram_adapter/codec.py)
- [SDK 插件/配置生命周期](https://github.com/Mai-with-u/maibot-plugin-sdk/blob/f9984673d7e6061832e9306cf0e0daaf375f0f91/maibot_sdk/plugin.py)
- [SDK gateway](https://github.com/Mai-with-u/maibot-plugin-sdk/blob/f9984673d7e6061832e9306cf0e0daaf375f0f91/maibot_sdk/capabilities/gateway.py)
- [SDK llm](https://github.com/Mai-with-u/maibot-plugin-sdk/blob/f9984673d7e6061832e9306cf0e0daaf375f0f91/maibot_sdk/capabilities/llm.py)
- [SDK 开发指南](https://github.com/Mai-with-u/maibot-plugin-sdk/blob/f9984673d7e6061832e9306cf0e0daaf375f0f91/docs/guide.md)

## 运行时验收与未实现项

2026-12-04历史验收的真实MaiBot1.4.9 / SDK2.23.0官方Runner已通过adapter加载、公开gateway双向聊天、插件开关/配置热更新、故障恢复及进程回收。该轮使用公开SDK Command确定性探针，没有调用LLM；阶段8另有真实配置模型验收。两轮均不把候选 `ON_MESSAGE` / 动态Hook标记为已运行验证。离线时 `adapter-status` 的 `allowed=true, reason=adapter_unavailable` 不表示gateway ready。

历史官方Vanilla离线矩阵12/12和独立正版诊断结果见 [阶段0–2报告](acceptance-2026-12-04.md)。外部目标服务器仅验收连接、密码认证、spawn、health和基础observe。阶段4–8的受限行动/任务及真实Host模型回执见 [阶段8报告](acceptance-phase8-2026-12-08.md)，阶段9–12的工具、恢复诊断和候选包见 [交付合同](phase9-12.md) 与 [阶段12报告](acceptance-phase12-2026-12-08.md)。Microsoft 产品入口已接入设备授权、持久缓存和真实玩家身份；独立诊断证据见 [直连真实账号报告](acceptance-microsoft-2026-12-11.md)，正式插件入口的真实账号验收见 [产品验收报告](acceptance-microsoft-product-2026-12-11.md)。动态 Hook 运行时集成仍未开放。

阶段3于2026-12-07通过正式 Supervisor + worker 的官方 Vanilla 26.3 状态/事件验收10/10，双版本协议回归和 Python 边界/会话测试通过。没有重新启动真实 MaiBot Runner；验收范围、结果和复现入口见 [阶段3验收报告](acceptance-2026-12-07.md)。
