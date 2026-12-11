# Microsoft 直连真实账号验收（2026-12-11）

本轮通过 Xbox 设备码完成用户交互授权，取得真实 Minecraft Java 会话，并在启用正版校验的本地 26.3 协议服中完成加密连接和出生。认证请求全程直连，未配置代理；凭据仅保留在验收进程内存中。

本轮运行的是使用项目固定依赖的独立诊断客户端，未经过产品 Python Supervisor 和 worker 入口。该次独立诊断时，产品仍在联网前拒绝 `auth = "microsoft"`，尚未接入设备码交互和凭据生命周期。之后产品入口已补齐相应实现；本文保留该次独立诊断的原始范围，不将其结果视为产品链路验收。当前入口和操作方式见 [Microsoft 登录配置](configuration.md#microsoft-登录)。

## 环境与范围

| 项目 | 本轮实际范围 |
| --- | --- |
| 时间 | 2026-12-11，中午完成用户授权与连接 |
| Node.js | 22.17.0 |
| Minecraft | Java 26.3，协议 777 |
| 客户端 | 项目固定的 minecraft-protocol / Mineflayer 原生补丁依赖，prismarine-auth 3.1.1 |
| 授权方式 | Live 流程、Xbox 设备码；用户在 Microsoft 官方设备登录页完成真实账号授权 |
| 认证网络 | Microsoft、Xbox、Minecraft services 及 Mojang session 服务直连 |
| 游戏连接 | loopback 本地协议服，`online-mode=true`、`enforceSecureProfile=true` |
| 凭据 | 内存缓存；未写入磁盘、IPC、项目文档或游戏聊天 |

本地协议服与客户端使用同一套协议依赖，因此本轮结果用于确认真实账号认证、官方 session 校验及加密连接，不作为新的官方 Vanilla 兼容性证明。历史官方 Vanilla 代理诊断保留在 [2026-12-04 验收报告](acceptance-2026-12-04.md#正版加密登录诊断通过)。

## 实测结果

| 验收项 | 结果与依据 |
| --- | --- |
| Microsoft 设备授权 | 通过：取得设备码，用户完成授权后流程自动继续 |
| Xbox 认证链 | 通过：Live → Xbox user / device / title → XSTS → Minecraft services |
| Java 会话 | 通过：`minecraft_java_session_ready` 中 profile 和内存 access token 均存在 |
| 账号与证书 | 通过：取得真实 Java profile 与客户端证书密钥；未输出账号标识、token 或密钥 |
| Mojang session join / hasJoined | 通过：客户端提交真实 session join；服务端正版校验后携带官方 profile 进入 `playerJoin`，未替换官方响应或使用离线身份 |
| 双端加密 | 通过：客户端与服务端均执行 `setEncryption`，后续游戏数据正常解析 |
| 出生与观察 | 通过：Mineflayer 触发 `spawn`，版本为 26.3；实体位置存在且 x 为有限值，生命与饥饿值均为有限数值 |
| 退出 | 验收进程退出码为 0；本地协议服与客户端均在该进程内运行，进程退出后内存凭据释放 |

最终输出中的 Java profile、双端加密、服务端正版校验、出生、位置及生命/饥饿观察字段实际均为 `true`。没有把仅收到设备码或仅触发 `spawn` 当作认证通过。

## 该次独立诊断未覆盖的项目

- 本轮没有启动官方 Vanilla 服务器，也没有连接外部目标服务器。
- 已确认客户端获得证书，但未单独记录服务端对 26.3 `chat_session_update` 的证书验证状态，不能将证书存在等同于安全聊天完整验收。
- 观察检查确认了字段可用，未对坐标、生命和饥饿数值逐项断言。
- 本轮未验证第二次连接、磁盘凭据缓存、跨进程续期或账号切换。
- 该次诊断未经过产品入口；当时尚缺的设备码提示交互、认证等待窗口、真实 profile 身份传播、凭据生命周期和失败处理已在后续产品实现中接入，产品验收证据另行记录。当前能力边界见 [未完成事项](open-items.md)。

设备码、认证凭据与账号信息不随验收记录分发。临时诊断脚本已移除；该次独立诊断没有修改当时的产品认证门禁。
