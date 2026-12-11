# 运行流程

本页描述从安装到一次聊天行动的完整路径。默认配置关闭 Minecraft 连接和模型，因此仅安装插件不会启动 Node 或连接服务器。

## 1. 安装与准备

1. 让 MaiBot Runner 通过 `_manifest.json` 发现 `maicraft.minecraft-adapter`。
2. 使用 Python 3.12+、MaiBot 1.4.9、`maibot-plugin-sdk==2.23.0`。
3. 保持 `connection.enabled=false` 完成首次加载/卸载检查。此时不需要 Node.js，也不会安装 worker 依赖。
4. 需要连接时，在 Runner PATH 提供 Node.js 22+ 和 npm，复制 [config.example.toml](../config.example.toml) 的相关键到 Runner 管理的配置中。

源码仓库不应执行 `npm ci` 或 `npm run build`。启用连接后，插件将 worker、协议、锁文件和 vendor 输入复制到 Host 数据目录的源码哈希缓存，再在缓存内安装和构建。

## 2. 启动和就绪

```mermaid
sequenceDiagram
    participant H as MaiBot Host
    participant P as Python 插件
    participant W as Node worker
    participant M as Minecraft
    H->>P: 加载配置 / on_start
    P->>P: 校验配置并准备 runtime-cache
    P->>W: 启动 node + MAICRAFT_WORKER_CONFIG
    W-->>P: ready
    W->>M: 建立连接（可选 HTTP CONNECT）
    M-->>W: spawn / 认证结果
    W-->>P: authentication、state_changed、spawn
    P-->>H: gateway readiness=online
```

`ready` 只表示 worker 已加载；`spawn` 表示进入世界；`authentication` 必须是 `not_required` 或 `authenticated`。三者缺一时，在线行动和公开聊天均被拒绝。启动超时会终止当前进程，按重启预算处理。

`auth="microsoft"` 时，worker 先复用 Host 数据目录中的凭据缓存；需要用户授权时，通过 `microsoft_device_code` 向 Supervisor 发送官方登录地址、用户设备码和有效期。Supervisor 只将提示写入管理员日志，不将其发布到普通事件队列或聊天/模型路径。用户完成 Xbox 设备授权后，worker 取得真实 Java 会话，再直连 Minecraft 服务器；出生时将真实 Java 玩家名用于网关账号和自身消息判断。`username` 只作为缓存标识保留。

Microsoft 授权预算默认 15 分钟，在普通启动等待上额外增加；此入口要求 `proxy_url` 和服务器密码环境变量字段为空。授权失败、超时和取消不会自动开启新一轮设备授权。停止连接后可删除 `profiles_folder` 退出账号；默认目录与自定义相对路径均位于 Host 数据目录下，凭据不写入源码树。

## 3. 入站聊天到回复

Minecraft 公共聊天事件进入 Python 后，会关联 `event_id`、玩家和 `stream_id`，再按 `behavior` 过滤重复事件、提及和冷却。未启用模型时，插件只转发公开聊天（`behavior.relay_chat=true`）和确定性状态事件。

启用模型后，Planner 获得经过筛选的聊天、状态和工具目录，只能返回 `act`、`reply`、`clarify` 或 `ignore` 的结构化 JSON：

1. `ignore`：不发送回复。
2. `reply`/`clarify`：Replyer 根据公开上下文生成一条短消息；输出超长、包含命令/提示词/凭据标记或重复上一条时丢弃或使用 fallback。
3. `act`：按 Planner 返回顺序准备工具。工具 schema、玩家/频道授权、能力和开关全部通过后才执行。

Planner 和 Replyer 超时、无效 JSON 或模型不可用时会降级为澄清或确定性 fallback，不会执行未验证的工具调用。

## 4. 工具执行

普通工具由 `ToolExecutor` 串行执行。行动工具先检查在线状态、会话 ID、危险摘要、能力和权限，再向 worker 发送 request。worker 在目标范围、材料、服务端确认和截止时间上再次限制操作；Python 仅在收到成功 response 后报告完成。

多步计划由 `TaskScheduler` 写入 `task-checkpoint.json`。每一步开始前保存 `in_flight`，成功后增加 `completed` 并再次保存。取消、超时、危险或会话改变会暂停或失败；结果不确定的普通步骤禁止自动重放。

`automation_build` 和 `automation_run` 必须单独提交。建造会先检查现场和总材料，再逐块放置、验证并保存 checkpoint；跨会话恢复必须重新核对蓝图摘要、已安装方块和信号状态。总预算由 `automation.max_duration_ms` 约束，暂停时间也计入预算。

## 5. 断线、重启和停机

worker 发生 kick、disconnect、认证失败或进程退出时，Supervisor 清除旧状态、完成/取消待处理请求并记录诊断。可重试故障按顺序重启；达到上限后保持离线。普通任务不会跨会话继续，已安装蓝图只有在用户显式恢复且现场核对通过时可以继续。

禁用连接、插件卸载或 Host 停止会发送 `shutdown`，在 `stop_timeout_ms` 内等待，然后回收进程。关闭完成后不再发送聊天、行动或回复。

## 6. 失败排查顺序

1. 查看 `inspect_health` 或 Supervisor 诊断，确认 `process_running`、`ready`、`spawned`、`authenticated`、`online`。
2. 检查版本门禁：1.21.1 可直接使用；26.3 必须显式 `experimental=true`。Microsoft 登录时检查管理员设备码提示、授权预算和账号的 Java 版资格，确认代理和服务器密码登录配置为空。
3. 检查 worker 构建缓存和 Node/npm 路径。`auto_build=false` 时必须已有当前源码哈希的完成缓存。
4. 检查 `stream_id`、允许玩家列表、能力开关和具体 `permissions.allow_*`。
5. 对 `paused` 任务先用 `task_control.inspect` 读取 checkpoint，根据错误处理材料、危险或现场，再显式 `resume`；不要重复发送不确定的普通动作。
