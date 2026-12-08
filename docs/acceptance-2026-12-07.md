# 阶段3验收报告（2026-12-07）

本文项目标识和复现命令已按当前命名统一；原始运行证据保留在独立验收归档，结果与日期不变。

阶段3实现与本地服务端验收完成。最终构建的 Node **12/12**、Python **14/14**、官方 Vanilla 26.3 **10/10** 通过。验收使用正式 Python `WorkerSupervisor` 与产品 worker；没有新增产品行动接口。

## 交付内容

- `worker/src/state.ts`：Mineflayer 事件与250ms补采样，发布有界完整快照和变化字段列表。
- `protocol/bridge.schema.json` / 生成的 TypeScript 类型：独立 `snapshot_version=1`、修订号、采样时间及严格字段合同。
- `plugin/state.py` / `plugin/host.py`：`BotState`、带会话 ID 的事件、有界队列、重复事件丢弃、入站快照校验和状态变更日志。
- `scripts/acceptance/phase3.py`：通过正式 Supervisor/worker 在隔离官方服验证状态与事件；场景操作从测试服控制台执行。
- [状态协议](state-protocol.md)：字段、范围、全量替换、`observe` 字段迁移、队列溢出和会话失效规则。

## 回归结果

| 检查 | 结果 |
| --- | --- |
| `npm --prefix worker test` | 12/12；包含构建、原生依赖身份/共享实例、固定编解码向量、entityDelta、区块/光照及双版本真实协议闭环 |
| `npm --prefix worker run typecheck` | 通过 |
| `npm --prefix worker run check:protocol` | 通过，无生成漂移 |
| `uv run --frozen --offline pytest -q` | 14/14；最终重跑13.65s |

新增双版本场景覆盖移动、生命/饥饿、实体出生/接近/删除、物品增删、方块更新、完整 `observe`、无变化时静默，以及死亡/重生/断线清理。Python 的实际 stdout 子进程测试拒绝旧快照版本、错误字段类型和额外原始对象；验证重复项不二次入队、队列128项上限、同序冲突与新会话重置。

复核发现服务端发 kick 包后、TCP 关闭前，原采样状态仍可能显示在线。现已在 kicked 事件处理时立即清除出生和认证状态，并发布无旧世界数据的离线快照。双版本协议服真实发送 kick 包，延迟600ms关闭 TCP，验证离线快照先于 TCP `end`，后续快照不恢复旧在线状态。

## 官方 Vanilla 26.3：10/10

使用 Java 25.0.4.1、官方26.3服务端，协议777 / DataVersion 5023。服务端 JAR SHA-1 为 `33680f5f2ac32864d6d7cf5e56a705fdb3e05f4c`。服务只绑定回环地址，使用本轮新建的独立测试世界；此前验收世界未启动。

| 场景 | 最终结果 |
| --- | --- |
| 出生与初始快照 | `snapshot_version=1`、在线/认证完成、玩家与版本正确；27个已加载附近方块 |
| 位置变化与完整观察 | 服务端传送到 `(0.5,64,0.5)`；修订增加，正式 `observe` 返回相同位置和版本 |
| 受伤 | 服务端施加3点伤害；快照生命值20→17 |
| 实体出生、接近和移除 | 猪实体距离5→2；移除后不再出现在摘要中 |
| 库存增删 | 槽位36收到4个 stone，空槽35；清除后物品列表为空 |
| 方块变化 | 范围内 gold_block 写入和恢复为空气均反映到快照 |
| 公共聊天事件 | 正式 `chat_action` 提交消息，服务端日志与客户端归一化事件均收到同一正文 |
| 死亡与重生 | 收到 death/respawn，恢复在线与20生命值 |
| 踢出与重连 | 新会话上线，旧 `BotState` 离线且快照清空 |
| 序号与修订合同 | 最终记录57个事件；各会话事件序号、快照修订单调且无重复，首快照列出13个业务字段 |

首轮官方服场景已10/10通过。最终构建复验中，受伤项曾因测试服自然回血导致精确17点生命值的观察窗口不稳定而超时；服务端日志确认伤害命令已执行。验收入口现显式设置 `minecraft:natural_health_regeneration=false`，随后完整重跑10/10通过，没有增加产品重试或延长超时来掩盖失败。

## 复现与证据

按 [状态协议的本地验收入口](state-protocol.md#本地验收入口) 启动独立官方服并运行 `phase3.py`。该脚本设置测试区域、出生点和自然回血规则；只在隔离测试世界使用。

每个验收根目录保留：

| 相对路径 | 内容 |
| --- | --- |
| `evidence/phase3-results.json` | 最终逐项结果、在线转换、worker退出码与停止状态 |
| `evidence/phase3-results-before-health-setup.json` | 自然回血前置条件补齐前的超时记录，保留在最终复验环境 |
| `vanilla-offline/server.log` | 控制台操作、玩家聊天、伤害、死亡、重连及正常保存/停止记录 |
| `vanilla-offline/commands.jsonl` | 本轮隔离场景命令与关联标记 |

最终 worker `exit_code=0`、`worker_stopped=true`；两次启动的官方服管理进程和 Java 进程均已退出，验收端口无监听。JAR、世界与原始运行日志保留于验收执行者指定的隔离目录，不进入产品。

本轮没有重新启动真实 MaiBot Runner，也没有连接外部目标服务器；阶段0–2的历史结果仍以 [原验收报告](acceptance-2026-12-04.md) 为准。阶段4反应式控制、任务执行、Planner/Replyer与行动工具尚未实现，`task`、`danger` 均为 `null`；26.3物理步进、Pathfinder和产品 Microsoft 认证门禁保持生效。
