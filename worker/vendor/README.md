# Java 26.3 原生依赖补丁

这是本项目维护的未发布原生 Java 26.3 / 协议 **777** 补丁集，不是 26.1 的版本别名。游戏数据的 `majorVersion` 为 `26.3`、DataVersion 为 **5023**；worker 的业务能力门禁仍独立生效。

## 固定来源

所有下载 URL、固定 commit 和归档 SHA-256 均记录在 [`sources.json`](sources.json)。下表中的 PR 仅用于说明来源，不跟踪浮动分支，也不自动获取新提交。

| 本地包 | 基线 / 补丁 | 保留许可 |
| --- | --- | --- |
| minecraft-data `3.119.0-maicraft.26.3.1` | npm wrapper 3.119.0 / node-minecraft-data `1cdd2d17afbb3f03d97767611a22edb2c1ee6ff6`；数据 PR [1345](https://github.com/PrismarineJS/minecraft-data/pull/1345) + [1348](https://github.com/PrismarineJS/minecraft-data/pull/1348)，`lantern-eight/minecraft-data@d94e06a1067d6b3c33fe6a70ccd91f60d3e5ff4d`；再应用 player_info [1353](https://github.com/PrismarineJS/minecraft-data/pull/1353)、动画特性 [1354](https://github.com/PrismarineJS/minecraft-data/pull/1354) 的单提交 | wrapper MIT；数据来源/许可说明保留于 `minecraft-data/minecraft-data/README.md` |
| minecraft-protocol `1.68.0-maicraft.26.3.1` | [1553](https://github.com/PrismarineJS/node-minecraft-protocol/pull/1553)，`3473413d32ee09af55aa77579000391be3bb9753` | BSD-3-Clause |
| mineflayer `4.39.0-maicraft.26.3.1` | [4206](https://github.com/PrismarineJS/mineflayer/pull/4206)，`ad4af12611fd55309bb387b2b416212bffb0eddf`；再应用 [4245](https://github.com/PrismarineJS/mineflayer/pull/4245) 的实体动画单提交 | MIT |
| prismarine-chunk `1.41.0-maicraft.26.3.1` | [347](https://github.com/PrismarineJS/prismarine-chunk/pull/347)，`a96fd7050163b5ae3cbce240deab453a03cd3bc2` | MIT |
| prismarine-physics `1.11.1-maicraft.26.3.1` | [145](https://github.com/PrismarineJS/prismarine-physics/pull/145)，`b928638645a56a110a51da1f2080c6455b27984a` | MIT |

每个 npm 包根目录保留其 `LICENSE`。这里只复制 runtime 代码、类型声明、数据和必要构建脚本，不复制上游测试、示例或 node_modules。

## 本地改动

- 数据包保留 **1.21.1、26.1、26.3** 的完整 dataPaths 引用闭包；完整历史协议映射仍保留，供 feature 和版本大小比较使用。其他游戏版本不在本地包的 supportedVersions 中。
- 26.3 的 packet、方块、碰撞、物品、实体、配方等来自真实的 26.3 数据目录。复用旧版 windows/mapIcons 等声明明确的共享文件，不复用旧版协议或将 majorVersion 改写为 26.1。
- 26.3 补丁包括真实 packet ID/字段、stepped `entityDelta`、携带位置的 teleport confirm、punch/动画、player_info action 位与 bool、属性 registry 映射、区块 light mask 字节数组，以及 liquid gravity 的构造支持。
- `chunk-light-nibbles.patch` 修复 raw light 数组的 LE uint32 / 低 nibble 在前布局（不同于 palette 的 BE64 布局），避免海晶灯光照 15 被解码为 1；补丁摘要在 `sources.json` 校验，重建脚本自动应用。`check:native` 用 1.21.1 / 26.3 的 4096 个 sky/block nibble、Buffer 偏移及 dump 原字节校验；官方 Vanilla 实测灯光 15 / 相邻 14 / 天光 15。
- 删除 vendor 包的开发脚本/开发依赖，版本增加 `-maicraft.26.3.1`。Mineflayer 内部的浮动 GitHub 协议依赖改为本地包版本。root `overrides` 将所有消费者绑定到同一份 data/protocol/chunk/physics。
- `worker/.npmrc` 的 `install-links=true` 是必要的：让 npm 打包安装 `file:` 目录，而不是创建逃过 overrides 的开发 symlink。不能删除此配置后继续把旧依赖树当作验收结果。

## 可复现构建

在项目根目录执行：

```powershell
pwsh -NoProfile -File worker/scripts/build-native-vendor.ps1
npm --prefix worker ci
npm --prefix worker run check:native
npm --prefix worker ls minecraft-data minecraft-protocol mineflayer prismarine-chunk prismarine-physics --all
```

重建脚本使用 PowerShell 7 和系统 Node/git；从 `sources.json` 下载固定归档，在解包前校验 SHA-256，再按 dataPaths 选择文件、应用指定单提交并重新生成 `data.js`。下载缓存位于系统临时目录 `maicraft-native26.3`，不进入发布包。脚本重建本目录内五个生成包，不修改 node_modules；安装由 npm 自己完成。

`check:native` 是离线结构验收：核对原生身份、所有消费者共享数据、各连接状态 serializer、entity delta、player_info、teleport/punch、区块与字节数组光照读写、physics 构造。除编解码往返外，还按 PR 记录的 wire layout 使用固定字节向量独立检查 entityDelta 的 linear/stepped 两种编码、携带位置的 teleport confirm、player_info action 位与 listed bool；这些是手工构造的布局向量，不是实服抓包。它不模拟完整 Vanilla 游戏行为，不等同于移动/战斗/库存操作已经验收。

Mojang 官方独立数据报告的对照检查由 `npm --prefix worker run verify:official -- <reports目录>` 执行。真实服务器连接/聊天/基础观察的结果见项目 `docs/minecraft-compatibility.md`，不要以补丁 PR 自述的测试代替本项目实测。

## 移除条件

上游正式 npm 版本发布上述原生数据与必要 codec/区块/Mineflayer 修复后，更新依赖锁、移除本地 overrides 和 vendor 包，重新通过本地 1.21.1/26.3 闭环、官方报告对照及目标服务器验收。不能仅将版本白名单改为 26.3 就移除补丁。
