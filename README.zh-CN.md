# game-performance-optimization

[English](README.md) | **简体中文**

跨引擎游戏性能优化与瓶颈诊断 AI Agent Skill，遵循**信任倒金字塔（工具硬门禁优先、极简上下文）**设计：把能确定性检查的反模式与采样门禁下沉为零依赖 Python 脚本，Markdown 只保留路由和机器无法替代的工程判断。

适用于 **Godot 4、Cocos Creator、Unity、Three.js / WebGL / Canvas** 客户端，以及 **60fps 确定性回滚联机** 和 **Go / Rust / Lua 多人权威游戏服**。

## 优化前后直观对比

> 以下动图为三类核心优化机制的脱敏示意图（数值为本技能参考手册中的历史量级参照，实际项目请以 `summarize_frame_probe.py` 实测为准）：

### 1. GPU 卸载 + 离屏 Shader 预热（`GPU001` / `GPU003`）
![CPU 逐节点与未预热 vs GPU 批处理与离屏预热](assets/before-after-gpu-offload.gif)

消除每帧同步回读与逐节点更新、首击前离屏预编译 Shader：大幅削减 Draw Call 与首次击中瞬卡，参考 [client-rendering-and-gpu.md](references/client-rendering-and-gpu.md)。

### 2. Spatial Hash 空间索引 + 对象池零分配
![O(N²) 碰撞与 GC 尖峰 vs Spatial Hash 与对象池零分配](assets/before-after-spatial-pooling.gif)

将 `O(N²)` 全表检测收口为固定网格查询，并以单一 `reset()` 复用高频实体，压平堆内存斜率与 GC 尖峰，参考 [memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md)。

### 3. 60fps 回滚联机：不透明单画布 HUD + 帧间 1 次重算闸门（`HUD001` / `NET001`）
![透明多画布 HUD 与突发重算 vs 不透明单画布独立层与重算闸门](assets/before-after-rollback-hud.gif)

透明多画布会破坏系统独立合成层导致整窗重绘；合并为不透明单画布并将丢包恢复期提前重算限制为两帧间最多 1 次，参考 [server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md)。

## 安装

```bash
# 推荐（skills CLI）
npx skills add skvdhshuk-blip/game-performance-optimization

# 手动克隆（可软链至 ~/.claude/skills、~/.codex/skills、~/.cursor/skills、~/.gemini/skills）
git clone https://github.com/skvdhshuk-blip/game-performance-optimization.git \
  ~/.agents/skills/game-performance-optimization
```

## 内置确定性工具（零外部依赖，Python 3 标准库）

| 脚本 | 作用 | 常用命令 |
|---|---|---|
| [scripts/audit_hotpath.py](scripts/audit_hotpath.py) | 静态扫描 `GPU001`–`SRV001`（同步回读、全图每帧刷瓦片、帧循环建资源/查找、叠层 `backdrop-blur`、`<=8 ms` 轮询、`Tick` 硬超时），每条命中输出 `[FIX]` | `python3 scripts/audit_hotpath.py --diff --fail-on-hits` |
| [scripts/summarize_frame_probe.py](scripts/summarize_frame_probe.py) | 汇总 `FrameProbe` JSON 并强制校验完整性、前台焦点、样本量、奇偶对齐、`0.5%` 帧预算阈值与 VSync 掩盖告警 | `python3 scripts/summarize_frame_probe.py probe.json --warmup 6 --require-keep` |

两个脚本均内置自检：`--selftest`。

## 结构与按需路由

| 路径 | 职责 |
|---|---|
| [SKILL.md](SKILL.md) | 精简英文主入口（含中英双语触发词，按提问语言回复） |
| [README.md](README.md) / [README.zh-CN.md](README.zh-CN.md) | 英文 / 简体中文说明文档 |
| [references/measurement-and-ab-protocol.md](references/measurement-and-ab-protocol.md) | 证据分级、7 大失真陷阱与 Godot / Web / Unity 探针模板 |
| [references/client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) | GPU 卸载、同步回读消除、Shader 预热、不透明单画布 HUD、`YUV420P`+3-PBO |
| [references/memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md) | 对象池防串味、零分配、Spatial Hash/BVH 与分包裁剪 |
| [references/server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md) | 位置无关 Wasm JIT/磁盘缓存、闭环 `displayLeadMs`、突发闸门、`1 Hz` `fdatasync`、单写者多核与 `on_change` |
| [references/session-postmortem-cases.md](references/session-postmortem-cases.md) | 20 条反直觉翻车与已撤回优化账本（纯负结果，防重复踩坑） |
| [agents/openai.yaml](agents/openai.yaml) | 展示元数据与默认提示词 |
| [LICENSE](LICENSE) | MIT 许可证 |

## 许可证

[MIT License](LICENSE)。文中历史量级仅作索引，不构成任意硬件或引擎版本的收益保证。
