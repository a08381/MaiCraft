# MaiCraft / 麦的世界

MaiCraft（麦的世界）是面向 MaiBot 1.4.9 / maibot-plugin-sdk 2.23.0 的 Python 适配器插件，通过受控 Node.js Mineflayer worker 接入 Minecraft 公共聊天。

插件 ID 为 `maicraft.minecraft-adapter`，worker 启动配置使用 `MAICRAFT_WORKER_CONFIG`；项目与已安装实例的标识已统一，见 [标识迁移与验收](docs/acceptance-2026-12-08.md)。

## 当前范围

阶段 0–12 已形成首版本地工程链路：宿主契约、版本门禁、生命周期、状态/事件、本地危险控制、受限 SDK 行动工具、checkpoint 任务、独立 Planner / Replyer，以及小型红石 blueprint、有界自动化、恢复诊断和候选包构建。普通行动范围见 [阶段4–8合同](docs/phase4-8.md)，新增工具和边界见 [阶段9–12合同](docs/phase9-12.md)。默认连接、行动、模型和自动化均禁用，加载插件不会连接 Minecraft。

阶段9–12的验收结果与候选包见 [本轮报告](docs/acceptance-phase12-2026-12-08.md)。本地包为 `0.1.0` 候选版；当前许可为 MIT，尚未公开发布。[构建、安装与回滚](docs/release.md)。

**已实现原生 Java 26.3（协议 777 / DataVersion 5023）的实验适配**：使用固定来源的本地 data、protocol、Mineflayer、chunk、physics 补丁，不将 26.3 伪装为 26.1，不修改 `node_modules`。详见 [补丁来源与重建](worker/vendor/README.md)。1.21.1 保留回归支持；26.3 必须显式设置 `experimental=true`。只有 `actions_enabled=true` 才加载行动所需的物理步进与 Pathfinder。

2026-12-08，阶段4–8实现完成本地回归，并通过真实 MaiBot1.4.9 Runner → Host配置 Planner / Replyer → 官方 Vanilla26.3聊天回执。逐项行动结果、验收范围与本地证据见 [阶段8验收报告](docs/acceptance-phase8-2026-12-08.md)。

2026-12-04，**阶段 0–2 的实现及隔离基线验收已完成**：真实 MaiBot 1.4.9 Runner 双向聊天、生命周期与故障恢复通过；官方 Vanilla 26.3 离线矩阵 **12/12**，独立正版代理 / 加密登录 / spawn 诊断通过；全部验收进程已停止。见 [验收报告与证据](docs/acceptance-2026-12-04.md)。

2026-12-07，**阶段3实现与本地验收完成**：Node **12/12**、Python **14/14**，正式 Supervisor + worker 的官方 Vanilla 26.3 状态/事件验收 **10/10**，含位置、生命、实体、库存、方块、聊天、死亡重生及会话重置；验收服务已正常停止。见 [阶段3验收报告](docs/acceptance-2026-12-07.md)。

正式 Python Supervisor + worker 也曾在一个外部目标服务器上通过代理完成 offline 单次登录、spawn、health 和基础 observe。该服务器未发送公共聊天、移动或修改世界，不能把隔离服矩阵视为该服务器全能力认证。[分环境能力矩阵](docs/minecraft-compatibility.md)。

## 环境

- Python >=3.12（目标 MaiBot 1.4.9）；建议使用 uv 创建隔离环境。
- 仅连接启用时需要 Node.js >=22 与 npm；源码与锁文件位于 `worker/`，依赖安装与构建全部在 Runner 的插件数据目录完成。
- Worker stdout 为 JSON Lines IPC，stderr 为诊断日志。

## 开发与验证

```powershell
$env:UV_PROJECT_ENVIRONMENT = "<仓库外的虚拟环境目录>"
uv sync --python 3.12
py -B scripts/dev/run_worker_tests.py
uv run --frozen --offline -B -m pytest -q -p no:cacheprovider
```

