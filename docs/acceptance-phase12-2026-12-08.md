# 阶段9–12验收记录（2026-12-08）

本轮在阶段0–8基础上完成首版本地交付范围：红石组件检查和操作、已安装小型蓝图、有界自动化、容器阈值监控、成熟作物补种、建造现场核对恢复，以及诊断统计和本地候选包。工具合同与限制见 [阶段9–12](phase9-12.md)，安装与回滚见 [发布文档](release.md)。所有世界修改均在本轮独立回环测试世界完成，没有连接或修改外部目标服务器，没有改动用户原安装实例，也没有上传或公开发布。

## 自动回归

| 检查 | 最终结果 |
| --- | --- |
| Python完整回归 | **61/61**，64.79s |
| Node完整回归 | **19/19**，56.64s；真实Mineflayer的1.21.1及26.3 loopback |
| TypeScript typecheck | 通过 |
| 协议生成一致性 | 通过 |
| 原生依赖与固定字节向量 | 通过 |

Python覆盖实际SDK入口、权限/配置、Planner/Replyer、任务及蓝图checkpoint、绝对自动化时限、跨会话建造核对、损坏checkpoint拒绝、有限统计与日志脱敏。模型专项夹具验证Host RPC边界，不代替真实模型验收。

Node新增红石幂等操作、信号延迟验证、容器监控、作物预检及取消窗口回归。容器激活包发出前取消会清除等待状态并阻止旧异步延续；发出后取消保留等待状态，迟到窗口关闭后才开放后续行动。两个版本均验证了无过期打开、迟到窗口关闭、后续行动可用和worker不崩溃。

复现命令须在完整开发工作区执行，先构建worker再运行Python集成测试：

```powershell
npm --prefix worker run typecheck
npm --prefix worker test
npm --prefix worker run check:protocol
uv run --frozen --offline -m pytest -q --tb=short
```

## 正式产品与官方Vanilla26.3

独立官方Vanilla26.3、Java25、协议777 / DataVersion5023，绑定隔离回环端口，世界位于 `.minecraft/phase12/vanilla-offline`。使用正式 `WorkerSupervisor`、`ToolExecutor`、`TaskScheduler` 与产品worker，不使用直接操作客户端代替产品工具。

`scripts/acceptance/phase12.py .minecraft/phase12` 最终 **9/9**：

| 场景 | 实际结果 |
| --- | --- |
| 新工具目录及权限 | 新工具可发现，未授权玩家拒绝 |
| 蓝图缺料 | 完成步骤0，目标保持air，没有先放置部分装置 |
| 材料恢复与逐块checkpoint | 补料后显式恢复，4步完成；官方控制台确认拉杆关闭、红石灯未亮 |
| 有界信号循环 | 2轮、9步完成，含开灯/关灯传播后的状态验证 |
| 容器阈值与容量 | 缺料及无空槽均暂停；补料/腾空后显式恢复成功 |
| 漏斗收集与监控 | 真实掉落苹果被漏斗收集，监控读取数量1 |
| 成熟作物维护 | 成熟小麦收获1、补种1，并核对年龄0 |
| 持久化建造恢复 | 实际强杀worker并重启，重新加载checkpoint；现场已有红石灯不重复放置，仅补放拉杆并验证完成 |
| 诊断与短时资源边界 | 连续50次检查后pending为0、监听器数量一致、RSS增加917504字节（0.875MiB），持久化重启统计可读 |

最后一项是短时重复请求检查，不是长期泄漏或吞吐量承诺。统计文件跨验收运行累计，不把其中历史故障计数解释为当前一轮全部无故障。脚本结束时 `worker_stopped=true`、worker退出码 **0**。

随后以最终代码运行既有 `scripts/acceptance/phase8.py .minecraft/phase12`，原阶段4–8官方服场景再次 **11/11** 通过：能力与权限、导航、挖放/结构、库存/合成、交互/容器、有限战斗、采集交付、5步组合任务、本地危险抢占及不确定步骤拒绝重放。证据为 `.minecraft/phase12/evidence/phase8-results.json`，`worker_stopped=true`、退出码0；不将历史阶段8结果代替这次最终回归。

| 本地证据（忽略目录，不随包分发） | 内容 |
| --- | --- |
| `.minecraft/phase12/evidence/phase12-results.json` | 9项结果、工具耗时、停止结果与诊断快照 |
| `.minecraft/phase12/evidence/worker-statistics.json` | 有限会话/重启/事件计数和各行动请求结果/耗时 |
| `.minecraft/phase12/vanilla-offline/server.log` | 官方服务端命令及世界动作日志 |

## 真实MaiBot Host与配置模型

