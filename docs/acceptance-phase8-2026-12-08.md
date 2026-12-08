# 阶段4–8验收记录（2026-12-08）

本轮实现与范围见 [行动、任务与对话合同](phase4-8.md)。Node 控制器、SDK 工具/任务和独立 Planner/Replyer 已集成；验收严格区分协议服回归、正式产品与官方 Vanilla，以及真实 MaiBot Runner / 配置模型调用。没有连接或修改外部目标服，也没有改变用户安装实例的配置。

## 自动回归

| 检查 | 结果 |
| --- | --- |
| Node 构建、原生依赖检查与测试 | 14/14；含双版本行动门禁、本地危险抢占与原阶段状态/认证回归 |
| Planner / Replyer 专项 Python | 30/30，11.08s；真实SDK RPC边界、严格决策、拒绝/超时/取消、敏感输出降级、去重/节流、双版本真实worker对话闭环，以及模型延迟期间会话改变不发送旧回复 |
| Python 完整回归 | **53/53**，45.89s；包含恢复任务后继续接收取消消息、频道白名单、行动汇报开关和Runner提前取消任务时正常关闭worker |
| TypeScript typecheck、协议生成一致性 | 均通过 |

专项回归中的模型返回值是 Host RPC 边界的确定性夹具；下述真实 Host 验收另使用现有配置模型，没有用夹具冒充模型调用。

## 正式产品与官方 Vanilla 26.3

使用原生协议777 / DataVersion5023、官方服务端、Java25，以及本项目 `WorkerSupervisor`、`ToolExecutor`、`TaskScheduler` 和产品 worker。服务器绑定回环，测试世界与历史验收隔离，修改仅发生在本轮测试世界。

`scripts/acceptance/phase8.py .minecraft/phase8` 最终 **11/11**；证据为 `.minecraft/phase8/evidence/phase8-results.json`：

| 场景 | 结果 |
| --- | --- |
| 原生产品能力 | 真实26.3/777身份与显式行动capabilities通过 |
| 观察与权限 | 有界观察、参数/权限边界通过 |
| 有界导航 | 限定场景到达目标通过 |
| 挖放与结构 | 单方块放置/采掘、顺序结构放置通过 |
| 库存与合成 | 玩家库存操作和可用配方合成通过 |
| 交互与容器 | 方块交互、容器打开/关闭通过 |
| 有限战斗 | 近距非玩家实体攻击通过 |
| 采集交付 | 指定掉落物收集、到点丢弃通过 |
| 组合任务与checkpoint | 前往→采掘→拾取→返回→丢弃的5步任务与持久化通过 |
| 本地危险抢占 | 不经过LLM中断普通行动，同危险不反复启动通过 |
| 不确定步骤 | 无法确认已完成步骤不自动重放通过 |

首轮采集路径受到此前搭建方块墙角碰撞影响，服务端位置修正触发 `session_interrupted`；清理测试路径后完整复验通过。保留路径修正即停止的策略，不宣称任意地形导航通过。原有2026-12-04独立探针12/12和2026-12-07阶段3状态10/10仍属历史验收。

最终完整复验为11/11，`worker_stopped=true`、worker退出码0。动作轮官方日志保留在 `.minecraft/phase8/evidence/vanilla-actions.log.gz`；生命周期复验结束后，官方服保存世界并停止，Java与管理进程退出码0。本地危险项记录的约287ms包含测试端控制台投递与等待时间，不作为检测器自身延迟的精确基准。

## 真实 MaiBot Runner 与模型

在忽略目录 `.minecraft/phase8-host` 新建独立宿主工作区，复制此前隔离实例的 Host/Bot 配置与模型目录；不修改原实例。固定 MaiBot1.4.9 / SDK2.23.0，使用官方 CLI 启动 Runner，产品账号 `MaiCraft8` 连入本轮官方26.3服。此次关闭行动权限、打开专用模型路由，使用 Host 已配置的 `planner` / `replyer` 任务。

独立原生Mineflayer见证客户端发送“MaiCraft8，你好！请用一句简短中文向我打个招呼，不要采取游戏行动。”。最终集成代码复验日志记录Planner `mode=reply, reason=greeting`，随后Replyer `sent=True`。见证客户端收到账号MaiCraft8的“你好呀！我是MaiCraft8，很高兴见到你！”，`errors=[]`。此前首轮亦成功，且同期无提及的测试标记得到ignore，没有触发游戏行动。最终复验包含模型延迟会话隔离及后台行动路由的最新代码。

| 证据（忽略目录内） | 内容 |
| --- | --- |
| `.minecraft/phase8-host/evidence/host-roundtrip.json` | 见证客户端出生、发送、接收正文和错误列表 |
| `.minecraft/phase8-host/evidence/host-model-stdout.log` | 官方Runner、Planner mode=reply、Replyer sent=True及修复前停止日志（另保留host-stdout.log） |
| `.minecraft/phase8-host/evidence/host-clean-stop-stdout.log` / `host-clean-stop.json` | 最终Supervisor修复后的真实Runner上线→官方CLI停止，worker及两Runner退出码均0 |
| `.minecraft/phase8-host/evidence/host-summary.json` | 两模型任务、隔离范围、原模型轮结果及最终clean_stop证据 |

模型回执轮中宿主正常停止，两Runner退出码0、worker被回收但退出码1。复核发现固定Runner会先取消受跟踪任务、再调用插件on_unload，导致Supervisor提前terminate worker。最终Supervisor处理该取消边界并先限时发送shutdown；同一独立Host关闭模型后重新上线官方26.3服，经官方CLI停止，worker退出码 **0**、两Runner均 **0**。18008端口关闭，已知Host/Bot/Runner进程全部退出；此次只复验生命周期，没有新增模型调用。修复前日志单独保留。

模型凭据仅保留在本地忽略的验收配置，报告不复制凭据、服务地址或提示词响应堆栈。

## 本轮边界

默认仍禁用连接、行动和模型。26.3实验开关、各行动授权、玩家/频道限制与产品 Microsoft 门禁继续生效。工具是有界首批实现，容器转移、熔炼/酿造、持续战斗、完整生存逃生和阶段9红石 blueprint 尚未交付；不能从单轮验收外推所有世界、服务器插件或模组行为。