`run_worker_tests.py` 将 `worker/` 和 `protocol/` 复制到系统临时目录，再按锁文件安装依赖，执行完整 Node loopback、原生向量及协议测试，退出时回收临时副本。Python 集成测试同样使用独立数据目录准备 worker。不要在源码目录运行 `npm ci`、`npm test` 或 `npm run build`：MaiBot 市场会扫描目录中的所有符号链接，连 `node_modules` 也不会忽略。插件仓库必须始终保持零构建产物、零符号链接，不放实际 `config.toml`。

Python 虚拟环境、测试临时目录和 `ctx.paths.data_dir` 也须位于插件仓库之外；POSIX 的 `.venv` 通常包含符号链接，因此不应放进插件目录。上例禁用字节码和 pytest 缓存，避免验证流程写入源码树。

保留 `worker/package-lock.json`、`worker/.npmrc`、worker 源码、`protocol/` 和 `worker/vendor/`。`worker/.npmrc` 的 `install-links=true` 使本地 vendor 包按包安装，确保 overrides 对所有消费者生效；它不授权在源码目录构建。

本地测试只监听 `127.0.0.1`，不需要 MaiBot 或外部游戏服务器，不替代真实 Host/Vanilla 验收。官方 26.3 数据报告可另行核对：

```powershell
node "<data_dir>/MaiCraft/runtime-cache/<源码哈希>/worker/scripts/verify-official-reports.mjs" "<官方 datagen reports 目录>"
```