使用官方MaiBot CLI **1.4.9**、SDK **2.23.0**，在 `.minecraft/phase12-host` 独立工作区启动官方Runner。产品账号和见证客户端均使用隔离测试标识，使用现有Host配置的真实 `planner` / `replyer` 任务。没有用测试夹具替代模型输出，也没有修改原安装实例；此轮仅开启所需红石检查权限，未开放自动化或其他世界修改权限。

问候请求经Planner选择reply（3172ms），Replyer生成回复，见证客户端在游戏中收到问候。首个行动请求的模型输出未形成有效决策，日志记录“Planner未返回有效决策”，经安全回退进入澄清，未调用工具；该警告及回复记录保留，不算作行动成功，也不能仅从回复正文推断模型拒绝的原因。

随后用明确的当前Minecraft连接描述重新请求只读红石检查：Planner选择act（5125ms），日志依次记录同一事件的 `task_accepted`、`redstone_inspect`、关联 `trace_id=task_id:0` 的IPC请求/成功结果，以及checkpoint完成 **1/1**。实际结果包含红石灯 `lit=false` 与拉杆 `powered=false`，见证客户端收到行动完成回复“搞定了！”，`errors=[]`。该请求发送至收到回复为 **6074ms**，包含真实模型、IPC和游戏聊天时间，不是纯工具耗时。

官方shutdown CLI退出码0，产品worker及两个Runner退出码均 **0**，日志确认插件卸载、IPC运行时停止和Host优雅退出。已记录的11个Host树进程全部消失，18012端口关闭，stderr为空。

| 本地证据（忽略目录，不随包分发） | 内容 |
| --- | --- |
| `.minecraft/phase12-host/evidence/host-roundtrip.json` | 问候成功及首轮无效决策的澄清回退 |
| `.minecraft/phase12-host/evidence/host-action-retry.json` | 明确指令后的真实行动回复、发送/接收时间、空错误列表 |
| `.minecraft/phase12-host/evidence/host-stdout.log` | Planner/Replyer、事件/任务/请求关联及正常回收记录 |
| `.minecraft/phase12-host/evidence/host-process-tree.json` | 隔离Host本轮进程清理核对范围 |
| `.minecraft/phase12-host/evidence/host-summary.json` | 脱敏汇总、模型耗时、首轮警告及最终清理结果 |

模型凭据、服务地址和私有模型目录只保留在本地忽略的验收配置中，不写入报告或候选包。

## 候选包安装基线

真实Host采用从候选ZIP解压、在全新目录独立安装依赖并重建的产品副本。Host前置干净安装验证包含独立Python和Node依赖安装、SDK入口、默认开关、已安装蓝图、原生固定向量及26.3联网前实验门禁。重新构建的worker和生成协议与包内文件逐字节相同。

前置安装结果位于 `.minecraft/release-smoke-prehost/smoke-results.json`；Host副本与该安装目录747个文件哈希一致，差异列表为空，记录在 `.minecraft/phase12-host/evidence/runtime-hashes.json`。配置和模型目录单独由隔离Host管理，不计入可分发产品文件。

最终候选包及外部校验和位于 `.minecraft/releases/MaiCraft-0.1.0.zip` 与 `SHA256SUMS`。同输入双次构建比较、归档逐文件verify、最终独立安装smoke及Host受测运行文件一致性结果集中记录于 `.minecraft/releases/release-verification.json`。包内不记自身ZIP哈希，以免产生自引用；最终摘要以归档外校验和为准。

所有场景结束后通过管理器向官方服发送正常stop，服务端保存玩家和三个维度世界后退出；管理器及Java均已退出，隔离回环端口关闭。最终阶段8回归与服务清理摘要位于 `.minecraft/phase12/evidence/final-cleanup.json`。测试世界及证据保留在忽略目录，不随候选包分发。

## 交付边界

默认连接、行动、模型、自动化和所有行动权限继续关闭。26.3保留显式实验门禁；Microsoft认证未开放。仅已安装的 `signal-lamp` 蓝图可建造和运行，不接收任意路径、脚本或蓝图正文。容器检查不转移物品；农作物收获不自动回滚或跨会话重放。普通旧会话/不确定步骤仍拒绝自动恢复，只有显式恢复的建造蓝图经过摘要、计划、权限、维度、危险及现场核对后可继续。

任意地形导航、复杂机器/供料生产链、任意容器转移、熔炼/酿造、完整生存脱险及长期资源稳定性均不在本轮已验证范围。历史外部目标服务器仅有连接、单次登录、spawn、health及基础observe记录，不能套用隔离世界的行动结果。

当前产物是 `0.1.0` 本地可安装候选包，自有代码采用 MIT 许可。manifest作者/仓库URL仍为显式占位地址，真实作者与仓库信息仍待项目所有者提供。阶段12没有远程上传或公开发行操作。
