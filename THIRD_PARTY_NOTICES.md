# 第三方代码与数据

MaiCraft 自有代码采用 MIT 许可。下列 vendored 组件继续适用其各自许可，不因本项目许可而改变。完整固定来源、提交及 SHA-256 见 `worker/vendor/sources.json`，本地修改见 `worker/vendor/README.md`。

| 组件 | 保留的许可及来源声明 |
| --- | --- |
| node-minecraft-data wrapper | `worker/vendor/minecraft-data/package.json` 声明 MIT；作者及源仓库字段保留，当前 vendored 副本没有独立 LICENSE 文件。 |
| minecraft-data data | `worker/vendor/minecraft-data/minecraft-data/README.md` 的 License 节声明 MIT，并保留 wiki.vg / minecraft.gamepedia.com 数据来源及可能适用的来源许可说明。 |
| minecraft-protocol | BSD-3-Clause；全文见 `worker/vendor/minecraft-protocol/LICENSE`。 |
| mineflayer | MIT；全文见 `worker/vendor/mineflayer/LICENSE`。 |
| prismarine-chunk | MIT；全文见 `worker/vendor/prismarine-chunk/LICENSE`。 |
| prismarine-physics | MIT；全文见 `worker/vendor/prismarine-physics/LICENSE`。 |

其他 Python / npm 依赖由安装工具按锁文件获取，发布归档不捆绑其环境或 `node_modules`；依赖自身附带的许可继续适用。官方 Minecraft 服务端 JAR、世界存档、官方数据生成报告、账户资料及认证缓存不随本项目分发。