报告来源与已核对数量见 [兼容性文档](docs/minecraft-compatibility.md#独立官方数据核对)。官方游戏 JAR、报告及世界存档不随项目分发。

## 安装到 MaiBot

1. 通过 MaiBot 插件市场安装或更新插件，让官方 Runner 发现 `_manifest.json` 与 `plugin.py`。此插件是 `adapter`；须使用接纳 adapter 的分流，兼容范围固定为 Host 1.4.9 / SDK 2.23.0。
2. Runner 使用 Python >=3.12、SDK 2.23.0 和 `jsonschema>=4.26.0,<5`。默认 `connection.enabled=false` 时，不探测 Node/npm、不安装依赖、不构建 worker；没有 Node.js 也可安全加载和卸载。配置由 Runner 管理，仓库只提供 `config.example.toml`。
3. 启用连接时，设置 `connection.enabled=true`，保留显式开关 `[worker] auto_build=true`，并确保 Node.js >=22 与 npm 位于 Runner PATH。插件把 worker、protocol、锁文件、`.npmrc` 与 vendor 同步到 `ctx.paths.data_dir/MaiCraft/runtime-cache/<源码哈希>/`，用锁文件和全部输入内容的哈希复用已完成缓存。在该独立数据目录中以固定参数、`shell=False` 执行 `npm ci` 和 build，再从数据目录启动 `worker/dist/index.js`。缺少 node/npm 或构建失败会清晰记录失败原因；插件源码目录不会生成依赖或构建产物。
4. 更新源码、锁文件或 vendor 后，新的哈希会触发独立缓存构建；未变更时复用缓存。`worker.auto_build=false` 只允许运行已预置且与当前输入哈希完全匹配的完成缓存，缓存缺失时明确报错。插件市场升级只需替换源码；Runner 管理的配置和数据目录继续保留。
5. 连接时填写精确版本、offline 账号和唯一 `stream_id`。默认 26.3 / `experimental=false` 仍在联网前拒绝；不会静默换版本。Microsoft 认证目前不开放。完整配置键见 `config.example.toml`，解释见 [宿主契约](docs/host-contract.md)。
6. 更新配置会先停止旧 worker；禁用连接或卸载会限时回收子进程。启用行动须设置 `connection.actions_enabled=true` 和对应 `permissions.allow_*`；启用专用对话须设置 `models.enabled=true` 并配置 Host 的 Planner/Replyer任务。游戏聊天拒绝 `/` 命令，不提供任意 JS 执行。

### 原生 26.3 服务器配置示例

将以下键合入 Runner 管理的配置，按实际服务器填写地址、账号和频道 ID；其余键保留 `config.example.toml` 默认值：

```toml
[connection]
enabled = true
host = "minecraft.example.org"
port = 0 # replace with the server port
username = "MaiCraft"
auth = "offline"
version = "26.3"
experimental = true
stream_id = "minecraft:public"
proxy_url = ""
login_password_env = "MAICRAFT_MC_PASSWORD"
login_timeout_ms = 45000

[worker]
auto_build = true
startup_timeout_ms = 60000
max_restarts = 0
```

`proxy_url` 默认为空；需要 HTTP CONNECT 时填写部署环境的代理 URL。

在**启动 MaiBot Runner 的同一进程环境**设置密码，例如 PowerShell 7：

```powershell
$env:MAICRAFT_MC_PASSWORD = Read-Host "Minecraft 登录密码" -MaskInput
# 随后从此环境启动 MaiBot / Runner
```

配置和 IPC 只传环境变量名，不保存密码。worker 仅在收到确切服务端系统提示后发送一次 `/login`，不会响应玩家伪造提示、自动注册或重试认证失败。CONNECT 失败不直连回退。IPC ready、游戏 spawn、认证完成必须同时满足，才向宿主报告在线。

manifest 作者和仓库 URL 已指向项目 GitHub 地址；项目许可为 MIT，vendor 保留各自原许可，见 `THIRD_PARTY_NOTICES.md`。首个正式 GitHub Release 的 tag 应为 `0.1.0` 或 `v0.1.0`，与 `_manifest.json` 中 `0.1.0` 对齐。打包、安装/升级 smoke 和发布前复核清单见 [release 文档](docs/release.md)。真实 MaiBot 1.4.9 的加载与公开 gateway 双向路由已在隔离实例验收；其他 Host/SDK 版本不在本次兼容范围。

该固定 Host 的结构化配置保存会跳过名为 `version` 的键，包括 `connection.version`。修改 Minecraft 版本请使用官方**原始 TOML**编辑入口，保存后确认实际落盘值；版本门禁及恢复已由此入口验收。不要仅以结构化接口的成功响应判断版本已经改变。

## 验证覆盖

- Python：真实 SDK 合成包入口、配置边界、禁用加载/卸载、双版本 worker/gateway、中英文聊天、取消/deadline、强杀后顺序重启、死亡/重生、认证前保持离线、配置停止及进程回收。
- 阶段3：双版本真实协议服和正式 Supervisor 快照闭环，完整 `observe`、状态变化/静默、旧版本/异常字段拒绝、事件去重/有界队列、旧会话失效与延迟踢出；独立官方 Vanilla 26.3 验收10/10。
- 阶段4–8：行动开关/能力目录、权限与参数拒绝、任务 checkpoint/暂停/取消/不可确认步骤拒绝恢复，本地危险抢占，以及 Planner/Replyer非法输出、超时、提及、去重和节流；真实宿主配置模型回执与正式产品官方服验收见 [本轮报告](docs/acceptance-phase8-2026-12-08.md)。
- Node：双版本真实 Mineflayer 协议闭环、schema 校验、事件归一化、HTTP CONNECT 成功/拒绝、单次登录/玩家伪造提示/超时/错误密码/脱敏、版本与 Microsoft 联网前拒绝、坏帧处理。
- 原生依赖：共享 data 实例、26.3/777/5023 身份、所有连接状态 codec、固定字节向量、区块与字节数组光照；独立官方 packet/registry/block 报告对照。
- 真实 Host：官方 Runner 加载、公开 gateway 双向聊天、插件开关、配置热更新、强杀/踢出恢复与预算耗尽、负向加载和停服回收通过。
- 官方 Vanilla 26.3：离线矩阵 12/12，涵盖区块/光照、聊天、实体/方块实体、库存、挖放、移动碰撞、Pathfinder、战斗、最小红石/漏斗及死亡/重连；独立正版代理与加密登录诊断通过。诊断客户端不等于产品动作已开放。
- 外部目标服务器：仅原生连接、密码登录、spawn、health 与基础自身 observe 通过；未验收公共聊天或世界操作。全部结果及证据见 [验收报告](docs/acceptance-2026-12-04.md)。
