# MaiCraft / 麦的世界

MaiCraft 是一个面向 [MaiBot](https://github.com/Mai-with-u/MaiBot) 的 Minecraft Java 适配器插件。它把 Minecraft 公共聊天接入 MaiBot，并在显式授权后提供观察、有限行动和小型红石自动化。Python 插件负责宿主集成、权限和任务；受控的 Node.js Mineflayer worker 负责游戏连接与操作。

当前版本是 `0.1.0` 本地候选版，兼容范围固定为 MaiBot `1.4.9`、`maibot-plugin-sdk 2.23.0` 和 Python `3.12+`。只有启用 Minecraft 连接时才需要 Node.js `22+` 与 npm。默认配置不会连接服务器、启动 worker、调用模型或执行行动。

## 能力范围

- 双向 Minecraft 公共聊天和状态观察。
- 受权限控制的导航、交互、采掘、放置、库存、合成、非玩家战斗和收集交付。
- 本地危险检测：危险事件会抢占普通行动，任务在安全状态恢复前保持暂停。
- 可选的 Minecraft Planner / Replyer：Planner 只返回结构化的行动、回复、澄清或忽略决策，Replyer 只发送短文本。
- 已安装 `signal-lamp` 示例蓝图、有限信号循环、容器阈值监控和成熟作物补种。

行动、模型和自动化都需要分别打开配置开关与权限。工具不提供任意 JavaScript 或服务器命令，也不会把未确认的超时结果当作成功。

## 兼容性与已知边界

项目面向 Minecraft Java Edition。`1.21.1` 是已验证的回归版本；`26.3` 使用固定来源的原生补丁，必须显式设置 `experimental = true`。Microsoft 账号可通过 Xbox 设备码登录，首次授权提示显示在管理员日志中，认证连接使用直连。复杂机器、任意蓝图、熔炼/酿造、任意容器转移和完整生存代理不属于首版承诺。

完整的未完成事项、正式发布状态和删除 TODO.md 的条件见 [未完成事项与发布边界](docs/open-items.md)。

## 安装与快速启用

1. 当前候选版尚未上传公开市场；可在源码树外生成并校验 ZIP 后安装，或在已配置 MaiBot 插件市场的环境中使用该插件。插件入口是 `_manifest.json` 与 `plugin.py`，插件 ID 为 `maicraft.minecraft-adapter`。
2. 首次加载保持默认配置：`connection.enabled = false`。这样可以在没有 Node.js 的环境中验证插件加载和卸载。
3. 连接服务器时，在 MaiBot Runner 的配置中填写 `config.example.toml` 的 `[connection]`，至少设置 `enabled`、`host`、`port`、`username`、精确 `version` 和唯一 `stream_id`。`1.21.1` 可直接使用；`26.3` 还要设置 `experimental = true`。
4. 启用连接后，Runner 的 PATH 中须有 Node.js `22+` 和 npm。插件会把 worker、协议和 vendor 输入复制到 Host 数据目录的哈希缓存中，在缓存内安装和构建，不会在仓库中生成 `node_modules` 或 `dist`。
5. 先验证 gateway readiness、公共聊天和 `inspect_health`。需要行动时，再同时开启 `connection.actions_enabled` 及对应的 `permissions.allow_*`；需要 Planner / Replyer 时开启 `models.enabled` 并在 MaiBot 中配置对应任务。

最小连接示例：

```toml
[connection]
enabled = true
host = "minecraft.example.org"
port = 25565
username = "MaiCraft"
auth = "offline"
version = "1.21.1"
stream_id = "minecraft:public"
actions_enabled = false

[worker]
auto_build = true
```

密码不要写进 TOML。将 `[connection]` 中的密码环境变量字段设置为环境变量名，并在启动 MaiBot Runner 的同一进程环境中设置该变量。代理使用 `connection.proxy_url`；连接代理失败不会回退直连。

使用正版 Microsoft 账号时，将 `auth` 改为 `"microsoft"`，保持 `proxy_url` 和服务器密码环境变量字段为空。首次启用后，在管理员日志中查看 Microsoft 官方登录地址和设备码，使用拥有 Minecraft Java 版的账号授权；默认授权等待为 15 分钟。`username` 是本地缓存标识，进入游戏后使用账号真实的 Java 玩家名。授权缓存默认保存在 Host 数据目录的 `microsoft-profiles` 中，可供后续启动复用；退出账号前先禁用连接，再删除对应缓存。详细配置和失败处理见 [Microsoft 登录](docs/configuration.md#microsoft-登录)。

## 文档导航

- [架构](docs/architecture.md)：Host、Python 插件、JSON Lines IPC、Node worker 与 Minecraft 的职责边界。
- [运行流程](docs/operation-flow.md)：安装、就绪、聊天路由、工具执行、checkpoint、断线恢复和停机。
- [用户交互](docs/interaction.md)：聊天、观察工具、行动工具、权限、任务状态和常见失败码。
- [配置](docs/configuration.md)：完整配置分组、开关关系、密码/代理和数据目录。
- [宿主契约](docs/host-contract.md)：MaiBot Runner、gateway、生命周期和公开 SDK 接口。
- [版本兼容性](docs/minecraft-compatibility.md)：Java 版本门禁、26.3 补丁来源和能力矩阵。
- [阶段 4–8 合同](docs/phase4-8.md) 与 [阶段 9–12 合同](docs/phase9-12.md)：工具、任务、红石和自动化的精确边界。
- [状态协议](docs/state-protocol.md)：快照、事件、序号和字段替换规则。
- [验收报告](docs/acceptance-phase12-2026-12-08.md)：本地候选版的测试范围与证据。
- [Microsoft 真实账号验收](docs/acceptance-microsoft-product-2026-12-11.md)：正式插件入口的 Xbox 设备码直连、正版 session 校验、加密连接和缓存复连结果；[独立诊断历史](docs/acceptance-microsoft-2026-12-11.md)另行保留。
- [构建、安装与回滚](docs/release.md)：源码外构建、归档校验、smoke 和升级回滚。
- [未完成事项与发布边界](docs/open-items.md)：尚未开放的能力和正式发布前置条件。

## 开发与验证

验证命令应在仓库外放置虚拟环境和运行时缓存：

```powershell
$env:UV_PROJECT_ENVIRONMENT = "<仓库外的虚拟环境目录>"
uv sync --python 3.12
py -B scripts/dev/run_worker_tests.py
uv run --frozen --offline python -B -m pytest -q -p no:cacheprovider
```

`run_worker_tests.py` 会把 worker 和协议复制到临时目录，在隔离环境执行 Node 测试；Python 测试覆盖配置、生命周期、协议、任务、权限和 Planner / Replyer。发布前的 ZIP `build`、`verify` 和 `smoke` 命令见 [发布文档](docs/release.md)。

## 许可

项目采用 MIT 许可；第三方依赖和 vendor 来源见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) 与 [worker/vendor/README.md](worker/vendor/README.md)。
