# 插件市场发布、安装与回滚

当前版本为 `0.1.0`，固定兼容 MaiBot `1.4.9` / SDK `2.23.0`、Python `>=3.12`。默认 `connection.enabled=false` 时不需要 Node.js；只有启用连接才要求 Node.js `>=22` 与 npm。包内包含 Python 与 worker 源码、共享协议、`package-lock.json`、`.npmrc`、vendored 补丁、配置模板、blueprint 和文档。包内不放构建产物、符号链接、`node_modules` 或实际 `config.toml`。

MaiBot 市场升级会扫描插件目录中的符号链接，而且不会忽略 `node_modules`。开发、安装、测试和升级都不得在插件目录执行 npm 安装或构建。运行时构建输入复制到 `ctx.paths.data_dir/MaiCraft/runtime-cache/<源码哈希>/`，每个哈希目录独立保存 `worker/`、`protocol/`、依赖和构建结果。锁文件、源码、协议或 vendor 变化会生成新哈希；已完成的同哈希缓存直接复用。

## 构建与校验

先按 README 执行完整开发回归。将产物和 smoke 工作区放在插件源码树之外，例如：

```powershell
$releaseOutput = Join-Path ([IO.Path]::GetTempPath()) "MaiCraft/releases"
$smokeDirectory = Join-Path ([IO.Path]::GetTempPath()) "MaiCraft/smoke-0.1.0"
$env:UV_PROJECT_ENVIRONMENT = "<仓库外的虚拟环境目录>"
uv run --frozen --offline -B scripts/release/release.py build --tag v0.1.0 --output $releaseOutput
uv run --frozen --offline -B scripts/release/release.py verify (Join-Path $releaseOutput "MaiCraft-0.1.0.zip")
uv run --frozen --offline -B scripts/release/release.py smoke (Join-Path $releaseOutput "MaiCraft-0.1.0.zip") --directory $smokeDirectory --offline
```

`build` 默认输出到系统临时目录的 `MaiCraft/releases/`，拒绝源码树内的输出目录。它先扫描整个插件源码树（仅排除 `.git`），遇到任何符号链接、`worker/node_modules`、`worker/dist` 或根 `config.toml` 立即失败。按显式产品文件范围归档，不包含测试工作区。归档时间、权限和顺序固定；同一输入及同一 Python/zlib 版本生成相同 ZIP 字节。`release-manifest.json` 记录 tag 和文件 SHA-256，归档外 `SHA256SUMS` 记录 ZIP 摘要。`verify` 校验成员、路径、版本/tag、禁止项和内容摘要。

`--tag` 只接受 `_manifest.json` 的版本或其 `v` 前缀形式；当前为 `0.1.0` / `v0.1.0`，默认 `v0.1.0`。同时核对 Python 与 worker package 版本，避免发布 tag 与插件市场展示版本不同。

`smoke` 要求源码树之外的新目录。它校验并解压归档，将 Python 环境放在解压插件目录之外，通过真实 SDK 入口验证默认禁用项，并清空 PATH 验证无 Node/npm 时可以加载和卸载。随后调用产品的运行时准备函数，在单独 data_dir 构建 worker，核对协议和原生固定向量，启动 data_dir 的 worker 验证 26.3 实验开关关闭时联网前拒绝。最后逐文件核对已安装源码未被修改、没有新增产物或符号链接。结果写入目标目录的 `smoke-results.json`。

`--offline` 同时约束 uv 与 npm，仅适用于锁定依赖已在本机缓存的环境；首次安装可省略它，使用部署环境自身网络设置。这项检查覆盖候选包的安装与启动边界，真实 Host 消息路由、模型和游戏行动仍按场景验收。

## 市场安装与无痛升级

