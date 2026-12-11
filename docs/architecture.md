# 架构

MaiCraft 是 MaiBot 的 Minecraft Java 适配器。它把 MaiBot 的群聊、模型和插件工具接口连接到一个独立的 Node.js Mineflayer worker；worker 只负责游戏连接与游戏操作，Python 插件负责宿主生命周期、权限、任务和回复策略。

## 组件

```text
MaiBot Runner / Host
        │ PluginContext、gateway、LLM、配置
        ▼
Python 插件（plugin/）
  ├─ WorkerSupervisor：启动、就绪门禁、IPC、重启与回收
  ├─ ToolExecutor：工具目录、schema、权限、行动锁
  ├─ TaskScheduler：多步任务、checkpoint、暂停/恢复/取消
  ├─ Planner / Replyer：可选模型决策与公开回复
  ├─ BotState / EventBus：快照、事件去重、有界队列
  └─ WorkerTelemetry：统计、审计日志、脱敏
        │ JSON Lines stdin/stdout
        ▼
Node.js worker（worker/src/）
  ├─ Mineflayer + minecraft-protocol：连接 Minecraft
  ├─ Microsoft 认证：Xbox 设备授权、Java 会话与凭据缓存
  ├─ 状态观察器：快照、变化字段、实体/库存/方块摘要
  ├─ ActionController：导航、挖放、库存、交互、战斗、红石、农作物
  ├─ ReactiveController：本地危险检测和行动抢占
  └─ HTTP CONNECT（可选）：通过代理建立到服务器的隧道
        │ Minecraft Java 协议
        ▼
Minecraft Java 服务器
```

Python 与 Node 之间通过 `protocol/bridge.schema.json` 约定的 JSON Lines 协议通信。每一行是一个 64 KiB 以内的 request、response 或 event；请求带 `request_id`、截止时间和可选 `cancellation_id`，事件带会话内递增的 `sequence`。协议类型由 schema 生成到 `worker/src/generated/protocol.ts`，修改 schema 后必须重新生成并运行一致性检查。

## 职责边界

- **Host/Runner**：提供 MaiBot SDK、gateway、模型任务和配置持久化。插件不保存实际 `config.toml`，也不替代 Host 的配置接口。
- **Python 插件**：决定何时连接、哪些工具可见、谁可以调用工具、任务能否恢复，以及向群聊发送什么内容。所有外部入参在边界校验后才传入内部组件。
- **Node worker**：验证 worker 配置和每个 request，执行 Mineflayer 操作并把结果转换成受限的公开数据。worker 不解析模型提示词、不接受任意 JavaScript、不发送服务器命令。
- **Minecraft 服务器**：最终确认出生、认证、方块、库存和聊天结果。动作完成前会读取服务端状态进行核对；超时或断线时不会把未确认结果当作成功。

## 生命周期和就绪

连接开启后，插件先在 `ctx.paths.data_dir/MaiCraft/runtime-cache/<源码哈希>/` 准备 worker。Supervisor 启动 `node worker/dist/index.js`，通过 `MAICRAFT_WORKER_CONFIG` 传入 JSON 配置。worker 依次发送 `ready`、认证状态、连接状态和 `spawn` 事件；只有 ready、spawn 和 authenticated 同时满足，Supervisor 才把 gateway 标记为在线并开放需要在线状态的工具。

每次 worker 会话都有新的 `session_id`。进程退出、踢出、断开或死亡会清除旧快照；重启不会复用旧会话的行动结果。Supervisor 按 `max_restarts` 和 `restart_delay_ms` 顺序重启，达到上限、配置错误或不可重试错误后保持离线。

Microsoft 模式在认证期间保持离线，`microsoft_timeout_ms` 默认提供 15 分钟额外等待。设备码通过单独的严格事件交给 Supervisor，仅在管理员日志展示；该事件不进入 `EventBus`、模型上下文或聊天路由。认证成功仍须等待 `spawn`；Supervisor 在通知网关上线前记录真实 Java 玩家名，配置中的 `username` 保留为凭据缓存标识。认证失败、超时或取消后不会自动重复设备授权。

## 状态和事件

worker 每 250 ms 补采样，并在位置、生命、实体、库存、手持物或方块等业务字段变化时发布完整快照。Python 端以完整快照替换当前状态；`changed` 只用于筛选和日志，不是需要合并的补丁。事件队列容量为 128，溢出时丢弃最旧事件并保留最新状态。重复序号会被丢弃，倒序或冲突序号会被拒绝。

快照包含连接、服务器、玩家、维度、位置/速度、生命/饥饿、附近实体、库存、3×3×3 方块摘要以及当前 `task`/`danger` 摘要；不包含密码、原始 Mineflayer 对象或完整世界数据。字段范围和替换规则见 [状态协议](state-protocol.md)。

## 数据和安全边界

运行时缓存、任务 checkpoint 和统计文件位于 Host 管理的数据目录，不写入插件源码树。日志会清除服务器地址、代理、路径、密码环境变量名和值以及常见凭据模式。密码只从启动 Runner 的环境变量读取，IPC 仅传递环境变量名。Microsoft 的 access/refresh token 与证书密钥只由 worker 内部使用，不跨 IPC、不进入聊天或模型输入；授权缓存保存在 `profiles_folder`，默认路径为 Host 数据目录的 `microsoft-profiles`，自定义相对路径也以该数据目录为基准。该入口只支持直连，拒绝同时配置代理和服务器密码登录。`chat_action` 拒绝以 `/` 开头的服务器命令。
