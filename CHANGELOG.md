# 变更记录

## 0.1.0 — 2026-12-08

首个本地候选包。固定 MaiBot 1.4.9 / maibot-plugin-sdk 2.23.0，采用 Python 插件与受控 Node.js Mineflayer worker。

- 原生 Java 26.3 实验适配及 1.21.1 回归，包含固定来源的本地依赖补丁、协议校验与能力门禁。
- 公共聊天双向 gateway、生命周期、重连预算、状态快照、本地危险抢占和有界行动工具。
- 持久化任务 checkpoint，以及独立 Minecraft Planner / Replyer。
- 红石观察/操作、已安装 `signal-lamp` 蓝图的材料/现场检查、逐块 checkpoint、有限信号循环、容器监控与成熟作物补种。
- 健康与 gateway readiness 查询、请求耗时/重启/事件计数，以及关联任务/请求的脱敏结构化日志。
- 可复现归档、逐文件校验和、干净目录依赖安装及 worker 启动门禁检查。

连接、普通行动、模型和自动化默认关闭。26.3 仍须显式开启实验门禁；Microsoft 认证未开放。此包采用 MIT 许可，尚未公开发布。
