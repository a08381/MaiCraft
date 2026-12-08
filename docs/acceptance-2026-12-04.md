# 阶段 0–2 隔离验收报告（2026-12-04）

本文项目标识和复现命令已按当前命名统一；原始运行证据保留在独立验收归档，结果与日期不变。

本报告记录阶段0–2的历史验收；2026-12-07完成的阶段3状态/事件实现与验证见 [阶段3验收报告](acceptance-2026-12-07.md)。

## 结论与范围

阶段 0–2（含 0.5）的实现及本机隔离基线验收已完成：真实 MaiBot Runner、官方 Vanilla 26.3 离线能力矩阵、用户交互正版加密登录诊断和进程回收均已验证。不是仅以自建协议服往返作为原生兼容性证据。

必须区分三个环境：

- **隔离 MaiBot + 官方 Vanilla**：本报告的宿主、聊天、故障注入及完整基础游戏矩阵。
- **外部目标服务器（地址已移除）**：正式 Python Supervisor + worker 已通过原生连接、单次密码登录、spawn、health 和基础 observe；未对该服务器执行公共聊天、移动或世界改动，不能将隔离服矩阵等同于该服务器全能力认证。
- **产品开放能力**：仍仅 health、基础 observe、公共聊天、取消和停止。26.3 仍需 `experimental=true`，禁用产品物理步进与 Pathfinder；Microsoft 仍在产品联网前拒绝。独立诊断成功不代表已实现产品认证代理和凭据生命周期。阶段 3–12 未实现。

## 固定环境

| 项目 | 实际环境 |
| --- | --- |
| MaiBot | 1.4.9，`8bcdd666dc6e490b41cadf0dd31532882bdea623` |
| maibot-plugin-sdk | 2.23.0；调查基线 `f9984673d7e6061832e9306cf0e0daaf375f0f91` |
| Python / Node | 隔离 Python 3.12.16 / Node 22.17.0 |
| Java / Minecraft | Java 25.0.4；官方 Java 26.3，协议 777，DataVersion 5023 |
| 官方 server.jar | SHA-1 `33680f5f2ac32864d6d7cf5e56a705fdb3e05f4c` |
| Host / 离线服 / 正版服 | 隔离 Host / 离线服 / 正版服端口（具体值不随项目文档分发） |
| 隔离 Bot | `MaiCraft-Acceptance` |
| 游戏账号 / stream | 离线 `HostAdapter`、见证客户端 `HostWitness`；`acceptance-local` |

隔离根目录由验收执行者指定，通过脚本的 `-Root` 参数传入。Host 源码、独立 `.venv`、workspace、服务器 JAR/世界、日志和临时正版工具均在隔离根目录或系统临时目录，不随产品分发。Host 源码未改。官方插件 catalog 不接受 junction，故安装的是项目运行时的实际副本。禁用全部 LLM 供应商/模型、遥测、渲染下载、MCP 和长期记忆；验收期间没有模型请求。本机游戏服使用 loopback。

## 真实宿主验收

| 验收项 | 结果与证据 |
| --- | --- |
| manifest / 入口 / 配置加载 | 官方 adapter 分流加载 `maicraft.minecraft-adapter`，SDK 注入配置与上下文；不是直接调用入口替代 Runner |
| 双向聊天 | Minecraft → `ctx.gateway.route_message` → Host stream → 独立公开 SDK Command 探针 → `ctx.send.text` → 正式出站 gateway → Minecraft，收到 `MAICRAFT_ACK initial` |
| worker 强杀恢复 | 原进程回收后顺序创建新进程；收到 `MAICRAFT_ACK after_crash` |
| 踢出重连 | `max_restarts=1` 时原进程回收并重连，且收到 `MAICRAFT_ACK after_kick`；再次踢出后预算耗尽，worker 数为 0 |
| 官方插件禁用 / 启用 | POST 官方 toggle：禁用 `runtime_status=inactive`，worker 为 0；重新启用 `success`，恰好 1 个 worker，收到 `MAICRAFT_ACK after_reload` |
| 连接配置禁用 / 启用 | 禁用后 worker 为 0；启用后恰好 1 个 worker，收到 `MAICRAFT_ACK after_config_enable` |
| 不支持版本热更新 | 官方原始 TOML 保存 26.2 后，日志 `unsupported_minecraft_version`，worker 为 0；恢复 26.3 后恰好 1 个 worker，收到 `MAICRAFT_ACK after_raw_restore` |
| 不兼容 manifest | Host 99.0.0 fixture 在入口执行前被拒绝，明确报告 Host 1.4.9 低于最低版本；未执行 `INCOMPATIBLE_ENTRY_MUST_NOT_EXECUTE` |
| 错误入口 | 独立 fixture 报 `MAICRAFT_ACCEPTANCE_INTENTIONAL_ENTRY_FAILURE`，正常插件和 Host 仍运行 |
| 缺少 Node / LLM 配置 | Runner PATH 无 Node 时记录 `[WinError 2]` 并保持 gateway 离线，有限次数后停止；Host 仍运行、无未捕获退出；LLM 配置始终为空 |
| 官方服正常停止 | 正常保存世界并退出；断线后预算内重试被拒绝，最终 worker 为 0，gateway 离线 |
| 最终宿主停止 | 两个 Runner 均 `returncode=0 reason=host_stop`；宿主和两个游戏服全部停止 |

