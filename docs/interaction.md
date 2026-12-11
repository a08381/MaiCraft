# 用户交互

MaiCraft 面向 Minecraft 公共群聊提供聊天转发、状态观察和受限游戏行动。具体可见工具会随连接版本、worker 能力、配置开关和权限动态变化。

## Microsoft 设备授权

管理员将 `auth` 设为 `"microsoft"`，保持代理及服务器密码登录字段为空后启用连接。需要授权时，在管理员日志中查看 Microsoft 官方登录页、设备码和有效期，并在网页完成真实账号授权。设备码不会发到 Minecraft 公共聊天、模型上下文或公开工具结果中。默认等待为 15 分钟，等待期间网关保持离线；授权失败、超时或取消后，处理原因并显式重新启用连接再试。

配置中的 `username` 是缓存标识；上线后聊天自身过滤、网关账号和提及识别使用实际 Java 玩家名。授权缓存默认保存在 Host 数据目录的 `microsoft-profiles`，后续启动会复用。退出账号前先停止连接，再删除相应缓存。配置范围见 [Microsoft 登录](configuration.md#microsoft-登录)。

## 聊天

- Minecraft → 群聊：`behavior.relay_chat=true` 时转发公共聊天。
- 群聊 → Minecraft：`chat_action` 发送单行公共消息；消息最长 256 字，受 `chat_cooldown_ms` 限制，不能以 `/` 开头。
- 模型回复：`models.enabled=true` 且 Host 配置了 Planner/Replyer 任务后才启用。`require_mention_for_actions=true` 时，行动请求必须提及实际游戏名或 `mention_names` 中的名称；普通群聊默认不触发行动。
- Replyer 只根据公开结果生成短消息，受 `max_reply_chars`、`reply_cooldown_ms` 和重复消息抑制约束。

## 观察工具

这些工具不修改世界，通常在 worker 具备 `observe` 能力后可见：

| 工具 | 用途 |
| --- | --- |
| `observe_self` | 位置、速度、生命、饥饿、当前任务和危险 |
| `observe_entities` | 32 格内实体摘要，可按半径、名称、类型筛选 |
| `inspect_blocks` | 玩家周围 3×3×3 已加载方块 |
| `inspect_inventory` | 玩家物品、空槽和快捷栏，可按物品名筛选 |
| `inspect_environment` | 服务器、维度、附近方块和危险 |
| `inspect_task` | 当前任务、checkpoint、完成步数和错误 |
| `inspect_health` | readiness、会话、请求耗时、事件/重启计数和 worker 资源摘要 |

## 行动工具

需要同时满足 `connection.actions_enabled=true`、对应 `permissions.allow_* = true`、版本门禁和 worker 能力。工具参数由共享 schema 校验，失败会返回稳定的 `code`，不会执行后续步骤。

| 类别 | 工具 |
| --- | --- |
| 移动与世界 | `navigate`、`mine`、`place`、`build_structure` |
| 交互与物品 | `interact`、`inventory_action`、`craft_process`、`collect_and_deliver` |
| 生物 | `combat`（拒绝攻击玩家） |
| 红石与农作物 | `redstone_inspect`、`redstone_operate`、`automation_monitor`、`farm_maintenance` |
| 任务 | `task_control` 的 `inspect`、`pause`、`resume`、`cancel` |
| 蓝图 | `automation_build`、`automation_run`（需启用 automation 和 `signal-lamp` 蓝图） |

常见限制包括：导航距离有限、方块交互通常须在 4.5 格内、观察方块须在 16 格内、战斗目标须可见且非玩家、容器只读监控不转移物品、农作物必须先准备补种材料。行动期间检测到敌对目标、低生命或低饥饿等危险时，本地控制器会抢占并暂停普通行动。

## 权限和身份

工具调用必须来自 `minecraft` 平台的群聊上下文。`stream_id` 必须等于 `connection.stream_id`；配置了 `allowed_stream_ids` 或 `allowed_player_ids` 时，还必须分别命中允许列表。模型不能覆盖注入的玩家和频道身份；缺少可信上下文会返回 `invalid_context` 或 `context_unverified`。

## 任务状态

任务状态包括 `running`、`paused`、`completed`、`failed` 和 `cancelled`。任务繁忙时不会接收新的计划。以下情况通常会暂停：危险、缺料、容器阈值不满足、连接丢失、蓝图现场占用或取消；超时和不可恢复的合同错误会失败。

插件重载后，运行中的 checkpoint 会变为 `paused` 并要求显式恢复。普通任务遇到旧会话或不确定的 in-flight 步骤会拒绝恢复并要求重新规划；已安装蓝图恢复前会重新检查摘要、权限、维度、方块和信号状态。

## 用户可见的失败码

| code | 含义 | 处理建议 |
| --- | --- | --- |
| `not_connected` | worker 尚未在线 | 检查 readiness 和服务器连接 |
| `permission_denied` / `wrong_stream` | 开关、身份或频道不允许 | 检查权限与 stream 配置 |
| `capability_unavailable` | 当前版本/能力未开放 | 检查版本、experimental 和 actions 开关 |
| `deadline_exceeded` | 已超过请求或自动化预算 | 缩短计划或重新提交 |
| `safety_interrupted` | 本地危险尚未解除 | 处理危险后再恢复 |
| `missing_material` / `inventory_full` | 材料不足或背包满 | 补充材料或清理库存 |
| `cannot_resume` | 结果不确定、蓝图改变或预算耗尽 | 重新观察并重新规划 |
| `session_changed` | worker 已换会话 | 等待 online 后重新提交 |

