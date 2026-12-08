# 本地候选包、安装与回滚

当前版本为 `0.1.0`，固定兼容 MaiBot `1.4.9` / SDK `2.23.0`、Python `>=3.12` 和 Node.js `>=22`。包内包含 Python 源码、worker 运行文件和源码、共享协议、锁文件、vendored 原生补丁、配置模板、blueprint 与文档。Python 虚拟环境、`node_modules`、实际 `config.toml`、日志、测试代码/服务器、测试世界、账户资料和验收证据均不入包。README 的完整开发回归命令应在完整开发工作区执行；安装候选包使用本文的安装与 smoke 检查步骤。

## 构建与校验

先按 README 执行完整回归并构建 worker，然后在项目根目录运行：

```powershell
uv run --frozen --offline scripts/release/release.py build
uv run --frozen --offline scripts/release/release.py verify .minecraft/releases/MaiCraft-0.1.0.zip
uv run --frozen --offline scripts/release/release.py smoke .minecraft/releases/MaiCraft-0.1.0.zip --directory .minecraft/release-smoke-0.1.0 --offline
```

`build` 采用显式文件范围，统一归档时间、权限和顺序。同一输入及同一 Python/zlib 版本生成相同 ZIP 字节。`release-manifest.json` 记录每个文件的 SHA-256，归档外 `SHA256SUMS` 记录 ZIP 摘要。`verify` 校验成员集合、路径和全部内容摘要。构建输出位于忽略的 `.minecraft/releases/`，没有发布或上传步骤。

`smoke` 要求目标目录尚不存在。它先校验并解压归档，再在新目录按锁文件建立独立 Python 环境、执行 `npm ci`、重建 worker、检查协议生成及原生固定向量，并逐字节核对重建运行文件和生成协议与归档版本一致。之后通过真实 SDK 导入入口并验证默认禁用项，启动 worker 确认 26.3 实验开关关闭时在联网前拒绝。结果写入目标目录的 `smoke-results.json`。`--offline` 要求本机已缓存锁定依赖；新机器首次安装可省略它，使用部署环境自身的网络设置。

这项检查验证候选包的安装和启动边界。真实 Host 消息路由、模型和游戏行动由场景验收报告记录，不能从离线检查推断外部服务器兼容性。

## 安装与更新

1. 停止目标 MaiBot Runner，备份现有插件目录、Runner 管理的插件配置及插件数据目录。保持任务暂停，不跨会话自动重放。
2. 校验 ZIP 的 SHA-256，解压 `maicraft/` 至目标 Bot 的 `plugins/maicraft/`。更新时替换产品文件，保留配置与数据的备份；不要把开发环境的实际配置覆盖过去。
3. 在插件目录执行 `npm --prefix worker ci`。包内已有 worker 运行文件；如需重建，执行 `npm --prefix worker run build`。依赖需保持 `worker/.npmrc` 的 `install-links=true`。
4. 让官方 Runner 安装 manifest 声明的 Python 依赖并以 adapter 分流发现插件。不要绕过固定 Host / SDK 兼容区间。
5. 首次加载保持默认配置，确认可卸载及进程回收，再按 README 填写连接配置并逐项授权。密码仅从运行环境读取，不写入包、任务或配置模板。
6. 启用后检查 gateway readiness、在线状态及独立任务 checkpoint。旧会话普通任务及不确定循环须重新规划；已安装建造蓝图仅在显式恢复并核对世界状态后继续，结果不确定的步骤不直接重放。

## 回滚

停止 Runner 并确认 worker 已退出，将当前插件目录移出插件发现路径，再恢复备份的旧产品目录与其依赖锁。恢复匹配版本的配置备份；任务保持暂停。不要为回滚自动接受或重放旧 checkpoint。先验证默认禁用加载/卸载，再重新启用连接并查询状态。

## 分发状态

该产物是本地可安装候选包。manifest 中作者主页和仓库地址仍为显式占位地址；固定 Host 要求这两项是非空 HTTP 地址，因此未擅自删除或捏造地址。自有代码采用 MIT 许可。公开发布前需项目所有者提供真实作者/仓库信息，届时更新 manifest、文档和版本后重做归档及安装验证。第三方许可及数据来源见 `THIRD_PARTY_NOTICES.md`。
