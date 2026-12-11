# MaiCraft / 麦的世界开发计划

2026-12-08：项目技术标识及本地已安装实例已统一采用 MaiCraft；Node **12/12**、Python **14/14** 和真实 Host / Vanilla 26.3 双向聊天复验通过，见 [标识迁移与验收](docs/acceptance-2026-12-08.md)。

> 状态：**阶段0–12已形成有界首版本地交付**。阶段9–12补齐红石组件、已安装blueprint、有限循环、现场核对恢复、诊断统计和本地候选包。交付合同见 [阶段4–8](docs/phase4-8.md) 与 [阶段9–12](docs/phase9-12.md)，最新结果见 [阶段12验收](docs/acceptance-phase12-2026-12-08.md)。当前许可为 MIT；manifest 已填写作者主页和仓库地址，正式发布前仍需核验其可访问性与市场登记。下文原始计划保留为范围和演进记录，不代表任意机器、完整生存或全部工作站已经实现。

> 未关闭的产品能力和正式发布事项集中记录在 [未完成事项与发布边界](docs/open-items.md)。在这些事项完成并重新验收前，本文件作为原始计划与审计记录保留。

2026-12-11：独立 [Microsoft 真实账号验收](docs/acceptance-microsoft-2026-12-11.md) 已通过 Xbox 设备码直连、Java 会话、本地正版协议服校验、双端加密与出生；随后[正式插件入口验收](docs/acceptance-microsoft-product-2026-12-11.md)又完成真实身份、服务端证书资料、精确观察和缓存复连。两份报告的测试边界分别保留。
>
> 初始阶段0–2采用 Python 插件 + TypeScript worker，后续补齐原生26.3（协议777 / DataVersion5023）固定来源补丁、官方报告核对和真实宿主验收。默认连接、行动、模型关闭；26.3仍需 `experimental=true`。显式启用行动才加载物理步进 / Pathfinder，Microsoft入口支持 Xbox 设备码直连登录。原始调查快照保留于下文，最新能力以 [兼容性文档](docs/minecraft-compatibility.md) 为准。
>
> 正式 Python Supervisor + worker 曾在一个外部目标服务器上通过代理完成系统提示后的单次登录、authenticated + spawn、health（777/在线）和基础 observe（主世界、生命/饥饿均 20），随后正常停止。未在该服务器发送公共聊天、移动或修改世界；完整行为矩阵只在独立新建 Vanilla 世界验证，不混同外部目标服务器结果。详见 [外部目标服务器试连记录](docs/minecraft-compatibility.md#外部目标服务器试连记录)。

| 阶段 | 当前交付与验收状态 |
| --- | --- |
| 0 | 宿主/SDK 固定版本契约、manifest、配置/权限/stream 映射与 IPC schema 已完成；真实 Runner 加载与公开 gateway 路由通过。本阶段不调用 LLM/Hook，动态合同留待后续阶段。 |
| 0.5 | 固定 commit/SHA-256 的原生 26.3 补丁、统一依赖与官方 packet/registry/block 核对通过；官方 Vanilla 离线矩阵 12/12、独立正版加密登录诊断通过；保留实验门禁及逐项能力边界。 |
| 1 | 工厂、配置模型、生命周期与 gateway 已完成；真实 Host 加载、官方插件开关、配置热更新，以及不兼容 manifest / 错误入口 / 缺 Node 的负向验收通过。 |
| 2 | 受控 worker、JSONL IPC、health/基础 observe/聊天、取消/deadline、事件归一化与有界重启/停止已完成；真实 Host 双向聊天、强杀恢复、踢出重连及预算耗尽、停服与进程回收通过。 |
| 3 | 版本化有界完整快照、`BotState`、事件总线、去重/会话重置、状态日志与协议入口测试已完成；双版本协议服通过，正式链路官方 Vanilla 26.3 状态/事件验收10/10；全部验收服务已停止。 |
| 4 | 固定优先级危险检测、普通行动抢占、有限停止/上浮/撤退/进食、冷却与危险事件已实现；属于有限本地策略，不保证全部危险自动脱困。 |
| 5 | 聚合观察和有界行动工具、SDK注册、参数/权限/能力门禁、超时/取消/结果摘要已实现；容器转移及熔炼等范围留待扩展。 |
| 6 | 最多32步计划、原子checkpoint、暂停/取消、会话与维度核验已实现；不确定步骤或旧会话明确拒绝自动恢复。 |
| 7 | 公开 `ctx.llm.generate` 的Minecraft专用Planner、严格act/reply/ignore/clarify路由已实现；实际配置模型与真实Runner聊天通过。 |
| 8 | 独立群聊Replyer、提及/去重/节流/固定降级和Minecraft gateway发送已实现；采用插件有界上下文避免双重Host回复。 |
| 9 | 红石观察/幂等操作、signal-lamp蓝图逐块验证、有界循环、容器阈值监控与成熟作物补种；复杂机器和自动生产链留待扩展。 |
| 10 | 任务/有限统计原子持久化、已安装建造蓝图显式现场核对恢复、readiness/内存/监听器诊断与关联脱敏日志。 |
| 11 | 双版本真实协议回归和官方26.3产品场景、实际Host模型链路与资源边界检查；按逐项报告保留已知限制。 |
| 12 | 可复现本地候选ZIP、逐文件校验、干净目录安装、变更记录和回滚文档；未执行公开发布。 |

2026-12-05 收尾复核：`npm --prefix worker test` **10/10**、`uv run --offline pytest -q` **7/7**；原生依赖固定向量/区块/光照检查、TypeScript typecheck、协议生成一致性和 Python 编译检查再次通过。此前官方 106 个包 ID / 6 类注册表 / 35,723 个方块状态范围核对通过。项目根 `config.toml` 通过实际配置模型校验，保持连接禁用；全部隔离宿主、游戏服及 worker 已停止。复现步骤见 [README](README.md)，边界见 [宿主契约](docs/host-contract.md) 与 [版本兼容性矩阵](docs/minecraft-compatibility.md)。

## 1. 项目目标

实现一个 maibot 适配器插件，将 Minecraft 服务器接入 maibot，并以 `Mineflayer` 作为 Minecraft 运行桥。插件需要同时满足以下目标：

1. 通过 Mineflayer 完成登录、聊天、移动、观察世界、交互、战斗、采集、合成、建造和自动化生产。
2. 对必须在瞬间处理的危险情况采用本地反应式控制，不等待 Planner：例如怪物逼近、坠落、着火、岩浆、窒息、溺水、虚空、低生命值和被弹射物攻击。
3. 暴露足够多但经过聚合的高层工具，使 Planner 能完成 Minecraft 中绝大多数行动，以及常见生电/红石自动化行动；避免把每一个 Mineflayer 原始 API 直接暴露给模型。
4. 收到聊天或 maibot 消息后，先交给注入 Minecraft 专用提示词的 Planner，由 Planner 决定：执行行动、直接回复、忽略或请求澄清。
5. 当决策为回复时，使用群聊风格的 `Replyer` 生成简短、自然、符合频道上下文的回复；当决策为行动时，执行工具并按需要汇报结果。
6. 支持断线重连、状态恢复、任务取消、权限控制、可观测日志和可测试的本地运行模式。
7. 目标服务器为 Java Edition 26.3；在上游完整支持尚未确认时，必须经过专门的 26.3 兼容性门禁，不得把只通过握手的实验状态宣称为完整支持。

## 2. 官方实现调查结果与已锁定的边界

本节保留方案阶段对官方仓库和 SDK 实现的调查结果。它取代了“直接在 TypeScript/Node.js 中实现 MaiBot 插件”的初始假设；本次实际采用的发布包、契约修正和运行时待确认项，以 `docs/host-contract.md` 与 `docs/minecraft-compatibility.md` 为准。

### 2.1 Mineflayer 与 Pathfinder

- 官方 `PrismarineJS/mineflayer` 是 JavaScript/Node.js 的高层 Minecraft API；按调查时官方 master `5a252e6d258882b042e60e21c37d552cdf3b3380` 的 package version `4.39.0`，Node.js engines 为 `>=22`，`lib/version.js` 的已测试/最新支持版本止于 26.1。它提供实体和方块观察、物理/移动、战斗/载具、背包、合成、箱子/熔炉/发射器/附魔台、挖掘、建造、方块/物品交互和聊天等能力，但没有 LLM Planner；Planner-facing 工具必须由本项目包装。实施时必须以锁定的 Mineflayer、Node.js 和依赖版本为准，不能继续按旧 README 的 Node.js >=18 约束设计。
- 使用 `mineflayer.createBot({ host, username, auth, port, version, password })` 创建 bot；认证支持 `microsoft` 和 `offline`。Microsoft token 会缓存到 `.minecraft` 或 `profilesFolder`，因此凭据和 token 路径不能进入日志、提示词或任务持久化。
- Bridge 至少监听 `chat`、`kicked`、`error` 和 `spawn` 等官方事件；连接、死亡、重生和断线状态由 worker 规范化后发送给宿主。
- Mineflayer 通过 `bot.loadPlugin(...)` 加载插件。首个移动插件选用官方 `PrismarineJS/mineflayer-pathfinder`：创建 `Movements(bot)`，通过 `bot.pathfinder.setGoal(...)`、`goto(...)`、`stop()` 执行导航；支持 `GoalBlock`、`GoalNear`、`GoalFollow`、`GoalPlaceBlock`、`GoalBreakBlock` 等目标，以及挖掘、放置、门、跳跃、液体和实体避让配置。
- Pathfinder 的关键状态/事件包括 `goto(goal): Promise<void>`、`setGoal(goal | null, dynamic?)`、`stop()`、`isMoving`、`isMining`、`isBuilding`、`goal_reached`、`path_update`、`path_reset` 和 `path_stop`。这些是 worker 内部的实现细节，不能原样暴露给 Planner；应映射成 `navigate` 等稳定工具的状态和结果。

### 2.1.1 26.3 Java 版兼容性结论与 Mineflayer 改造边界

用户要求连接最高 26.3 版本服务器，但“26.3”必须先区分 Java Edition 正式版、Java 版快照/候选版本和 Bedrock `1.26.30`。Mineflayer 面向 Java Edition；Bedrock 服务器不能因为版本号相似就直接接入，若实际服务器是 Bedrock，阶段 0 必须改做协议/网关选型，不能宣称 Mineflayer 原生支持。

调查时锁定的官方状态如下：

- `PrismarineJS/mineflayer@5a252e6d258882b042e60e21c37d552cdf3b3380` 的 package version 为 `4.39.0`，Node.js engines 为 `>=22`；`lib/version.js` 的 `testedVersions` 最新项是 `26.1`，没有 `26.3`。
- `PrismarineJS/node-minecraft-protocol@dacf62ef40cc559429537a303ac246ee9cede175` 的 package version 为 `1.68.0`，Node.js engines 为 `>=22`；`src/version.js` 的 `defaultVersion` 是 `26.1`，`supportedVersions` 最后一项也是 `26.1`。其 `docs/HISTORY.md` 中的 `## 1.26.3` 只是 TypeScript 类型修复历史标题，不是 Java 版 Minecraft 26.3 支持声明。
- Mineflayer loader 会根据 `latestSupportedVersion` 和协议数据拒绝更高版本；关键判断为 `if (versionData['>'](latestSupportedVersion) && (versionData.version !== latestSupportedProtocolVersion))`，拒绝时抛出 `Error(\`Server version '${serverPingVersion}' is not supported. Latest supported version is '${latestSupportedVersion}'.\`)`。因此仅在 `createBot` 配置中填写 `version: "26.3"` 不够，也不能把 `latestSupportedVersion` 强行改成 26.3 来绕过检查。
- `PrismarineJS/minecraft-data@0a9bada15dbbdf34f0d11f2a77b0586df02760f4` 当前 `data/pc` 目录调查到的完整版本目录最高为 `26.1`，存在 `data/pc/26.1/version.json`（协议版本 `775`），没有完整的 `data/pc/26.3`。即使协议版本映射或 RC 条目先出现，也不等于方块、实体、物品、配方、窗口、碰撞、粒子和交互数据已完整可用。
- `PrismarineJS/mineflayer-pathfinder@0eb15c14c441df8a93501430ff42c2130cc11ec9` 的 package version 为 `2.4.5`，其适配仍依赖 Mineflayer、`minecraft-data`、`prismarine-*` 数据和物理实现；单独升级 Pathfinder 不能补齐 26.3 协议或游戏数据。

**结论：需要额外兼容性工作，不是简单的配置修改。** 在官方 Mineflayer、`node-minecraft-protocol` 和 `minecraft-data` 都发布完整 26.3 支持前，当前版本不能把 26.3 作为已支持版本，也不能自动回退到 26.1；错误解析协议可能导致登录失败、状态损坏、背包/方块误判甚至危险动作。

实施策略按以下优先级锁定：

1. **上游版本优先**：阶段 0/0.5 先锁定 Java/Bedrock、正式版/快照、服务器精确版本和测试服务器；查询 Mineflayer、`node-minecraft-protocol`、`minecraft-data`、Pathfinder 的正式发布版本和 commit。若上游已完整支持 26.3，直接使用兼容的发布包并锁定 Node.js `>=22`、package lock 和 commit，不维护本地协议分叉。
2. **必须提前支持时建立隔离适配分支**：不得直接修改 `node_modules`，不得只改 Mineflayer 版本白名单或 `latestSupportedVersion`。应维护明确的 fork/patch 包，补齐协议版本与 packet schema、注册表和 `minecraft-data` 的完整 26.3 数据，再逐项核对 Mineflayer 的 block/entity/item/recipe/window/physics/interaction 插件以及 Pathfinder 的碰撞、移动、挖掘和放置逻辑；所有补丁记录来源、差异和移除条件。
3. **能力门禁与降级**：在完整验证前，worker 启动时必须拒绝 26.3，或仅在明确配置的实验模式下开放低风险只读/聊天能力；实验模式禁用采掘、放置、背包修改、战斗、路径规划和红石自动化。不能把缺少数据的能力伪装成支持，也不能静默降级到 26.1。
4. **真实服务器矩阵验收**：至少验证握手/登录、加密认证、spawn、聊天、位置和移动、实体/方块观察、库存/窗口、挖掘、放置、战斗、Pathfinder 导航、死亡/重生、区块加载、断线重连，以及红石/生电所需的交互。协议通过不代表高层能力通过；每项能力要记录支持、禁用或已知差异。

该兼容性门禁必须先于普通工具开发；未通过时，Planner 工具目录不能暴露依赖未验证 26.3 数据的高风险工具。

### 2.2 MaiBot 宿主和插件 SDK

- 官方 `Mai-with-u/MaiBot` 是 Python 宿主，不是 Node.js 插件宿主；官方 `Mai-with-u/maibot-plugin-sdk` 也是 Python SDK，要求 Python >=3.10、Pydantic >=2、msgpack >=1。因此最终架构必须是“Python MaiBot 插件 + Node.js Mineflayer worker”，不能依赖同进程加载 Mineflayer。
- SDK 插件入口是 `create_plugin()` 工厂，返回 `MaiBotPlugin` 子类；生命周期至少实现 `on_load()`、`on_unload()` 和 `on_config_update(scope, config_data, version)`。插件声明 `config_model`，由 Runner 负责默认值、校验并生成 `config.toml`。
- 插件使用 `PluginContext` 的能力代理：`ctx.gateway`、`ctx.send`、`ctx.llm`、`ctx.config`、`ctx.message`、`ctx.chat`、`ctx.tool`、`ctx.api`、`ctx.db`、`ctx.paths` 和 `ctx.logger`。原始 RPC 只允许 `cap.call`、`host.route_message`、`host.update_message_gateway_state`；实现不得绕过能力代理调用未经开放的 Host RPC。
- `ctx.paths.data_dir` 用于持久化插件数据，`ctx.paths.runtime_dir` 用于临时运行文件，日志走 `ctx.logger`。配置应在插件入口边界一次完成校验，内部模块只接收已类型化配置。
- `@MessageGateway` 提供接入 Minecraft 的具体边界：声明 `route_type=duplex`、平台/协议/账号/作用域；`on_load`/`on_unload` 更新 gateway readiness；入站使用 `ctx.gateway.route_message(...)`，出站实现 `send_to_platform(message, route, metadata, **kwargs)`。Minecraft 公共聊天应映射为稳定的 MaiBot stream，服务端、玩家、维度和消息 ID 放入 route metadata 或 unified message 的 `additional_data`。
- unified message 的消息归一化边界包含 `message_segments`、`plain_text`、`stream_id`、`is_group_message`、`is_private_message`、`message_base_info`、`raw_message` 和 `additional_data`。不得把 Mineflayer 原始对象直接传入 Planner。
- SDK 组件协议使用大写类型；`Tool` 支持结构化 `ToolParameterInfo`/JSON Schema、平台和群聊范围，并通过 `plugin.invoke_tool` 调用。`EventType` 包含 `ON_MESSAGE`、`ON_PLAN`、`POST_LLM` 等；SDK 2.0 已移除 `WorkflowStep`，应使用 `HookHandler`。
- SDK 有独立的 `LLMProviderBase` 扩展，但本项目不为了调用宿主现有 Planner/Replyer 而重复实现 Provider。优先使用 `ctx.llm` 及当前 MaiBot 的规划/回复能力；若当前宿主没有单独的 Planner/Replyer 插件 API，则使用已确认的事件/Hook/Tool 边界，并把调用边界写入 `docs/host-contract.md`，不私自再接一套 LLM。
- 官方插件文档要求插件目录位于 MaiBot 实例的 `plugins/` 下或通过插件市场安装；`_manifest.json` 声明宿主/SDK 兼容范围。README 必须声明依赖、权限和支持的 MaiBot 版本；兼容性检查失败时不能靠 `force_plugin_compatibility` 作为生产方案。

#### 当前版本实现核对（调查 commit）

以下结论直接按 `Mai-with-u/MaiBot@8bcdd666dc6e490b41cadf0dd31532882bdea623` 与 `Mai-with-u/maibot-plugin-sdk@f9984673d7e6061832e9306cf0e0daaf375f0f91` 核对；目标部署版本改变后，阶段 0 必须重新核对并记录差异：

- 当前 manifest 协议为 `manifest_version: 2`。`_manifest.json` 需要包含插件 ID、版本、描述、作者、许可证、URL、`host_application` 版本范围、`sdk` 版本范围、依赖、能力和 i18n 等字段；官方适配器示例另声明 `plugin_type: "adapter"`。`PluginLoader` 要求插件目录同时存在 `_manifest.json` 与 `plugin.py`，发现后优先导入并调用 `create_plugin()`，并检查 SDK 插件是否覆盖 `on_load()`、`on_unload()`、`on_config_update(scope, config_data, version)`。
- `PluginLoader` 支持 `plugin_type_filter` 的 `not_adapter`、`trusted_or_adapter` 等分流；因此 Minecraft 是外部消息网关时，必须在阶段 0 确认目标 Runner 是否需要 `plugin_type: "adapter"`，否则可能被默认插件过滤器跳过。`force_plugin_compatibility` 只能作为诊断开关，不能作为发布兼容方案。
- 官方 SDK 样例使用继承 `PluginConfigBase` 的配置类、插件类的 `config_model = ...`、上述三个异步生命周期方法，以及文件末尾的 `def create_plugin() -> MaiBotPlugin 子类` 工厂；工具使用 `@Tool(...)` 声明，而不是在插件内手写注册表。首版必须按该入口组织目录，不能假定 Node worker 本身能被 MaiBot Runner 加载。
- `@MessageGateway` 的当前实现把 `route_type` 规范化为 `send`、`receive` 或 `duplex`，并允许声明 platform、protocol、account_id、scope；Minecraft 网关应优先声明 `route_type="duplex"`。入站调用 `ctx.gateway.route_message(gateway_name, message, route_metadata=..., external_message_id=..., dedupe_key=...)`，连接状态调用 `ctx.gateway.update_state(gateway_name, ready=..., platform=..., account_id=..., scope=..., metadata=...)`。出站 `send_to_platform(message, route, metadata, **kwargs)` 的回调参数和 unified message 字段必须在目标 SDK commit 上做运行时验收，不能只凭装饰器元数据推断。
- `@Tool` 会生成 `plugin.invoke_tool` 组件声明，支持 `ToolParameterInfo` 或对象级 JSON Schema、平台/聊天范围和允许会话；阶段 5 必须沿用该调用入口。SDK 2.0 已将 `WorkflowStep` 移除并要求使用 `HookHandler`，不能复制旧版工作流示例。
- `LLMCapability` 公开 `ctx.llm.generate(...)` 和 `ctx.llm.generate_with_tools(...)`，参数可使用 `task_name` 与 `model_name`；调用宿主任务时必须显式传 `task_name`，不能把 `planner`/`replyer` 当作模型名。项目不注册第二个 LLM Provider，也不把 Anthropic/其他模型客户端塞进 Node worker。
- 当前 MaiBot 的 `src/agent/planner.py` 是实验性的外接 ACP Planner：`PlannerDecisions` 只登记/校验工具决策并返回“accepted, NOT executed”，真正工具仍由原聊天运行时执行。因此不能把 `src.agent.planner` 当作第三方插件契约；阶段 0 必须确认目标 Host 是否提供稳定的 Planner hook/任务 API，或只通过 `ctx.llm` 和公开 Tool/Hook 组合接入。
- 当前 `src/chat/replyer/replyer_manager.py`、`src/maisaka/builtin_tool/reply.py` 属于宿主内部实现；内部 `get_replyer(...)` 和 `generate_reply_with_context(...)` 涉及群聊上下文、引用、分段、附件、Hook、节流和去重，插件不得直接 import `src.chat.*` 或复制这条私有链路。阶段 0 必须确认公开的回复能力/发送能力；若只能使用 `ctx.llm`，生成正文后仍须通过公开 Host/Minecraft gateway 发送，而不是让 Replyer 直接操作 worker。
- `EventType` 的 `ON_MESSAGE`、`ON_PLAN`、`POST_LLM` 和 SDK 2.0 的 `HookHandler` 可作为候选接入点，但当前 payload、拦截语义、执行顺序和目标 Host 是否开放这些事件，必须写入 `docs/host-contract.md` 并用最小插件验收。
- SDK 开发指南还明确：`EventHandler` 可监听 `ON_MESSAGE_PRE_PROCESS`、`ON_MESSAGE`、`ON_PLAN`、`POST_LLM` 等事件；拦截处理器可返回 `{"blocked": true}`。`HookHandler` 订阅已经注册的命名 Hook，并由 Host 校验 `BLOCKING`/`OBSERVE`、顺序、超时和 `action="abort" | "continue"` 语义。本项目的候选 Hook 包括 `maisaka.planner.before_request`、`maisaka.planner.after_response`、`maisaka.replyer.before_request`、`maisaka.replyer.after_response` 和 `send_service.before_send`；目标 Host 的动态 Hook 清单、payload、执行顺序和 `allow_abort` 必须在运行时核实，不能只因 SDK 有名称就假定可用。
- SDK 当前 `@Tool` 推荐返回可序列化字典，使用 `success` 与 `content`/`message` 表达结果；成功结果可在 Host 支持时使用 `stop_after_execution: true` 结束当前 Planner 批次。`ctx.tool.get_definitions()` 可读取 Host 当前工具定义，但 Minecraft 工具仍应由本插件的 `@Tool` 声明并受本插件权限边界控制。
- `ctx.llm.generate_with_tools(...)` 的任务路由必须显式区分 `task_name` 与具体模型：`task_name="planner"`/`"replyer"` 表示 Host 的任务配置，`model_name` 表示具体模型；若指定任务，可把 `model` 作为该任务下的具体模型，不能同时传入互相不同的 `model` 和 `model_name`。阶段 0 必须验证目标 Host 是否存在并允许使用这些任务名。
- SDK 2.16.0+ 还提供 `ctx.maisaka.reply.generate(...)`，只返回长文生成结果，不自动发送或写入聊天历史；若目标 Host 没有可直接调用的公开 Replyer，阶段 8 可评估此能力并随后通过公开 `ctx.send`/Minecraft gateway 发送，但不得把它误当成私有 `ReplyerManager` 的替代品。该能力需要对应 Host/SDK 版本和 manifest capability。
- SDK 开发指南确认第三方插件本身运行在独立 Runner 子进程中，Host 与 Runner 使用 MsgPack-RPC over TCP/Unix Socket 通信；插件不得 import `src.*`，也不建议再使用 `multiprocessing`。因此 Node worker 是 Python 插件 Runner 的受控子进程，优先使用 asyncio 子进程/标准 IPC，而不是把 Mineflayer 塞回 Python 进程或再建立一个 Host Runner。

### 2.3 锁定后的总体架构

```text
Python MaiBot Plugin                         Node.js Mineflayer Worker
┌────────────────────────────┐       ┌──────────────────────────────┐
│ create_plugin / lifecycle  │       │ mineflayer.createBot          │
│ MessageGateway             │◄─────►│ mineflayer-pathfinder         │
│ Planner/Replyer integration│ IPC   │ state snapshots + chat events │
│ Tool registry/executor     │       │ low-latency reactive control  │
│ permissions/tasks/storage  │       │ bounded Minecraft actions      │
└────────────────────────────┘       └──────────────────────────────┘
             │                                  │
             ▼                                  ▼
        MaiBot streams                       Minecraft server
```

- Python 插件拥有 MaiBot 生命周期、消息网关、Planner/Replyer 接入、工具注册、权限、任务编排、持久化和日志；Node worker 拥有 Mineflayer、pathfinder、规范化快照和低延迟反应式生存动作。
- Python 插件包的根目录必须符合当前 Runner 的发现约定：同时提供 `_manifest.json` 与 `plugin.py`；`plugin.py` 导出 `create_plugin()`，再由该入口加载 `plugin/` 内部模块。若阶段 0 核实目标 Runner 支持包目录中的自定义入口，才采用其他布局；不能让 `_manifest.json` 指向只存在于 Node worker 的入口。
- 由于 Python 宿主不能在同进程加载 Node Mineflayer，worker 默认使用子进程。首版采用本地 JSON Lines over stdin/stdout 或等价本地 IPC；不得将 worker 端变成第二个 LLM 客户端。
- 初始目录改为：`plugin/`（Python MaiBot 插件）、`worker/`（TypeScript/Node.js Mineflayer）、`protocol/`（版本化 IPC schema）、`tests/`、`docs/` 和插件根目录 `_manifest.json`。原方案中的 `adapter/`、`state/`、`reactive/`、`tools/`、`planner/`、`replyer/`、`tasks/`、`config/` 按职责分别落在 `plugin/` 或 `worker/`，不再假设统一的 `src/`。

### 2.4 IPC 合同（阶段 0 必须先固定）

Python 插件与 Node worker 之间定义版本化 envelope，不传输 Mineflayer 对象或凭据：

- 请求：`{ version, kind: "request", request_id, action, payload, deadline_ms, task_id?, cancellation_id? }`。
- 响应：`{ version, kind: "response", request_id, ok, result?, error?: { code, message, retryable } }`。
- 事件：`{ version, kind: "event", event, sequence, timestamp, payload }`；至少包括 `ready`、`spawn`、`chat`、`state_changed`、`danger`、`task_progress`、`death`、`kicked`、`error` 和 `disconnected`。
- 控制动作至少包括 `health`、`observe`、`navigate`、`interact`、`mine`、`place`、`inventory_action`、`craft_process`、`combat`、`collect_and_deliver`、`build_structure`、`redstone_*` 和 `automation_*`；具体字段必须在 `protocol/` 中用 JSON Schema 或等价类型固定。
- worker 启动后先发送 `ready`，Python 插件只有在 ready 后才把 gateway 标记为可用；请求必须有 request ID、超时、取消和顺序/并发规则；stdout 只输出协议消息，诊断日志走 stderr 并由 Python 统一收集。
- Python 插件退出时先发送停止/断开请求，等待有限时间后关闭 worker；worker 崩溃、协议解析错误或版本不兼容时，插件把 gateway 标记不可用、冻结可恢复任务并按配置重启，不自动新开高风险动作。

### 2.5 调查来源

- Mineflayer：<https://github.com/PrismarineJS/mineflayer>
- Pathfinder：<https://github.com/PrismarineJS/mineflayer-pathfinder>
- Minecraft protocol：<https://github.com/PrismarineJS/node-minecraft-protocol>
- Minecraft data：<https://github.com/PrismarineJS/minecraft-data>
- MaiBot：<https://github.com/Mai-with-u/MaiBot>
- MaiBot Plugin SDK：<https://github.com/Mai-with-u/maibot-plugin-sdk>
- MaiBot 插件 FAQ：<https://github.com/Mai-with-u/docs/blob/main/zh/faq/plugins.md>

第一阶段仍需要把这些已验证的边界与目标 MaiBot 版本对齐，确认具体 SDK commit/version、`ctx.llm` 中可用的方法、Planner/Replyer 的实际接入点、目标 Minecraft 版本、认证方式、测试服务器和是否允许 Node 运行时。

## 3. 总体架构

```text
maibot 消息/生命周期
          │
          ▼
┌──────────────────────────────┐
│ Maibot Minecraft Adapter      │
│                              │
│  消息路由与会话上下文         │
│       │                      │
│       ├── Minecraft Planner ──┼── 行动决策 ──► Tool Executor
│       │                      │                    │
│       └── Replyer             │                    ▼
│              │               │              Mineflayer Bridge
│              ▼               │                    │
│          群聊回复             │                    ▼
│                         Reactive Controller
│                         （高优先级本地反应）
└───────────────────────────────────────────────┘
                                      │
                                      ▼
                             Minecraft Server
```

### 3.1 模块职责

最终目录按 Python 宿主插件和 Node worker 分开；具体文件名在阶段 0 的宿主契约确认后锁定：

- `_manifest.json`：MaiBot/SDK 兼容范围、插件元数据和所需权限。
- `plugin/__init__.py`：`create_plugin()` 入口、MaiBot 生命周期和组件注册。
- `plugin/gateway.py`：`@MessageGateway`、Minecraft stream 路由、消息归一化和出站发送。
- `plugin/host.py`：worker 子进程生命周期、JSON Lines/IPC 读写、request ID、超时、取消和重启边界。
- `plugin/state.py`：从 worker 事件构建 `BotState`、任务摘要和危险摘要；不保存 Mineflayer 原始对象。
- `plugin/tools/`：MaiBot `@Tool` 定义、JSON Schema、权限、领域锁、任务编排和结果摘要。
- `plugin/planner.py`：Minecraft 专用 Planner 输入、`act/reply/ignore/clarify` 决策 schema 和宿主 LLM 调用边界。
- `plugin/replyer.py`：群聊风格回复、频道发送、去重、节流和降级文本；不直接调用 worker。
- `plugin/tasks/`：可恢复任务、checkpoint、取消和重连后的恢复判断。
- `plugin/config.py`：Pydantic 配置模型；在 SDK 配置入口一次校验，内部只接收类型化配置。
- `worker/src/index.ts`：Node worker 入口、Mineflayer bot 创建、插件加载和协议主循环。
- `worker/src/state.ts`：Mineflayer 事件/采样到精简快照的转换。
- `worker/src/reactive/`：不经过 Planner 的低延迟威胁评估、优先级仲裁和有限安全动作。
- `worker/src/actions/`：对 Mineflayer/pathfinder 的受限动作实现，不提供任意 JavaScript 执行。
- `protocol/`：Python/TypeScript 共用的版本化 envelope、请求/响应/事件和工具 payload schema。
- `tests/`：Python 逻辑测试、Node worker 测试、协议兼容性测试、隔离服务器集成测试和端到端验收。
- `docs/`：宿主契约、配置、权限、协议、工具、blueprint、运行和故障排查文档。

### 3.2 核心数据流

1. Mineflayer 事件和定时采样进入 `state`，转换为稳定的内部事件和快照，不把原始对象直接传给 Planner。
2. 反应式控制器订阅高优先级危险事件；确认需要立即处理时，暂停或取消可抢占的普通任务，并直接调用受限的安全动作。
3. maibot 收到消息后，消息路由器判断频道、发送者、是否提及 bot、当前任务和冷却状态，形成 Planner 输入。
4. Planner 只输出严格的结构化决策：`act`、`reply`、`ignore` 或 `clarify`，并在 `act` 中给出一个或多个工具调用目标。
5. Tool Executor 校验工具输入、检查权限和当前状态，执行聚合工具；工具结果以摘要形式回到 Planner，避免把大段世界数据塞入上下文。
6. 若决策为 `reply`，将频道上下文和必要的行动结果交给 `Replyer`；Replyer 只负责语言表达，不直接调用 Mineflayer。
7. 所有行动、反应式中断、Planner 决策和对外回复写入结构化日志，供调试和回放使用。

## 4. 工具设计

工具采用“领域聚合 + 明确操作枚举”的方式。每个工具都必须定义输入 schema、前置条件、超时、可取消性、是否允许被反应式控制抢占、结果摘要和失败原因。Planner 看见的是稳定的领域工具，不直接看 Mineflayer 对象或任意 JavaScript 执行能力。

### 4.1 观察类工具

1. `observe_self`：返回位置、维度、生命值、饥饿值、盔甲、手持物、状态效果、当前速度、脚下方块和危险标记。
2. `observe_entities`：按范围、类型和敌对性筛选实体，返回距离、生命值、速度、目标关系和威胁等级。
3. `inspect_blocks`：读取指定中心、半径、区域或路径上的方块，支持过滤方块类型，并返回可压缩的结构化摘要。
4. `inspect_inventory`：返回背包、装备栏、快捷栏、容器内容、可用数量和空槽位。
5. `inspect_task`：返回当前任务、步骤、锁、进度、最近错误和可恢复点。
6. `inspect_environment`：返回时间、天气、光照、附近危险方块、可交互方块和已知路径信息。

### 4.2 通用行动工具

1. `navigate`：到坐标、实体、方块、区域或安全点；支持路径策略、距离上限、避险策略、到达条件和取消。
2. `interact`：统一处理打开容器、工作站、门、按钮、拉杆、压力板、床、村民、熔炉、漏斗等交互；参数包括目标、动作、手持物和等待条件。
3. `mine`：按方块类型、区域、数量或路径采掘，自动选择工具、处理掉落物、检测工具耐久和库存空间。
4. `place`：在指定位置或结构计划中放置方块，支持朝向、支撑方块、批量放置、材料检查和失败回滚。
5. `inventory_action`：拾取、丢弃、移动、整理、交换、装备、卸下和选择快捷栏物品。
6. `craft_process`：从配方解析到材料检查、合成、熔炼、切石、附魔和修复；支持一次性数量和流水线步骤。
7. `combat`：锁定目标、接近、攻击、撤退、换装、使用食物/药水、保护村民或停止战斗；不得绕过安全策略直接无限追击。
8. `collect_and_deliver`：收集指定掉落物或容器产物，并送到目标容器、玩家或指定坐标。
9. `build_structure`：根据结构计划执行批量建造，计划中包含坐标、方块、朝向、依赖顺序和验收条件。
10. `chat_action`：发送公开聊天、私聊或频道消息；发送者、频道、频率和内容长度由适配器策略控制。

### 4.3 生电/红石聚合工具

1. `redstone_inspect`：扫描红石线路、输入源、输出端、容器、活塞、投掷器、发射器、漏斗、观察者、比较器和中继器，生成连接关系与当前信号摘要。
2. `redstone_operate`：按目标组件执行开关、脉冲、模式切换、容器装填、漏斗锁定、投掷器发射、活塞循环等动作，并等待指定方块状态。
3. `automation_build`：按照分阶段 blueprint 建造农场或红石装置；每个阶段执行材料检查、放置、局部验证和 checkpoint 保存。
4. `automation_run`：启动、暂停、恢复和停止自动化循环，支持触发条件、周期、产物目标、库存下限、补给点和最大运行时间。
5. `automation_monitor`：监控产量、堵塞、缺料、容器满、线路状态、区块加载和玩家距离，出现可恢复故障时执行修复或通知 Planner。
6. `farm_maintenance`：补充燃料/材料、收集产物、更换工具、修复线路和回到安全位置；所有步骤都返回可恢复 checkpoint。

生电工具不把“任意放置方块直到成功”作为黑箱。每个 blueprint 都必须包含材料清单、坐标系、依赖顺序、危险步骤、验证规则和回滚/暂停点；Planner 负责选择方案和参数，执行器负责逐步落实并验证。

## 5. 高速反应式控制方案

### 5.1 设计原则

- 反应式控制器运行在本地事件循环中，不调用 Planner，不等待网络请求。
- 事件处理按优先级仲裁：生存安全 > 断线/状态恢复 > 当前任务安全停止 > 普通移动和生产任务。
- 反应动作必须是有限、可取消、可恢复的动作，例如停止移动、寻找最近安全方块、后退、跳跃、切换武器、吃食物、脱离岩浆，而不是启动无限任务。
- 普通任务使用可抢占锁；反应式控制器获得锁后，记录被中断任务的 checkpoint，危险解除后再恢复或报告无法恢复。
- 反应式状态和触发原因进入 Planner 上下文，避免 Planner 误以为原任务仍在无条件执行。

### 5.2 反应触发器

首版至少实现：

1. **坠落/高处掉落**：根据位置、速度、脚下方块、可落点和预计伤害判断，优先停止继续前进，寻找安全落点，必要时使用水桶/方块/梯子等配置允许的手段；无法安全处理时撤离并通知。
2. **敌对实体接近**：按敌对类型、距离、视线、数量、生命值和装备计算威胁；选择撤退、封闭路径、切换武器或有限战斗，不等待 Planner 给出第一步动作。
3. **生命值/饥饿值过低**：停止非必要工作，吃食物或撤到安全点；恢复失败时标记任务中断。
4. **着火、岩浆、溺水、窒息、虚空边缘**：立即执行对应脱险动作，设置短暂的动作锁，防止普通任务覆盖安全动作。
5. **弹射物和爆炸危险**：根据实体速度、方向和距离快速侧移/遮挡/撤离。
6. **工具损坏、库存已满、缺少关键材料**：安全停止当前步骤，回收可取物品，进入补给或报告状态。
7. **服务器异常、死亡、传送、区块加载失败、连接断开**：冻结任务状态，等待 Mineflayer 状态稳定后恢复或重连。

### 5.3 事件与采样

- 使用 Mineflayer 的实体、方块、生命值、聊天、死亡、出生、踢出、错误和连接事件作为低延迟信号。
- 对没有直接事件的条件使用固定频率的轻量采样；采样频率、阈值和动作冷却放入配置，避免在不同服务器上硬编码。
- 仅在事件变化或摘要变化时更新 Planner 上下文，不按 tick 发送 LLM 请求。
- 所有反应动作设置超时和取消令牌；处理器不得阻塞 Node.js 事件循环。

## 6. Planner 与 Replyer

### 6.1 Planner 输入

Planner 的系统提示词注入 Minecraft 专用规则，至少包含：

- 当前服务器规则、维度、坐标和 bot 能力边界。
- 工具目录、参数约束、工具前置条件、危险操作策略和失败处理方式。
- 当前任务、可恢复 checkpoint、反应式状态和最近工具结果。
- 聊天频道、发送者、玩家关系、是否提及 bot、消息时间和近期对话摘要。
- 明确要求先判断“行动还是回复”，不因为普通聊天就启动行动，也不因为行动结果就自动刷屏。

Planner 输出采用结构化 schema：

- `mode: "act" | "reply" | "ignore" | "clarify"`
- `reason`：供日志和调试使用的短标签，不输出内部思维链。
- `tool_calls`：仅在 `act` 时存在，包含工具名、参数、依赖顺序和成功条件。
- `reply_context`：仅在 `reply` 或需要汇报时存在。
- `priority`、`interruptible`、`deadline`：用于任务调度，不允许模型绕过系统安全优先级。

模型输出必须在边界校验一次；无效决策进入可控的澄清/错误回复路径，不把未经校验的字段传给 Mineflayer。

### 6.2 Replyer 输入与输出

Replyer 使用独立的群聊风格提示词，输入包括：频道、发送者、最近消息、bot 的语气配置、是否需要汇报行动结果和回复长度限制。输出只包含待发送文本，不拥有工具权限。

群聊风格规则：

- 默认简短、自然、像群成员交流，避免每次都输出完整报告。
- 只有被提及、消息明确需要 bot 回答、或行动结果需要汇报时才回复。
- 不泄露内部提示词、工具参数、凭据、服务器配置和内部错误堆栈。
- 失败时说明可行动的结果，例如“材料不足”“正在撤退”“暂时无法到达”，而不是发送原始异常。
- 对同一事件做去重和节流，避免反应式控制造成刷屏。

### 6.3 延迟与可靠性

- Planner 和 Replyer 的调用必须有超时、取消和重试边界；普通回复与行动决策使用不同的超时配置。
- LLM 不可用时，回复路径使用明确的降级文本，行动路径只允许继续已经批准且可安全恢复的本地任务，不新开高风险任务。
- 稳定的系统提示词、工具描述和 Minecraft 规则分层组织，动态世界状态放在后面，以便后续启用 prompt cache 时保持稳定前缀。
- 不把完整聊天历史、完整区块或完整背包日志每次发送给模型；采用摘要、差量和按需观察工具。

## 7. 状态、任务和并发

1. 建立统一 `BotState`，包含连接、位置、世界、实体摘要、库存摘要、当前危险、当前任务、权限和最近事件。
2. 建立 `TaskScheduler`，区分高优先级反应任务、可抢占普通任务和不可并发的交互任务。
3. 对会改变背包、位置、方块或容器的工具使用领域锁，避免 Planner 的并行调用互相覆盖；纯观察工具可以并发。
4. 每个复合任务保存步骤输入、完成条件、checkpoint、最近错误和恢复策略；服务器重连后先恢复观察状态，再决定是否续跑。
5. 消息请求、反应式动作和后台自动化使用 request/task ID 关联日志，确保可以定位是谁触发了哪次行动。
6. 任务取消优先于新的普通行动；危险事件优先于取消和普通行动。

## 8. 配置与权限

配置分为连接、模型、行为、自动化和安全策略五类：

- 连接：服务器地址、端口、版本、用户名、认证方式、重连策略。
- 模型：Planner/Replyer 模型、超时、最大并发、上下文摘要长度、回复冷却。
- 行为：反应式采样频率、威胁距离、危险阈值、战斗和撤退偏好、是否允许夜间行动。
- 自动化：允许的 blueprint 目录、最大区域、材料下限、运行时长、产物目标和 checkpoint 间隔。
- 权限：允许控制 bot 的用户/频道、可执行的破坏/放置/战斗/红石操作、是否要求高风险操作确认。

密钥和认证信息只从宿主密钥系统或环境变量读取，不写入日志、Planner 上下文、配置示例或持久化任务状态。所有高风险动作在执行器边界再次进行权限判断；Planner 的输出不能提升权限。

## 9. 具体开发流程

以下流程按依赖顺序执行。每一步完成后先运行该步骤的验收项，再进入下一步；未通过时修复当前步骤，不向后堆积功能。

### 阶段 0：确认宿主契约、SDK 版本与运行目标

- **实现方式**：以 `Mai-with-u/MaiBot@8bcdd666dc6e490b41cadf0dd31532882bdea623`、`Mai-with-u/maibot-plugin-sdk@f9984673d7e6061832e9306cf0e0daaf375f0f91` 的 `manifest_version: 2`、`plugin.py`/`create_plugin()`、`MaiBotPlugin`、`PluginContext`、`@MessageGateway`、`@Tool`、`EventHandler`/`HookHandler` 为基线检查目标 MaiBot 版本；确认是否需要 `plugin_type: "adapter"` 以及目标 Runner 的 `plugin_type_filter`；逐项确认 `ctx.llm.generate_with_tools(..., task_name=...)` 的实际可用方法和 Planner/Replyer 接入点，不把实验性的 ACP `src.agent.planner` 或私有 `src.chat.*` Replyer 当作插件 API；确认 Python、Node.js >=22、TypeScript、包管理器、Minecraft 是 Java 26.3 还是其他发行版、认证方式、worker 启动方式和测试服务器。
- **产出**：`docs/host-contract.md`、符合当前 manifest v2 的 `_manifest.json` 草案、依赖清单、配置键清单、MaiBot stream/MessageGateway 映射表、Python↔Node IPC schema 草案；在文档中记录调查 commit 和每个待运行时确认的签名。
- **验收**：能明确插件如何由目录中的 `_manifest.json` + `plugin.py` + `create_plugin()` 加载、如何实现 `on_load()`/`on_unload()`/`on_config_update(...)`、如何声明配置和权限、如何更新 gateway readiness、如何用 `ctx.gateway.route_message()` 收到 unified message、如何实现公开出站发送，以及 Planner/Replyer 的最小调用契约；若目标宿主与调查 commit 有差异，记录确切版本和差异，不猜测 API。

### 阶段 0.5：建立 26.3 兼容性门禁与版本化适配

- **实现方式**：在阶段 0 明确目标是 Java Edition 正式 26.3、快照/候选版本还是 Bedrock；锁定服务器返回的精确版本字符串、协议版本、Mineflayer/`node-minecraft-protocol`/`minecraft-data`/Pathfinder 的 npm 版本和 commit。先检查上游是否提供完整 26.3 的 protocol、registry、block/entity/item/recipe/window/physics/interaction 数据；上游完整支持时使用官方兼容版本并锁定 Node.js `>=22` 与 lockfile。若必须在上游支持前接入，则建立隔离 fork/patch，补齐协议 schema、版本白名单、注册表和数据目录，并对所有受影响的 Mineflayer/Pathfinder 高层插件逐项做差异适配；不得修改 `node_modules`，不得只放宽版本检查，也不得静默回退 26.1。worker 启动时执行版本门禁：完整能力未通过时拒绝启动，或仅按显式实验配置开放只读/聊天，禁用采掘、放置、库存修改、战斗、导航和红石自动化；在门禁通过前不把这些工具注册给 Planner。
- **产出**：`docs/minecraft-compatibility.md`、锁定的版本/commit 矩阵、上游或隔离补丁记录、26.3 能力清单（支持/禁用/已知差异）、worker 版本门禁和实验模式说明。
- **验收**：真实目标服务器完成握手/登录、加密认证、spawn、聊天、移动、区块加载、实体/方块观察、库存/窗口、挖掘、放置、战斗、Pathfinder 导航、死亡/重生、断线重连和红石/生电关键交互测试；每项能力有可重复结果和日志证据。未通过时 gateway 明确不可用或标记实验模式，不能宣称完整 26.3 支持；不得把 Bedrock `1.26.30` 或协议历史 `## 1.26.3` 误判为 Java 26.3。

### 阶段 1：创建 Python 插件骨架、manifest 与配置边界

- **实现方式**：按阶段 0 确认的 Runner 目录约定创建 `_manifest.json`、`plugin.py`、`plugin/`、`protocol/`、`docs/` 和 `worker/` 的最小目录；实现 `create_plugin()`、`config_model`、生命周期和 manifest v2 字段；若 Host 要求适配器类型则声明 `plugin_type: "adapter"`，否则以目标 Runner 的实际规则为准；将连接/行为/权限/自动化配置通过 Pydantic 在 SDK 边界校验一次，使用 `ctx.paths.data_dir`/`runtime_dir`，日志使用 `ctx.logger`；此阶段不启动 Mineflayer。
- **产出**：可由 MaiBot Runner 加载和卸载的 Python 插件、manifest、配置模板、宿主兼容性文档和启动/停止日志。
- **验收**：插件可以被宿主加载并正常停止；SDK/宿主版本不兼容时 manifest 能明确阻止或告警；配置错误在入口返回可读错误；没有 Node worker 或 LLM 配置时不会产生未捕获异常。

### 阶段 2：实现 Node Mineflayer Worker 与 IPC Bridge

- **实现方式**：在 worker 中集中调用 `mineflayer.createBot(...)`，按已通过阶段 0.5 门禁的版本加载 `mineflayer-pathfinder` 和其他插件；实现版本化 JSON Lines/IPC envelope、request ID、响应超时、取消、stdout/stderr 分流和 worker 健康状态；规范化 `spawn`、`chat`、`kicked`、`error`、死亡、重生和断线事件；Python 侧在收到 `ready` 前不宣告 gateway 可用，且只注册已通过目标 Minecraft 版本验证的能力。
- **产出**：`plugin/host.py`、`worker/src/index.ts`、`protocol/` schema、连接状态机、最小聊天收发、断线重启策略。
- **验收**：可连接测试服务器并收到 `ready`/`spawn`/聊天事件、发送一条测试消息；worker 崩溃或协议版本不兼容时 gateway 标记不可用；重启不会重复创建 bot 或泄漏监听器；stdout 不混入诊断日志。

### 阶段 3：实现状态快照与事件归一化

已于2026-12-07完成。实现合同见 [状态协议](docs/state-protocol.md)，逐项结果及复现入口见 [验收报告](docs/acceptance-2026-12-07.md)。使用完整快照加 `changed` 字段列表，不做差量合并；任务与危险尚未执行评估，字段为 `null`。

- **实现方式**：worker 用 Mineflayer 事件和轻量采样生成精简快照，Python 侧构建 `BotState`；明确字段版本、序列号和差量规则，保留 server/player/dimension/position/health/hunger/entities/inventory/task/danger 等 Planner 必需摘要，禁止传递原始 Mineflayer 对象。
- **产出**：`BotState`、事件总线、快照 schema、状态变更日志和协议兼容测试。
- **验收**：移动、受伤、实体接近、聊天、背包变化、方块变化和连接变化都产生稳定内部事件；相同 `sequence`/`event` 不重复入队；旧版本或异常快照在协议入口给出明确错误。

### 阶段 4：实现 Node 侧反应式控制器

2026-12-08已实现本轮限定策略：固定优先级、单普通行动排他锁、抢占、超时/取消及有限反应；原文“优先级队列”和完整逃生策略仍是后续增强，不视为本轮全部覆盖。

- **实现方式**：在 worker 内先实现威胁评估、优先级队列、可抢占锁、动作超时和取消，再逐项加入坠落、敌对实体、火焰/岩浆、低生命值、溺水/窒息、虚空边缘和断线恢复策略；仅调用受限本地 Mineflayer/pathfinder 动作，不调用 Planner，不等待 Python 网络请求；把 danger 事件摘要发送给插件。
- **产出**：`worker/src/reactive/`、危险状态机、反应动作审计事件和阈值配置。
- **验收**：在测试服务器/可重复场景中，危险触发到第一步处理不经过 LLM；普通任务被暂停；危险解除后能恢复或明确报告；同一危险不会反复触发造成抖动。

### 阶段 5：实现 MaiBot Tool 注册与执行器

2026-12-08已实现 `plugin/tools.py` 和共享schema工具目录，实际范围与权限见 [工具合同](docs/phase4-8.md#sdk-工具与受限行动)。使用单文件承载相关逻辑，没有建立空工具目录。

- **实现方式**：使用 SDK `@Tool`/`ToolParameterInfo` 或 JSON Schema 注册观察、移动、交互、采掘、放置、库存、合成、战斗、收集和聊天聚合工具；Python 执行器在入口完成 schema、权限、领域锁、超时、取消和结果摘要，再通过 IPC 调 worker；不暴露任意 Mineflayer API。
- **产出**：`plugin/tools/`、工具目录、平台/群聊作用域、权限映射、工具结果类型和审计日志。
- **验收**：每个工具可脱离 Planner 被脚本或宿主 `plugin.invoke_tool` 调用并返回稳定结果；无效参数、无权限、前置条件不满足、超时和取消都有明确结果；工具无法访问未注册的 Mineflayer API。

### 阶段 6：实现普通行动任务与 checkpoint

2026-12-08已实现 `plugin/tasks.py`，持久化checkpoint并对不确定结果/旧会话拒绝自动重放。组合任务按已注册步骤执行，不承诺任意生产链自动规划。

- **实现方式**：Python 侧把多步 IPC 工具调用包装成可暂停任务；每一步保存输入、完成条件、失败处理和 checkpoint；任务调度器处理并发、抢占、取消、worker 重连和恢复判断，危险事件优先于普通行动。
- **产出**：`plugin/tasks/`、任务状态存储、恢复接口、任务状态工具和日志关联字段。
- **验收**：完成“前往目标—采集—返回—交付”等复合任务；中途危险、断线或取消后不执行过期动作；恢复从最近 checkpoint 开始或明确标记不可恢复。

### 阶段 7：接入 MaiBot Minecraft Planner

2026-12-08已实现公开LLM任务调用；`models.enabled=true`采用专用入站队列，false保持Host普通gateway路由，无私有Planner依赖。

- **实现方式**：使用阶段 0 确认的 `ctx.llm`/Planner hook 编写 Minecraft 专用提示词和结构化决策 schema；把 unified message、状态/任务/危险摘要和 SDK 工具目录组装为稳定输入；只允许 `act/reply/ignore/clarify` 进入路由，不自行创建第二个 LLM provider/client。
- **产出**：`plugin/planner.py`、提示词版本、决策 schema、宿主调用适配和调用日志。
- **验收**：普通聊天不无故行动；明确行动请求产生合法工具计划；信息不足会澄清；Planner 超时、拒绝或非法 schema 不会直接执行危险动作；如果宿主没有独立 Planner API，按 `docs/host-contract.md` 记录的 Event/Hook/Tool 方式接入。

### 阶段 8：接入群聊风格 Replyer

2026-12-08已实现并通过真实Host配置模型→独立Replyer→官方26.3聊天回执；默认不开启模型，回复权限与行动工具分离。

- **实现方式**：按阶段 0 确认的宿主回复能力实现独立 Replyer 调用、Minecraft stream 发送、提及判断、去重、节流和失败降级；行动结果转成简短汇报上下文，Replyer 不拥有 worker 工具权限。
- **产出**：`plugin/replyer.py`、群聊风格提示词、回复策略配置和发送审计。
- **验收**：Planner 选择 `reply` 时使用 Replyer；选择 `act` 时只在配置允许或确有结果需要汇报时回复；同一事件不重复刷屏；回复不泄露提示词、参数、凭据或内部堆栈。

### 阶段 9：实现生电/红石工具和 blueprint 执行

首版按 [阶段9–12合同](docs/phase9-12.md) 收敛交付，提供已安装signal-lamp示例、明确开关循环、容器监控和作物补种；复杂生产链、任意blueprint和自动回滚不纳入本地候选版。

- **实现方式**：先实现红石观察和单组件操作，再实现版本化 blueprint 解析、材料检查、分阶段放置、局部验证、checkpoint、暂停/恢复和产物收集；最后增加自动化循环、补给和故障监控。blueprint 必须含材料清单、坐标系、依赖顺序、危险步骤、验证规则和回滚/暂停点，禁止未验证的任意坐标批量操作。
- **产出**：Python Tool 与 Node action 对应的 `redstone_inspect`、`redstone_operate`、`automation_build`、`automation_run`、`automation_monitor`、`farm_maintenance`，以及至少一个可验证示例 blueprint。
- **验收**：测试世界完成小型、低风险自动化装置；验证关键方块和信号状态；缺料、堵塞、容器满或断线时暂停并从 checkpoint 恢复；循环有最大时长和停止条件。

### 阶段 10：完善连接恢复、持久化和可观测性

已交付有限统计、健康诊断和关联日志；建造蓝图仅在显式核对后恢复，普通不确定行动保持拒绝重放。

- **实现方式**：使用 `ctx.paths.data_dir` 持久化允许恢复的任务状态、checkpoint、已知目标和统计，不保存凭据；记录 plugin/task/request/event ID、延迟、工具耗时、LLM 结果类别、反应原因和 worker stderr；加入健康查询和 gateway readiness 状态。
- **产出**：持久化层、健康检查、日志字段文档、故障排查文档和敏感字段清理规则。
- **验收**：重启/重连后区分可恢复与不可恢复任务；日志可从 MaiBot 消息追踪到 Planner 决策、IPC 请求、工具调用、worker 事件和最终回复；token、密码和服务器敏感配置不出现在日志或状态。

### 阶段 11：测试与真实服务器验收

最新实际命令、场景和性能范围见 [阶段12报告](docs/acceptance-phase12-2026-12-08.md)，不将隔离服结果推断成外部目标服的行为认证。

- **实现方式**：先用真实 Python/Node 实现覆盖威胁评估、状态归一化、IPC schema、任务抢占、权限和 blueprint 校验；再使用隔离服务器验证 Mineflayer 连接、移动、交互、战斗、采集和红石流程；最后进行 MaiBot 消息到行动/回复的端到端测试，避免用 mock 掩盖 Mineflayer 差异。
- **产出**：Python/Node 测试脚本、协议兼容性测试、隔离服务器配置、场景清单、性能基线和已知限制。
- **验收**：关键安全场景、worker 恢复、工具边界、Planner 路由、Replyer 节流和一个生电 blueprint 全部通过；记录 Planner 延迟、worker/reactive 首步延迟、工具成功率和监听器/内存稳定性。

### 阶段 12：文档、打包和发布

本地候选包、校验、干净安装和回滚已交付，见 [发布文档](docs/release.md)。真实作者/仓库信息尚未提供，未执行公开上传；项目许可为 MIT。

- **实现方式**：补齐 MaiBot 安装、`_manifest.json`、Python/Node 依赖、配置、权限、服务器兼容性、启动、更新、故障排查、工具契约和 blueprint 文档；锁定依赖版本，在干净 MaiBot 实例和干净 Node 环境分别安装验证。
- **产出**：README、配置模板、发布包、变更日志和回滚说明。
- **验收**：按文档可在无开发环境状态的干净目录完成安装、配置、worker 启动、连接、聊天、基本行动和安全停止；发布包不含密钥、debug 日志或测试世界数据。

## 10. 验收场景清单

### 基本连接与交互

- 登录、出生、聊天收发、查看自身状态、查看附近实体和方块。
- 走到目标位置、打开容器、取放物品、合成、熔炼、装备和交付。
- 采掘、拾取、放置和简单建造可以完成并返回结果。

### 反应式安全

- 怪物进入威胁距离时立即撤退/战斗，不等待 Planner。
- 从高处坠落时执行本地脱险逻辑或停止并报告。
- 岩浆、着火、溺水、窒息、低血量和虚空边缘场景有可重复结果。
- 危险处理中普通任务被暂停，危险解除后能恢复或安全终止。

### Planner/Replyer 路由

- “你在做什么”之类的群聊消息走 `reply`，回复符合群聊风格。
- “去某处采矿/把物品送来”走 `act`，执行工具并在需要时汇报。
- 信息不足走 `clarify`，无关消息走 `ignore`。
- Planner 超时、无效输出或 LLM 不可用时，不会执行未批准的动作。

### 生电/红石

- 观察一个小型红石线路并返回组件和信号摘要。
- 操作拉杆/按钮/容器/漏斗/活塞等组件并验证状态变化。
- 根据示例 blueprint 建造一个小型装置，缺料或断线时暂停并恢复。
- 启停自动化循环，达到产物、时间或库存条件后自动停止。

## 11. 暂不纳入首版的内容

- 任意 JavaScript/脚本执行工具。
- 不受权限限制的全地图破坏、批量放置或无限战斗。
- 不经验证的任意 blueprint 自动执行。
- 对所有模组、所有 Minecraft 版本和所有服务器插件的同时兼容。
- 让 Planner 参与每个 tick 的生存反应。
- 在没有宿主契约、目标版本和测试服务器的情况下直接开始大规模实现。

## 12. 开始条件

阶段0–12首版本地交付及范围以 [阶段4–8合同](docs/phase4-8.md)、[阶段9–12合同](docs/phase9-12.md) 和 [阶段12报告](docs/acceptance-phase12-2026-12-08.md) 为准。产品 Microsoft 认证已完成正式入口验收，合同列出的扩展与公开发布状态单列。以下原始开始条件作为历史方案保留，不要求对已授权的工作重新确认。

在用户确认本 TODO.md 后，按阶段 0 开始；在阶段 0 完成并确认宿主契约前，不实现具体 Mineflayer 工具，不安装最终依赖，也不连接真实服务器。当前默认方案是 Python MaiBot Plugin + Node.js Mineflayer Worker，worker 默认作为插件 Runner 的受控子进程运行；如阶段 0 的目标 Host/SDK 约束要求调整，必须先更新本 TODO 和 `docs/host-contract.md`。26.3 目标还必须先通过阶段 0.5 的版本门禁；在门禁通过前不得对外宣称支持 Java 26.3、不得静默回退 26.1，也不得让 Planner 使用未验证的高风险工具。

建议的确认内容：

- 是否接受 Python MaiBot Plugin + TypeScript/Node.js Mineflayer Worker 的双进程边界。
- 目标 MaiBot、maibot-plugin-sdk 版本和实际插件目录/Runner 配置；是否需要声明 `plugin_type: "adapter"`。
- 目标服务器是否确实为 Java Edition 正式 26.3（而非快照/候选版本或 Bedrock `1.26.30`）；是否接受先使用上游完整支持，或授权维护隔离 fork/patch；是否提供可用于 26.3 能力矩阵的隔离测试服务器。
- 目标 Minecraft 版本、认证方式、服务器地址配置方式和隔离测试服务器信息。
- 目标 Host 暴露的 Planner/Replyer 接入方式，以及希望使用的模型服务；不能假定 MaiBot 私有 `src.*` 模块是插件 API。
- 首版优先验收的行动、反应式安全场景和生电/红石 blueprint。

