# 状态快照与内部事件

状态实现位于 `worker/src/state.ts`、`plugin/state.py` 和 `plugin/host.py`。共享合同为 `protocol/bridge.schema.json` 的 `botSnapshot`、`snapshotPayload`；TypeScript 类型由该 schema 生成。

## 快照字段与范围

`observe` 成功时直接返回完整 `BotSnapshot`。原阶段2的 `connected` 改为 `connection.state`，`food` 改为 `hunger`；消费者须使用快照版本1的字段。

| 字段 | 语义 |
| --- | --- |
| `snapshot_version` | 固定为1；与 IPC envelope 的 `version=1` 分别校验 |
| `revision` | 单个 worker 会话内从1开始，业务字段变化时递增 |
| `captured_at` | 本次采样的 Unix 毫秒时间；仅时间变化不发布事件、不增加修订号 |
| `connection` | `state` 与 `authenticated`；与宿主 ready/spawn/authentication 门禁分别维护 |
| `server` / `player` | 配置的服务器地址、端口、版本，以及玩家名和可用的 UUID |
| `dimension` / `position` / `velocity` | 当前维度、三维位置和速度；未出生时维度为 `unknown`，位置和速度为 `null` |
| `health` / `hunger` | 可用时的生命与饥饿值，否则为 `null` |
| `entities` | 32格内最多32个其他有效实体，按距离、实体 ID 排序；只含标识、类型、玩家名、位置、速度及距离 |
| `inventory` | 玩家槽位0–45中的物品名和数量、36个背包槽中的空槽数、当前快捷栏索引；不含 NBT、容器窗口或物品组件 |
| `blocks` | 以玩家所在方块为中心的3×3×3范围，最多27个已加载方块；包含位置、名称和 state ID，未加载位置不作空气推断 |
| `task` | 当前worker动作 `{request_id,action,status,started_at}` 或null；status为running/interrupted；Python多步checkpoint由 `inspect_task`另行读取 |
| `danger` | `{reason,priority,detected_at}` 或null；阶段4起由本地检测器维护，null不代表环境绝对安全 |

实体、槽位、方块和字符串长度有 schema 上限，stdout 帧仍受64 KiB限制。快照不包含 Mineflayer 原始对象、认证密码或完整世界数据。

## 发布与替换规则

Worker 监听位置、生命、实体、库存、手持物和区块/方块事件，并每250ms补采样。同一批同步事件通过微任务合并；字段没有变化时不发布 `snapshot`。

事件格式为：

```text
event="snapshot"
payload={snapshot: 完整BotSnapshot, changed: 发生变化的顶层业务字段名列表}
```

首个快照的 `changed` 包含全部13个业务字段；此后只列出变化字段，不包含 `snapshot_version`、`revision`、`captured_at`。列表不为空且不重复。每一帧都包含完整快照，接收方直接替换；`changed` 用于日志和消费者筛选，不作为合并补丁。

`observe` 会即时采样，必要时先产生状态事件，再返回相同修订号的快照。无状态变化时，读取可更新 `captured_at`，不额外增加事件。

未出生、死亡、等待重生及断开期间，位置、速度、生命、饥饿为空，实体、库存物品和方块列表清空。重生会重置实体可见集合，后续只纳入本次世界收到的实体；库存恢复后反映服务端实际槽位，维度切换不会擅自清除合法库存。

## Python 状态与事件总线

`WorkerSupervisor.state` 为 `BotState`，提供 `session_id`、`online`、最后事件 `sequence` 和最新 `snapshot`。`WorkerSupervisor.events.queue` 提供 `BotEvent`，包含会话、事件序号、时间、名称及已通过协议校验的 payload；原 gateway 事件回调继续运行。

队列容量128。队列满时移除最旧项并增加 `events.dropped`，不阻塞 IPC 读取；消费者应读取最新 `state.snapshot` 获取完整当前状态。消费队列后可调用 `queue.task_done()`。

序号在每个 worker 会话从1递增。最近128个已处理的 `(sequence, event)` 重复项直接丢弃，不重复修改状态、入队或路由聊天；其余倒序及同序号不同事件报协议错误。新会话重置去重记录、队列和丢弃计数。

死亡、断线及进程退出立即使旧状态失效；每次重启创建新的 `BotState`。持有旧状态对象的消费者能看到其离线、快照清空，不能跨会话使用旧位置。

事件由 stdout 入口按共享 schema 校验；`observe` 响应按对应待处理请求的动作校验 `botSnapshot`。通过入口后使用类型化状态，不再重复校验。快照版本、异常字段、类型或额外原始对象不符合合同时明确拒绝。状态日志仅记录 session、sequence、revision 和 changed，校验错误仅记录位置和规则名称。

阶段4–8沿用快照版本1，将原来固定null的 `task` / `danger` 扩为严格有界摘要。`danger`事件为 `{danger,action,interrupted_request_id}`，`task_progress`为 `{task}`；危险变更即时通知Python暂停普通任务，快照随后反映同一状态。行为与限制见 [本地控制与checkpoint](phase4-8.md#本地危险控制与-checkpoint)。

## 本地验收入口

阶段9–12沿用快照版本1。新增红石/容器/作物action的结果按共享请求合同返回，不扩张每帧世界快照。health增加Node运行时间、内存、监听器数量和等待聊天数；Supervisor诊断、独立统计文件、日志关联ID及建造蓝图的现场核对恢复见 [阶段9–12合同](phase9-12.md)。普通不确定动作仍不自动重放。

常规 Node/Python 命令见 [README](../README.md)。Node 测试启动真实 1.21.1 和26.3协议服务端，覆盖状态变化、无变化时静默、完整观察、生命周期与 schema 拒绝；Python 测试覆盖实际 stdout 边界、去重、有界队列、会话重置和正式 Supervisor 链路。

官方 Vanilla 验收在单独的新世界进行。设置 `MAICRAFT_JAVA`、`MAICRAFT_SERVER_JAR`，确认隔离测试环境的 EULA 后，在两个终端使用同一个验收根目录：

```text
node worker/scripts/acceptance-vanilla.mjs server <验收根目录>
uv run --frozen --offline scripts/acceptance/phase3.py <验收根目录>
```

`phase3.py`仍只验证阶段3状态，场景从隔离服控制台执行，不自动启用新增行动。结果写入 `evidence/phase3-results.json`。阶段4–8产品行动/任务验收另见 [本轮报告](acceptance-phase8-2026-12-08.md)。结束后向该根目录的 `vanilla-offline/commands.jsonl`追加stop并换行，正常保存并停止服务端。
