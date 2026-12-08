# MaiCraft 项目标识统一与验收（2026-12-08）

项目展示名为 **MaiCraft / 麦的世界**，插件、通信、工具链和验收入口统一采用当前名称，不提供旧标识兼容分支。

## 当前标识

| 位置 | 标识 |
| --- | --- |
| MaiBot 插件 ID | `maicraft.minecraft-adapter` |
| Python 项目 | `maicraft-minecraft-adapter` |
| Node worker 包 | `maicraft-worker` |
| IPC 启动配置环境变量 | `MAICRAFT_WORKER_CONFIG` |
| JSON Schema | `https://maicraft.local/protocol/bridge.schema.json` / `MaiCraftBridge` |
| 本地补丁包版本后缀 | `-maicraft.26.3.1` |
| 独立验收探针 ID | `maicraft.acceptance-probe` |
| 验收命令与回执 | `MAICRAFT_ACCEPT` / `MAICRAFT_ACK` |

密码及测试环境变量、生成协议类型、vendor 重建脚本、包内精确依赖和锁文件已配套更新。上游来源及补丁 SHA-256 不变。

## 已安装实例迁移

- 宿主实例显示名为 `MaiCraft-Acceptance`，Bot ID、聊天流和账号保持原有归属。
- 插件目录、插件数据目录、运行目录和使用时长统计键采用当前 ID；迁移前备份相关元数据及数据库。
- SQLite 中 Minecraft 账号的插件及 gateway 驱动归属已同步，两个数据库的 `PRAGMA integrity_check` 均为 `ok`。
- 迁移前后公共模型目录及实例模型任务配置的 SHA-256 一致；没有重新初始化模型配置。
- 原始验收证据保留在独立归档；项目目录内的运行日志和缓存已移出，后续由忽略规则排除。

## 验证结果

| 检查 | 结果 |
| --- | --- |
| Node 构建、原生依赖检查及双版本协议回归 | **12/12 通过** |
| Python 配置、状态和 worker/gateway 回归 | **14/14 通过** |
| TypeScript 类型检查、生成协议一致性 | 通过 |
| 公共源 Python 锁文件检查 | 通过 |
| MaiBot 官方 Runner 加载 | 新 adapter 与探针正常加载，未发现旧 adapter ID |
| 官方 Vanilla 26.3 双向聊天 | 玩家标记 → Host gateway → SDK Command → Host 发送 → 游戏回执通过 |
| 停止与回收 | 连接恢复禁用，Host、Runner、worker、测试服均退出，WebUI 与游戏端口释放 |

本次真实聊天验收使用确定性探针，不发起 LLM 请求，也不开放后续阶段的游戏行动工具。
