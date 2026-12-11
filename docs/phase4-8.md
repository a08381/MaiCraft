# 阶段4–8：行动、任务与对话合同

本轮交付 Node 本地危险控制、受限游戏行动、SDK 工具、Python checkpoint 任务，以及独立 Planner / Replyer。它们构成有界的首批能力；原计划中的完整生存策略、任意生产流程和红石 blueprint 不在此范围。结果见 [阶段8验收](acceptance-phase8-2026-12-08.md)。

## 开关与调用边界

默认 `connection.enabled=false`、`connection.actions_enabled=false`、`models.enabled=false`，所有 `permissions.allow_*` 行动权限默认 false。单独启用连接只开放观察与聊天；行动还须打开 `actions_enabled` 和对应权限。26.3 始终需要 `experimental=true`；Microsoft 认证使用 Xbox 设备码直连，并须先完成认证后才上线 gateway。

`actions_enabled=true` 时两种支持版本加载 Pathfinder 与物理步进；路径禁止挖掘、搭桥、跑酷、疾跑和超过1格的主动下落。关闭行动时保持只读/聊天模式，不因本地危险检测自动移动。

26.3导航属于实验性的有界场景；遇到墙角碰撞等服务端位置修正会以 `session_interrupted` 中断，不能外推为任意复杂地形均兼容。

完整键见 [config.example.toml](../config.example.toml)：

| 配置 | 默认值与用途 |
| --- | --- |
| `behavior.action_timeout_ms` | 30000；包含等待锁和执行的工具上限，同时作为行动 IPC 的 deadline；基础观察/聊天使用 `worker.request_timeout_ms` |
| `behavior.require_mention_for_actions` / `mention_names` | true / `["麦", "麦麦"]`；账号名同时参与提及识别 |
| `behavior.reply_cooldown_ms` / `max_reply_chars` | 3000 / 160；回复节流与长度上限 |
| `behavior.history_messages` / `report_actions` / `tone` | 12 / true / 简短自然的群友语气 |
| `reactive.enabled` / `sample_ms` | true / 100；事件驱动加周期补采样 |
| `reactive.hostile_distance` / `low_health` / `low_hunger` | 5 / 8 / 6；检测阈值 |
| `reactive.action_ms` / `cooldown_ms` | 750 / 2000；移动处理窗口和解除等待；进食至少留出2000ms完成原版使用动作 |
| `models.enabled` | false；显式选择 Minecraft 专用对话路由 |
| `models.planner_task` / `replyer_task` | `planner` / `replyer`；使用宿主配置的任务，不是另建模型客户端 |
| `models.planner_timeout_ms` / `replyer_timeout_ms` / `max_tokens` | 20000 / 15000 / 1200 |
| `permissions.allowed_player_ids` / `allowed_stream_ids` | 空列表表示不另加白名单；频道仍必须等于当前连接的 `stream_id` |

## SDK 工具与受限行动

工具使用公开 `@Tool(..., platforms=["minecraft"], chat_scope="group")`，由 Host `plugin.invoke_tool` 调用，也可直接使用 `ToolExecutor.execute(name, arguments, player_id, stream_id)`。目录按 worker capability、配置和权限过滤。参数在 Python 工具入口按共享 schema 校验，IPC 在各进程入口独立校验。

| 工具 | 支持范围 | 行动权限 |
| --- | --- | --- |
| `observe_self` / `observe_entities` | 自身摘要；32格内最多32实体，可筛选名称/类型/半径 | 无 |
| `inspect_blocks` / `inspect_inventory` / `inspect_environment` | 周围3×3×3已加载方块、玩家库存、维度与危险；名称筛选 | 无 |
| `inspect_task` / `task_control` | checkpoint 状态；inspect / pause / resume / cancel | 频道与玩家授权 |
| `navigate` | 单次目标最多128格，有限到达半径，不改造路径 | `allow_movement` |
| `interact` | 4.5格内 activate / open / close；打开容器返回有界物品摘要 | `allow_interaction` |
| `mine` / `place` | 4.5格内单方块采掘/放置，检查材料、支撑与服务端方块变化 | `allow_mining` / `allow_placement` |
| `build_structure` | 按顺序放置最多64个方块，失败停止 | `allow_placement` |
| `inventory_action` | 玩家槽位移动、装备、快捷栏选择、最多64个物品丢弃 | `allow_inventory` |
| `craft_process` | 按可用配方合成最多64个目标物品，支持背包/附近工作台 | `allow_crafting` |
| `combat` | 3格内非玩家实体，最多5次攻击或停止；不追击 | `allow_combat` |
| `collect_and_deliver` | 导航到指定已可见掉落物，检查指定物品，再到目标坐标丢出交付 | `allow_collection` |
| `chat_action` | 1–256字单行公共聊天，拒绝斜杠命令 | `relay_chat` |

