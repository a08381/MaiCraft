# 阶段 9–12：首版本地交付合同

阶段 9–12 在阶段 0–8 的任务、权限、IPC、取消和会话边界上扩展。首版提供可验证的小型装置与有限循环；不承诺任意红石机器、任意地形生产链或完整生存代理。验收和本地候选包状态以 [本轮报告](acceptance-phase12-2026-12-08.md) 为准。

## 开关与权限

连接、行动、模型和自动化默认关闭。所有新增 worker 工具要求 `connection.actions_enabled=true`；Python 继续核验玩家和频道作用域。26.3 还要求 `experimental=true`。

| 工具 | 参数和边界 | 权限 |
| --- | --- | --- |
| `redstone_inspect` | `positions` 为 1–32 个不同整数坐标；只读 16 格内已加载方块的名称和状态属性 | `allow_redstone` |
| `redstone_operate` | `position`、明确 `powered`；只操作 4.5 格内拉杆或按钮；已满足目标时不重复激活；有界等待服务端确认原组件名称及信号 | `allow_redstone` |
| `automation_monitor` | 1–32 个 `{position,block,properties?}`；可选附近容器、物品及最小/最大数量；先有界等待方块信号传播，再打开检查并关闭容器，不转移物品 | `allow_redstone` |
| `farm_maintenance` | 1–16 个不同整数坐标，`replant=true`；完整预检后只收成熟作物，使用预备种子补种并核对年龄 0 | `allow_farming` |
| `automation_build` | 已安装 `signal-lamp`、整数 `origin`；先检查材料和现场，再逐块放置与验证 | `automation.enabled`、`allow_placement`、`allow_redstone` |
| `automation_run` | 同一蓝图与原点，`cycles=1..6`；先验证初始状态，再逐次开灯、验灯、关灯、验灯 | `automation.enabled`、`allow_redstone` |
| `inspect_health` | Supervisor readiness、会话、状态年龄、请求统计，以及在线 worker 的内存、监听器数量和运行时间 | 玩家与频道授权 |

`verify_timeout_ms` 对红石操作和组件监控为 100–5000 ms；缺省分别 1500 / 1000 ms。返回的属性保留 Prismarine 数据类型，例如作物 `age` 通常是字符串，不把所有属性强制转换为布尔值。

容器仅允许箱子、陷阱箱、木桶、漏斗、发射器、投掷器和潜影盒。`container_full` 是没有空槽的保守判定，不计算同种物品还能合并多少。方块不符、库存不足/超过阈值或容器满返回 `automation_blocked`，调度器保存当前位置并暂停。补料或疏通后可显式恢复确定性的检查；不在异常期间继续循环。

农作物范围为小麦、胡萝卜、马铃薯、甜菜根和下界疣。所有目标、对应耕地、背包空槽和全部补种材料先检查，未成熟作物跳过。服务端拒绝补种或中途取消仍可能留下已收获的一部分；返回错误并停止，不声称自动回滚，也不跨会话重放收获动作。

## Blueprint 与 checkpoint

`blueprints/signal-lamp.json` 声明版本、适用 Minecraft 版本、相对坐标系、材料、依赖顺序、危险步骤、逐块暂停点及恢复策略。首版示例无危险步骤：在原点偏移 `(1,0,0)` 放红石灯，上方 `(1,1,0)` 放拉杆。红石灯目标下方，即原点偏移 `(1,-1,0)`，须已有完整实体支撑方块，装置必须处于触及范围。它用于验证放置、信号传播和 checkpoint，不模拟具有物品产能的机器。

Python 只选择本地安装且通过模型校验的蓝图，不接受模型传入文件路径、脚本或任意 blueprint 正文。材料清单必须等于方块计数，坐标不重复、偏移至多 8 格，依赖必须先出现，所有放置均有检查点。示例编译成 4 个原生工具步骤，6 次完整信号循环编译为 25 步，均在普通任务的 32 步上限以内。高层自动化计划须独立提交，避免其他步骤在蓝图检查前产生效果。

建造前刷新库存，按剩余放置步骤合计材料，并确认待建位置可替换。缺料不会先放置一部分。每次放置之后保存 checkpoint，再验证对应方块和属性；检查结果不符即暂停。

`automation.max_duration_ms` 缺省 60000，上限 120000。自动化保存绝对截止时间，暂停时间也计入总时长；恢复不会刷新预算。每个正在运行的步骤同时受剩余总预算和普通行动超时限制。到期明确失败，不无限循环。

普通任务保留阶段 6 的规则：旧会话或不确定动作不能自动重放。建造蓝图增加一个明确的例外：只有用户显式恢复时，重新比较已安装蓝图的内容摘要和完整编译计划、玩家/频道/权限、维度和危险，再读取现场方块。已完成组件须名称及属性均通过核对；唯一不确定的当前放置若已存在，只推进至验证步骤，不重新消耗材料。后续位置被占据或蓝图变化时保持暂停。循环、采掘、丢弃、合成和农作物收获不使用这项跨会话例外。

## 诊断、持久化与关联日志

`ctx.paths.data_dir/task-checkpoint.json` 原子保存任务；`worker-statistics.json` 原子保存有限统计。后者仅含格式版本、会话/重启数、最多 32 类事件，以及最多 64 类动作的请求结果计数、总耗时和最大耗时。超出动作桶并入 `other`。不保存请求正文、模型提示词、聊天内容、连接配置或密码。

`WorkerSupervisor.diagnostics()` 为同步 JSON 摘要；`inspect_health` 在线时额外调用 `health` 取得 Node `process.memoryUsage()`、各事件监听器数量、运行时间和等待中的聊天数。readiness 区分进程运行、IPC ready、spawn、认证、在线和关闭；gateway 被 Host 接受的状态仍由插件管理，不能用进程存在代替在线。

结构化日志前缀为 `maicraft.audit`。`event_id` 关联入站消息与 Planner；`task_id` 关联任务与 checkpoint；`trace_id=task_id:step` 关联工具、IPC request/result；worker 行动和危险携带 `request_id`。Planner、Replyer 和 IPC 记录耗时，不记录自由文本决策 reason。错误和 stderr 清除已配置的服务地址、代理、资料路径、密码环境变量名及其值，并清除常见 token/凭据模式。

`reaction_dispatch_ms` 从危险摘要的检测时间计算到 worker 危险事件发出时间，只衡量本地首步分发，不包括采样间隔、IPC 或 LLM。全链路延迟应分别读取相应阶段日志，不将这个数当作服务器端响应时延。

## 验收与发布边界

双版本真实 Mineflayer loopback 覆盖协议、权限、幂等、取消、监控和作物预检；独立官方 Vanilla 26.3 世界验证真实方块、信号延迟、容器、漏斗收集、补种和真实 worker 重启。真实 Host 及配置模型另行验证消息到 Planner / 工具 / Replyer 的链路。

阶段 12 产出可复现的本地 ZIP、逐文件 SHA-256、归档校验、干净目录依赖安装和运行检查。没有远程仓库或公开发布操作。manifest 所需作者/仓库 URL 尚需项目所有者提供；项目自有代码采用 MIT 许可。该元数据限制不影响本地安装候选包，不能将其描述为已公开发行。构建和回滚见 [发布文档](release.md)。

保留的扩展范围：容器任意转移、熔炼/酿造、复杂机器 blueprint、朝向/依赖求解器、自动供料与产物分配、任意地形导航、完全自动脱险和 Microsoft 认证。
