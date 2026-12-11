# Minecraft 原生兼容性与能力门禁

原生依赖核对日期：2026-12-04；能力范围更新：2026-12-11。目标为Java Edition；不把Bedrock版本号或旧客户端兼容入口当作原生支持。

## 当前原生实现

本项目已经集成 **Java 26.3 / 网络协议 777 / DataVersion 5023** 的原生数据及运行库补丁，正式 worker 可以使用 `version="26.3"` 连接目标服务器。没有把 26.3 alias 为 26.1，也没有只修改白名单或直接修改 `node_modules`。

| 实际本地包 | 固定基线 / 补丁 |
| --- | --- |
| minecraft-data `3.119.0-maicraft.26.3.1` | wrapper `1cdd2d17afbb3f03d97767611a22edb2c1ee6ff6`；完整数据 PR 1345/1348，基线 `d94e06a1067d6b3c33fe6a70ccd91f60d3e5ff4d`；另应用 PR 1353/1354 单提交 |
| minecraft-protocol `1.68.0-maicraft.26.3.1` | PR 1553，`3473413d32ee09af55aa77579000391be3bb9753` |
| mineflayer `4.39.0-maicraft.26.3.1` | PR 4206，`ad4af12611fd55309bb387b2b416212bffb0eddf`；另应用 PR 4245 动画修复单提交 |
| prismarine-chunk `1.41.0-maicraft.26.3.1` | PR 347，`a96fd7050163b5ae3cbce240deab453a03cd3bc2` |
| prismarine-physics `1.11.1-maicraft.26.3.1` | PR 145，`b928638645a56a110a51da1f2080c6455b27984a` |
| mineflayer-pathfinder `2.4.5` | npm发布 `ca35a00ec18e7d3095280ffe2dc194e7c81b55eb`；显式开启行动才加载 |

完整来源、归档 SHA-256、原许可和再生成方式见 [`worker/vendor/README.md`](../worker/vendor/README.md) 与 [`sources.json`](../worker/vendor/sources.json)。本地包不是上游正式发布版，不能将本项目补丁版版本号与 npm gitHead 混用。要求 Node.js >=22；验收版本见 [验收报告](acceptance-2026-12-04.md)。

补丁覆盖 packet ID/字段、entityDelta 新编码、携带坐标/旋转的 teleport confirm、punch/动画、player_info action 位与 listed bool、属性映射、区块光照 mask 字节数组及 physics 构造。另有 `chunk-light-nibbles.patch` 修复光照数组的 LE uint32 / 低 nibble 在前读写；真实 Vanilla 海晶灯 15、相邻 14、天光 15 已复核。数据包含真实 26.3 方块、物品、实体、配方、碰撞等；保留 1.21.1/26.1/26.3 的 dataPaths 闭包，业务层只开放下述精确版本。

`file:vendor/...` + root overrides + `install-links=true` 保证所有消费者使用同一份原生 data/protocol/chunk/physics。`check:native` 会实际核对消费者解析结果，不能只检查顶层版本。

## 版本及能力门禁