容器仅支持查看/关闭，尚无任意容器转移协议；`craft_process` 不含熔炼、酿造或工作站生产。`build_structure` 没有蓝图依赖/回滚系统；要获得逐方块 checkpoint，应提交多个 `place` 步骤。采集交付检查当前库存，尚不追踪掉落物与新增库存的唯一归属。

工具结果为 `{success, code, content, result? ,error?}`。典型拒绝码有 `invalid_arguments`、`permission_denied`、`wrong_stream`、`not_connected`、`capability_unavailable`、`deadline_exceeded`、`safety_interrupted`。普通行动共用一个排他锁；取消、断线、死亡、位置修正和危险抢占停止当前行动，不重放旧请求。

固定 Host 1.4.9 的工具参数合并允许模型覆盖注入身份字段。身份字段不出现在本项目工具 schema；配置玩家白名单时，公开 Tool 路径返回 `context_unverified`，受限玩家控制须来自已验明身份的 Minecraft 入站消息。不存在任意 JS、Mineflayer 方法名或服务器命令入口。

## 本地危险控制与 checkpoint

`worker/src/reactive.ts` 按固定优先级识别虚空、热方块、缺氧、头部窒息、下坠、来向弹射物/TNT、低生命、敌对实体、燃烧、饥饿与边缘。检测不等待 Python 或 LLM；立即中断普通行动，发布 `danger`，按条件停止、上浮、向相邻可站立方块撤退或使用现有食物。重复同一危险不重复启动处理；持续无危险达到 cooldown 才清除。

这是有限的本地处理策略：没有自动寻找水源、搭救平台、远程避障逃跑、弹射物轨迹预测或全部敌对行为模型。`danger=null` 表示当前检测器没有活动告警，不能据此保证环境安全。

`plugin/tasks.py` 接收最多32步已注册工具计划，先校验全部步骤，执行前/完成后原子保存 `ctx.paths.data_dir/task-checkpoint.json`。状态为 running / paused / completed / failed / cancelled；保存玩家、频道、worker 会话、维度、完成步数、最近结果以及 in-flight / uncertain 标记。

危险、断线、卸载和取消会停止后续步骤。恢复需要相同玩家、频道、会话、维度和已解除危险；上一步结果不确定或会话改变时返回 `cannot_resume`，需要重新规划。不会因重连自动重放可能已经完成的挖掘、放置、丢弃或合成。

## Planner / Replyer 路由

`models.enabled=false` 沿用公开 gateway `route_message` 进入 Host 普通聊天。`models.enabled=true` 时，Minecraft 入站进入本插件有界队列（32项）和历史（默认12条），由 `ctx.llm.generate(task_name=...)` 分别调用 Planner 与 Replyer，再通过产品 Minecraft gateway 发送。该模式使用自身有界上下文，不额外注入 Host 普通聊天历史，避免两条聊天链重复回复；没有依赖未验证 Event/Hook 或导入宿主私有模块。

Planner 提示词版本 `minecraft-planner-1`，只接纳严格 JSON 的 act / reply / ignore / clarify。act 最多16个工具调用，经完整工具计划校验、玩家授权、提及和最新会话/危险检查才执行。超时、拒绝或非法结构改为澄清，不执行模型给出的不合法行动。

Replyer 版本 `minecraft-replyer-1`，独立调用且不提供工具定义。reply / clarify 只对提及本账号或别名的消息回复；行动按 `report_actions` 与决策 report 汇报可公开结果。事件去重、冷却、相同正文抑制和长度/单行/敏感标记筛选限制刷屏与泄露；失败使用固定简短降级文案，不转发 provider 错误或内部堆栈。

行动计划在后台执行，入站对话仍可处理独立 `task_control` 暂停/取消请求；回复发送前重新核验事件所属会话，模型等待期间重连不会向新会话发送旧回复。