离线时官方 adapter-status 返回 `allowed=true, reason=adapter_unavailable`。`allowed` 不是在线标志，不可据此将离线误判为 ready。

伴随探针仅在 `minecraft` / `acceptance-local` 对 `MAICRAFT_ACCEPT <token>` 做确定性回执；不调用 LLM、不修改 Host 私有运行链路。该基线中 `ON_MESSAGE` 的相关入站调用被注释，因此没有将该候选事件当作已运行验证的公开 Hook。Planner/Replyer 和其他动态 Hook 仍属后续阶段。

### 宿主结构化保存的已确认差异

固定 MaiBot 的 `src/webui/utils/toml_utils.py:81–87` 在递归合并时对每个 `key == "version"` 执行 `continue`，包括 `connection.version`。结构化 PUT 响应可返回 26.2，但磁盘仍为 26.3，Runner 因配置未变化不触发更新。实测 worker 进程保持不变。

本次不修改 Host，也不改产品字段名。更新 `connection.version` 请使用官方**原始 TOML**编辑入口（`PUT /api/webui/plugins/config/{plugin_id}/raw`）；保存后读取配置确认实际落盘值。通过此入口已经完成版本门禁与恢复验收。

## 官方 Vanilla 26.3 离线矩阵：12/12

独立新建世界，使用项目固定 vendor 库的真实 Mineflayer 客户端。诊断客户端显式启用 physics / Pathfinder；产品 worker 门禁未放开。涉及世界变化的动作只在此隔离世界执行。

| 场景 | 结果 |
| --- | --- |
| 握手、出生、区块 | 协议 777；81 个已加载区块；跨区块海晶灯更新可读 |
| 方块光照 / 天光 | 海晶灯 block light 15、相邻 14、sky light 15 |
| 中文 / URL 聊天 | 客户端收到同一中文与 URL 正文，服务端日志对应 |
| 实体 / 方块实体 | 实体位置与告示牌 front/back text NBT 可读 |
| 库存 / 箱子窗口 | 5 颗钻石取出 2，关闭重开剩 3，服务端 NBT 同为 3 |
| 挖掘 / 放置 | 挖掘及 dirt 放置成功，物品数 4 → 3，服务端方块确认 |
| 移动 / 碰撞 / 跳跃 / 台阶 | 墙边 x=4.7 与服务端一致；跳跃峰值 y=65.2522；半砖峰值 y=64.5 |
| Pathfinder | 实际 physics 绕障抵达，服务端坐标一致；`setGoal(null)` 后 600ms 内位移 <1 格；搜索终态 timeout，约 206ms |
| 战斗 | 猪生命 10 → 9，由服务端实体数据确认 |
| 最小红石 / 漏斗 | 拉杆 powered、灯 lit；漏斗将 3 个物品送入箱子，重开与服务端数据一致 |
| 死亡 / 重生 | 死亡后自动出生，health=20，服务端坐标一致 |
| 踢出 / 重连 | 被踢后重新建立客户端并出生，服务端位置确认 |

最终 `errors=[]`。首轮 11 项中光照与战斗断言未通过（后者日志已返回生命值 `9.0f`），保留该轮 9/11 的失败记录；最终完整 12 项重跑全部通过。最小红石通过不是完整生电 blueprint 或阶段 9 自动化能力的完成证明。

## 正版加密登录诊断：通过

用户交互设备登录后，独立诊断客户端在官方 `online-mode=true`、`enforce-secure-profile=true` 服务器出生：

1. Live → Xbox user/device/title/XSTS → Minecraft services，通过 Undici 全局代理。
2. 获得 Java session，收到服务器加密请求。
3. session join 通过独立 HTTPS agent；服务器 `hasJoined` 通过 Java HTTP 代理桥。
4. `encryption_requested=true`、`encryption_enabled=true`、`spawned=true`。服务器日志也确认正版账号登录。

token/cache 只存于诊断进程内存，未保存凭据；库输出脱敏，证据仅记录域名/阶段。没有修改官方服务器 JAR、TLS 验证或认证响应。诊断进程已退出。产品 Microsoft 门禁保持不变，不因一次诊断自动开放。

## 本轮修复与回归

- Host 依赖与产品 `jsonschema` 约束统一为 `>=4.26.0,<5`。
- prismarine-chunk 的 raw light 数组使用正确 LE uint32 / 低 nibble 在前的布局，修复 sea_lantern 15 被解码为 1；补丁、SHA-256、重建流程及双版本 4096 nibble 固定向量检查已保存。
- worker 在 Mineflayer `end` 后发送 disconnected 并退出，使 Python Supervisor 能实际重连，而非等待常驻 stdin。
- `PluginSection` 接纳官方开关保留字段 `enabled`，修复重新加载时的 `extra_forbidden`。

