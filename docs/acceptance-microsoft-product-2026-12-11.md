# Microsoft 正式插件真实账号验收（2026-12-11）

正式 MaiCraft 插件入口已通过真实账号 Xbox 设备码验收。首次连接完成 Microsoft/Xbox 授权、Minecraft Java 会话、服务端正版会话校验和加密握手；卸载并使用相同 Host 数据目录重新加载后，从持久凭据缓存复连，没有再次显示设备码。两轮均通过 `MaiBot` 插件、Python `WorkerSupervisor` 和正式 Node worker 链路。

## 环境与范围

| 项目 | 实际验收范围 |
| --- | --- |
| 日期 | 2026-12-11 |
| 插件入口 | 正式 `plugin.py` / Python 插件 / `WorkerSupervisor` / Node worker |
| 登录方式 | Microsoft Live 与 Xbox 设备码；真实账号在 Microsoft 官方页面完成授权 |
| 网络 | 认证与游戏 session 请求直连；未设置代理，也未传递代理 agent |
| 游戏端 | 本机 loopback 上的 Java 26.3（协议 777）协议测试服，`online-mode=true`、`enforceSecureProfile=true` |
| 复连 | 两次插件生命周期共用 Host 数据目录中的 Microsoft profile 缓存；第二次未提示设备码 |
| 清理 | 验收结束后停止两端并移除专用临时数据目录；不保留账号缓存、设备码或凭据 |

本轮验证的是正式产品入口与真实账号对接，但游戏端是 loopback 协议测试服，不是官方 Vanilla 实例或外部目标服。它证明此处记录的登录、session 校验、加密、26.3 出生及桥接行为，不替代完整官方 Vanilla 能力矩阵。

## 结果

| 验收项 | 结果 |
| --- | --- |
| 首次设备授权 | 通过；管理员提示仅包含官方登录地址、用户设备码和有效期；没有公开到事件队列或聊天 |
| Minecraft Java 会话与身份 | 通过；Worker 使用真实 Java profile，Supervisor 将实际游戏名用于上线 gateway 身份 |
| Mojang session 校验 | 通过；本地 `online-mode=true` 服务端完成 `hasJoined` 校验并接收对应官方 profile |
| 加密与安全资料 | 通过；客户端和服务端均完成加密；服务端收到并接受 26.3 `chat_session_update` 中的公钥资料 |
| 出生与观察 | 通过；版本 26.3，出生坐标 `(8, 64, 8)`，生命和饥饿均为 20；health、observe 与 gateway readiness 均就绪 |
| 产品聊天桥接 | 通过；发送一条专用验收文本，本地测试服确认收到 |
| 持久凭据复用 | 通过；第二次创建新插件/worker 会话，未出现设备码，重新完成正版校验、加密、出生和观察 |
| 清理与退出 | 两轮 worker 均退出码 0；每轮插件停止后无客户端留在测试服；测试服关闭后原监听端口无法重连 |

两轮的核心检查都以断言失败即停止验收；第二轮要求设备码提示数为零，且观测字段、服务端校验、加密、证书资料、真实身份与在线状态均再次通过。验收记录不包含账号标识、用户设备码、访问/刷新 token 或证书密钥。

## 产品边界

Microsoft 登录只支持直连；代理 URL 和服务器密码登录环境变量必须留空。设备授权默认等待 15 分钟，授权失败、超时或取消后不会自动重复设备码流程。凭据默认保存在 MaiBot Host 数据目录的 `microsoft-profiles`；退出账号前先停止连接，再移除相应缓存。配置和用户操作说明见 [Microsoft 登录配置](configuration.md#microsoft-登录)及[用户交互](interaction.md#microsoft-设备授权)。

本报告关闭“产品入口真实 Microsoft 登录和同一数据目录缓存复连验收”事项。26.3 仍须显式设置 `experimental=true`；官方 Vanilla 的完整行为覆盖、外部服务器 Microsoft 验收和未列出的游戏能力仍须按各自矩阵验证。项目的正式公开发布事项仍在 [未完成事项与发布边界](open-items.md) 中跟踪。