1. 通过 MaiBot 插件市场安装，或校验 ZIP SHA-256 后解压 `maicraft/` 至插件发现目录。官方 Runner 安装 manifest 声明的 Python 依赖，以 adapter 分流发现插件。
2. 保持默认禁用连接，确认加载与卸载成功；这一阶段不要求 Node/npm，也不会写入 worker 依赖。配置由 Runner 管理，不将实际 `config.toml` 放入仓库。
3. 准备连接时，在 Runner PATH 配置 Node.js >=22 与 npm，设置 `connection.enabled=true`、`worker.auto_build=true`。插件同步构建输入到 data_dir、按锁文件安装和构建，再从 data_dir 启动。`worker.auto_build=false` 只使用当前源码哈希对应的完成缓存；缺失或过期时明确报错。
4. 市场升级替换源码，Runner 管理的配置、data_dir、任务 checkpoint 与账户缓存继续保留。升级后输入未变则复用完成缓存；输入变化则建立新哈希缓存，不向旧依赖目录增量覆盖文件。没有手工 npm 或配置文件搬运步骤。
5. 启用后检查 gateway readiness、在线状态及独立任务 checkpoint。普通任务及不确定循环须重新规划；已安装蓝图仅在显式恢复并核对世界状态后继续，结果不确定的步骤不直接重放。

## 回滚

停止 Runner 并确认 worker 已退出，恢复旧产品源码和匹配的配置备份，任务保持暂停。旧版本输入哈希对应的完成缓存仍可复用；不存在时按旧锁文件在数据目录重新构建。先验证默认禁用加载/卸载，再重新启用连接，不自动接受或重放 checkpoint。

## 本地候选验证记录

2026-12-11，当前工作区通过 Python **75/75** 和 Node worker **19/19** 回归。版本 `0.1.0`、tag `v0.1.0` 的候选 ZIP 在仓库外完成 `build`、`verify` 和离线 `smoke`；smoke 确认 SDK 入口、默认关闭门禁、data_dir worker 构建、原生协议向量和 26.3 未开启实验门禁时联网前拒绝。构建产生的 `SHA256SUMS` 与 smoke 报告保存在候选输出目录。

该记录只覆盖本地候选构建和安装边界，不代表已创建 Git tag、完成 MaiBot 市场的全新安装/升级，或上传正式 GitHub Release。

## 首个正式 GitHub Release 前复核清单

- [ ] `_manifest.json`、`pyproject.toml`、`worker/package.json` 和锁文件根包版本均为 `0.1.0`；选择唯一 tag `0.1.0` 或 `v0.1.0`，指向通过验证的同一提交。正式 Release 不勾选 draft/prerelease。
- [ ] manifest 的作者 `ShadniW`、主页 `https://github.com/a08381`、仓库 `https://github.com/a08381/MaiCraft` 及插件 ID 真实可访问且与插件市场登记一致。
- [x] 2026-12-11 完整 Python/Node 回归通过；当前工作区在源码树外完成候选 ZIP build/verify/smoke，并复核 `smoke-results.json` 和 `SHA256SUMS`。
- [ ] Git 提交、发布归档与安装后目录均没有符号链接、`worker/node_modules`、`worker/dist`、实际 `config.toml`、本地环境、日志、账户资料或验收世界；源码扫描不依赖 `.gitignore`。
- [ ] 实机 MaiBot 1.4.9 / SDK 2.23.0 通过市场全新安装与升级：无 Node 默认禁用加载/卸载；启用后 data_dir 首次构建；同输入复用；改变源码/锁文件后重建；升级后配置与数据保留；缺少工具或构建失败有明确诊断。
- [ ] 复核精确 Host/SDK 兼容范围、Python/Node 要求、MIT 与 vendor notices、README、CHANGELOG、release notes 和现有验收范围，勿把历史验证写成当前市场升级已实测。
- [ ] GitHub Release 上传校验过的 ZIP 与 `SHA256SUMS`；发布后核对 tag 下载内容、manifest 版本及市场展示/安装结果。

脚本只生成和验证本地产物，不创建 tag、不上传 Release、不提交插件市场。第三方许可及来源见 `THIRD_PARTY_NOTICES.md`。