最终回归：

```text
npm --prefix worker test                     10/10
uv run --offline pytest -q                    7/7
npm --prefix worker run typecheck             通过
npm --prefix worker run check:protocol        通过
Python compileall                            通过
```

原生依赖检查包含共享实例、所有 state codec、独立固定字节向量、区块、光照 nibble 和 physics 构造。另已通过官方 106 个可对应 packet ID、6 类 registry 以及 35,723 个方块状态范围对照。clean `npm ci` + build + check:native 通过；首次安装曾 EBUSY，重跑成功，不以失败尝试计通过。

## 复现入口与证据

项目内常规回归命令见 [README](../README.md)。已创建的隔离环境可使用；将 `MAICRAFT_ACCEPTANCE_ROOT` 设为该环境的根目录：

```powershell
$root = $env:MAICRAFT_ACCEPTANCE_ROOT
.\scripts\acceptance\run.ps1 -Action Status -Root $root
# 宿主停止时 Prepare 同步正式运行时副本，Start / Stop 使用官方 CLI。
.\scripts\acceptance\run.ps1 -Action Prepare -Root $root
.\scripts\acceptance\run.ps1 -Action Start -Root $root
.\scripts\acceptance\run.ps1 -Action Stop -Root $root
```

离线矩阵入口为 `worker/scripts/acceptance-vanilla.mjs server|probe <root>`。启动时需在进程环境设置 `MAICRAFT_JAVA`、`MAICRAFT_SERVER_JAR`；只用于已同意 EULA 的隔离测试世界。额外 JVM 参数可由执行者通过 Java 标准的 `JAVA_TOOL_OPTIONS` 提供。`probe` 必须在隔离服就绪后运行，会修改该测试世界。正版诊断脚本及代理依赖保留在隔离根目录 `online-tools/`，不属于产品认证实现。

原始证据位于隔离根目录的 `evidence/`，未将游戏 JAR、世界或宿主日志复制到项目：

| 文件 | 内容 |
| --- | --- |
| `host-requirements.txt` | 隔离 Host 依赖冻结 |
| `host-first-runtime.log`、`host-negative-runtime.log`、`host-final-runtime.log` | 真实宿主加载、错误隔离、门禁、停止日志 |
| `host-chat-probes.jsonl` | 包括首次失败和修复后成功的所有聊天回执 |
| `host-lifecycle-results.json` | 踢出重连与预算耗尽 |
| `host-lifecycle-finish.json` | 官方插件禁用 / 重新启用最终通过 |
| `host-config-results.json` | 结构化保存缺陷、原始 TOML 门禁及恢复 |
| `host-negative-installed.json`、`host-missing-node-status.json` | 负向 fixture 与缺 Node 的离线状态 |
| `host-server-stop.json` | 停服后 worker 为 0、gateway 离线 |
| `vanilla-results-first-run.json`、`vanilla-results.json` | 首轮失败与最终 12/12，含服务端侧断言 |
| `vanilla-light-probe.json` | 光照修复前 raw 数据诊断 |
| `vanilla-online-results.json` | 正版代理 / 加密 / spawn 阶段证据，不含 token |
| `vanilla-offline-runtime.log`、`vanilla-online-runtime.log` | 官方服运行与正常停服日志 |
| `final-cleanup.json` | 最终进程和端口回收结果 |

20:08 最终检查：隔离验收进程 **0**、worker **0**，隔离服务端口均无监听；隔离插件 `connection.enabled=false`。项目普通回归随后完成，未重启宿主或游戏服。

补充证据：隔离根的 `vanilla-offline/server.log` 与 `vanilla-online/server.log` 记录正常保存世界；后者也记录 `sessionserver.mojang.com` 经代理的服务端认证请求。`vanilla-online/server.properties` 确认 `online-mode=true`、`enforce-secure-profile=true`；`evidence/host-final-runtime.log` 记录两个 Runner 的正常退出。Pathfinder 取消项依据探针 600ms 内位移 <1 格的断言，不扩写为长期完全静止。

## 2026-12-05 收尾复核

- 已将昨日仍写“待验收”的 TODO、README、宿主契约与兼容矩阵同步为实际结果；区分隔离官方服、目标服和产品开放能力。
- 今日重新执行：Node **10/10**、Python **7/7**（13.14s），原生依赖检查、TypeScript typecheck、协议生成一致性与 Python 编译检查全部通过。
- 用户提供的项目根 `config.toml` 通过实际 `MinecraftConfig` 校验：`connection.enabled=false`、`version="26.3"`、`experimental=false`、`automation.enabled=false`；`plugin.enabled` 使用模型默认值 true。未改动或自动启用该配置。
- 回归后再次检查：验收 / worker 进程 **0**，隔离服务端口均无监听。今日未重启隔离宿主 / Vanilla，也未重新运行交互正版登录；12/12 和正版诊断是昨日已保存的验收结果。