- 仅允许 Java release；其他 edition/release 由配置入口拒绝。
- `1.21.1` 保留已验收的桥接能力。
- `26.3` 必须显式 `experimental=true`，使用真实协议 777；未开启实验模式时返回 `unsupported_minecraft_version`。
- 其他版本（包括数据包保留的 26.1）不作为产品支持版本，不静默回退。
- Microsoft 产品入口支持 Xbox 设备码直连、宿主管理员提示和凭据缓存；须保持 `proxy_url` 与服务器密码登录环境变量为空。[独立真实账号诊断](acceptance-microsoft-2026-12-11.md)与[正式插件真实账号验收](acceptance-microsoft-product-2026-12-11.md)均使用启用正版校验的本地协议服，后者通过正式产品入口验收缓存复连；这两份报告均不替代官方 Vanilla 兼容性矩阵。产品配置和设备交互见 [配置](configuration.md#microsoft-登录)。
- 默认开放health、版本化有界observe、公共聊天、取消和停止。阶段4–8新增受限导航、交互、挖放、库存、合成、非玩家攻击及交付；须显式开启 `actions_enabled` 与各类别权限。仅开启行动时加载物理步进/Pathfinder。工具范围与限制见 [阶段4–8合同](phase4-8.md)；阶段9–12新增已安装 `signal-lamp` 蓝图、有限信号循环及监控/补种，须具备对应行动权限，蓝图建造/循环另需开启自动化，见 [阶段9–12合同](phase9-12.md)。

`experimental=true` 是启用已补齐原生实现的显式开关，不是任意版本绕过。完整游戏能力仍按下表逐项验收。

## 独立官方数据核对

从 Mojang 官方 26.3 server JAR 生成独立报告，而不是用同一错误 schema 的双端往返作为唯一证据：

- 版本描述：[26.3.json](https://piston-meta.mojang.com/v1/packages/1b9e8c024b5f63994b6fe842d1adec0ea25bc264/26.3.json)。
- [server.jar](https://piston-data.mojang.com/v1/objects/33680f5f2ac32864d6d7cf5e56a705fdb3e05f4c/server.jar)，下载后 SHA-1 核对 `33680f5f2ac32864d6d7cf5e56a705fdb3e05f4c`，大小 62,294,556 字节。
- 官方 `version.json`：26.3 / 协议 777 / world_version 5023 / Java 25。
- 使用 Java 25 执行 `-DbundlerMainClass=net.minecraft.data.Main -jar server.jar --reports --output generated`；这是数据生成，不启动游戏服务器或代替用户接受 EULA。JAR、报告及解包缓存不进入项目。

在准备完成的数据目录缓存中执行 `node <data_dir>/MaiCraft/runtime-cache/<源码哈希>/worker/scripts/verify-official-reports.mjs <generated/reports目录>` 可复核；此前官方报告实测通过：

| 项目 | 核对结果 |
| --- | --- |
| packet | 各 state/direction 的现代包数量一致；106 个可按名称对应的包 ID 一致 |
| 26.3 新包 | configuration post_effects `0x0a`；play add_transient_block `0x25`、post_effects `0x53`、swing_animation `0x7b`；serverbound punch `0x2e`、spectator_action `0x3f` |
| 注册表 | 1286 方块、1658 物品、161 实体、128 粒子、40 效果、40 属性的数量与每项 protocol ID 一致 |
| 方块状态 | 35,723 个状态的各方块 min/max/default state ID 一致 |

`check:native` 另外核对所有连接状态 codec、entityDelta linear/stepped、teleport_confirm、player_info 固定字节向量、区块/字节数组光照读写及 physics 构造。固定向量按 wire layout 手工构造，不是待测 encoder 生成，也不冒充实服抓包。上述证据不等于完整 Vanilla 行为已通过。

## 外部目标服务器试连记录（2026-12-04）

外部目标服务器的地址、端口、账号和服务器状态信息已从项目文档移除。所有连接经 HTTP CONNECT 代理；无直连回退。

### 原生 26.3 正式链路：已接通

使用本项目实际 Python `WorkerSupervisor` + 构建后的 TypeScript worker，`version="26.3"`、`experimental=true`、`max_restarts=0`，限时验证：

1. worker IPC ready，认证状态 waiting。
2. 收到服务端系统登录提示后，提交一次 `/login`；密码只来自进程环境，不写配置、IPC 或日志，不自动注册。
3. 服务端返回 `Logged in successfully!`，authentication 变为 authenticated；Mineflayer 触发 `spawn`，维度 `overworld`，Python online=True。
4. health 返回 `connected=true`、`version="26.3"`、`protocol_version=777`、`authenticated=true`、能力 `chat_action/observe`。
5. 基础 observe 返回 `connected=true`、health=20、food=20、主世界位置；保持在线 5 秒后主动 shutdown，worker code=0，online=False。

最初原生试连已经 spawn，但因认证成功文案未被识别而超时；据实际系统消息补上精确成功文案后，上述正式链路通过。没有将 spawn 单独当作认证成功。每轮只提交一次密码，没有自动重试认证。

未发送公共聊天、移动或修改世界；验收窗口未收到玩家公共聊天，因此实服聊天收发不记为通过。验证结束已关闭连接，未留下常驻 bot。

### 早期旧协议诊断：未接通（历史）

在原生实现之前曾显式测试兼容入口：1.21.1（协议 767）提交登录后收到 `Connecting to game server...`，随后后端拒绝 `multiplayer.disconnect.incompatible`；26.1（协议 775）提交登录后 45 秒无认证结果或 spawn。两者都未进入游戏世界。这些失败不是当前原生实现的结果，也不作为支持旧客户端的证据。

## 能力验收矩阵

| 能力 | 本地协议服 1.21.1 / 26.3 | 官方 Vanilla 26.3 隔离实例 | 外部目标服务器（地址已移除） |
| --- | --- | --- | --- |
| 握手、offline 登录、ready/spawn | 两版本真实 Mineflayer 客户端通过 | 协议 777、spawn、81 个区块通过 | 原生协议 777 通过 |
| 服务端密码认证及 online 门禁 | 单次登录、玩家伪造提示、超时、错误密码、脱敏通过 | 离线实例不要求密码；Host gateway 在出生后上线 | 实际提示 → 单次登录 → authenticated + spawn 通过 |
| HTTP CONNECT | 成功、403 拒绝且不直连通过 | loopback 游戏连接；正版诊断的外部认证经代理 | HTTP CONNECT 代理通过 |
| health、基础自身 observe | 两版本通过 | 出生、生命、位置及服务端坐标核验通过 | 在线、健康/饥饿、位置和维度通过 |
| 阶段3版本化状态快照 / 完整 observe | 两版本状态变化、静默、schema负向、延迟kick与会话清理通过 | 正式 Supervisor + worker 状态/事件验收10/10；附近实体、玩家库存、3×3×3方块摘要通过 | 未验收新增快照合同 |
| 公共聊天收发 | 两版本中英文通过 | 中文/URL 聊天及真实 Host 双向回执通过 | 未发送公共聊天，验收窗口无玩家消息，未验收 |
| 死亡/重生、kicked/end | 两版本协议事件通过 | 自动重生 health=20；踢出后重连通过 | 未触发死亡/踢出；主动关闭正常 |
| worker 崩溃/有界重启/停止 | Python 真实子进程闭环通过 | 真实 Host 强杀/踢出恢复、预算耗尽及停服回收通过 | 零重启，主动停止正常 |
| 区块/光照/实体/方块实体 | 固定向量、结构及官方数据核对通过 | 光照 15/14/15、实体及告示牌 NBT 通过 | 连接期间未见解析错误；完整世界观察未验收 |
| Microsoft / 加密认证 | 正式产品入口通过 Xbox 设备码、真实 Java 身份、正版 session 校验、双端加密、服务端证书资料、出生和 Host 缓存复连；本地 loopback 26.3 协议服，非官方 Vanilla | 历史独立正版代理、加密登录及 spawn 诊断通过；本轮产品入口未重跑 Vanilla | 未实测 Microsoft |
| 移动、Pathfinder、库存、挖放/战斗 | 阶段4–8已实现行动开关、请求schema与双版本回归；默认关闭 | 历史独立探针通过；本轮正式产品结果见 [阶段8报告](acceptance-phase8-2026-12-08.md) | 禁用，未实测 |
| Planner / Replyer | 双版本真实worker + SDK确定性边界回归通过 | 真实MaiBot1.4.9 Runner + Host配置模型：Planner reply→独立Replyer→26.3聊天回执通过 | 未连接模型对话或行动 |
| 红石、生电、自动化 | 红石幂等操作、监控阈值、作物预检/补种及容器取消双版本真实协议验收 | 产品signal-lamp blueprint、有限信号循环、容器暂停/恢复、漏斗收集、作物补种和真实worker重启核对；见 [阶段12报告](acceptance-phase12-2026-12-08.md) | 禁用，未实测 |

历史官方Vanilla离线矩阵12/12属于2026-12-04独立探针，详见 [原验收报告](acceptance-2026-12-04.md)。阶段4–8正式产品与真实配置模型结果单列于 [本轮报告](acceptance-phase8-2026-12-08.md)。目标服低风险结果不外推为完整行为通过；产品开关与权限保持独立。

2026-12-07阶段3另以正式 Supervisor + worker 完成官方服状态/事件验收 **10/10**，没有开放产品动作或重跑外部目标服；结果与复现见 [阶段3验收报告](acceptance-2026-12-07.md)。

## 运行状态与凭据

阶段9–12新增工具与恢复边界以 [交付合同](phase9-12.md) 为准；本地候选包不改变26.3实验门禁，也不扩大外部目标服验收范围。

`transport_ready`、`minecraft_spawned`、authentication 与 gateway readiness 分开记录。只有 IPC ready + spawn + 认证完成/无需认证同时满足才上线；断线、踢出、协议错误、死亡/重生和进程退出撤销相应状态。

配置只保存 `login_password_env` 名称；worker 从环境读密码，并对输出帧/诊断脱敏。只识别确切系统提示，不响应玩家聊天、不暴露任意命令。认证失败/超时和代理错误不可自动重试。Microsoft 产品入口仅支持直连，授权提示经严格 IPC 字段校验后只显示在管理员日志中，不发布到公开事件队列或模型上下文。产品凭据缓存默认位于宿主数据目录，可复用授权；退出账号前先停止连接，再移除对应缓存。token、私密设备凭据和密钥不进入 IPC、聊天或普通配置。先前独立诊断仅使用内存缓存，两种生命周期不混同。
