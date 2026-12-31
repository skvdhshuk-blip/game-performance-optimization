# game-performance-optimization

[English](README.md) | **简体中文**

![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Python 3 Stdlib · Zero Deps](https://img.shields.io/badge/Python%203-Stdlib%20%C2%B7%20Zero%20Deps-blue.svg)
![Agent Skill](https://img.shields.io/badge/Agent-Skill-6f42c1.svg)
[![Release: v1.0.0](https://img.shields.io/badge/Release-v1.0.0-2ea44f.svg)](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/tag/v1.0.0)
[![YouTube Walkthrough](https://img.shields.io/badge/YouTube-54s%20Walkthrough-FF0000?logo=youtube&logoColor=white)](https://youtu.be/AV84OZmL92g)
[![WorkBuddy](https://img.shields.io/badge/WorkBuddy-Marketplace%20v1.0.0-00A870.svg)](https://www.workbuddy.cn/share/asset?shareCode=wIJsuHGuCwZecbABmiOTpk&sig=JRjiv8a03un-OsqH)

跨引擎游戏性能优化与瓶颈诊断 AI Agent Skill，遵循**信任倒金字塔（工具硬门禁优先、极简上下文）**设计：把能确定性检查的反模式与采样门禁下沉为零依赖 Python 脚本，Markdown 只保留路由和机器无法替代的工程判断。

适用于 **原生 C/C++、Godot 4、Cocos Creator、Unity、Three.js / WebGL / Canvas** 客户端，以及 **60fps 确定性回滚联机** 和 **Go / Rust / Lua 多人权威游戏服**。

## 54 秒视频速览（英文口播 + 中英字幕）

<a href="https://youtu.be/AV84OZmL92g">
  <img src="assets/video-walkthrough-cover.jpg" alt="观看 54 秒视频速览（1080p60，英文口播 + 中英字幕）" width="100%">
</a>

▶ **[在 YouTube 观看（1080p60 · 英文口播 + 中英字幕）](https://youtu.be/AV84OZmL92g)** · **[GitHub Release MP4 直链镜像（免翻墙可下）](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/download/v1.0.0/game-performance-optimization-intro-en.mp4)**

## 优化前后动图速览

> Spatial Hash 空间索引 + 对象池零分配（数值为参考手册中的历史量级参照，实际项目请以 `summarize_frame_probe.py` 实测为准）：

![O(N²) 碰撞与 GC 尖峰 vs Spatial Hash 与对象池零分配](assets/before-after-spatial-pooling.gif)

将 `O(N²)` 全表检测收口为固定网格查询，并以单一 `reset()` 复用高频实体，压平堆内存斜率与 GC 尖峰，参考 [memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md)。

完整三组实战对比（含 GPU 卸载/预热与 60fps 回滚 HUD 合层）请看上方 54 秒视频，或查阅 [client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) 与 [server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md)。

## 安装

```bash
# 推荐（skills CLI）
npx skills add skvdhshuk-blip/game-performance-optimization

# 手动克隆（可软链至 ~/.claude/skills、~/.codex/skills、~/.cursor/skills、~/.gemini/skills、~/.workbuddy/skills）
git clone https://github.com/skvdhshuk-blip/game-performance-optimization.git \
  ~/.agents/skills/game-performance-optimization
```

**WorkBuddy**：**[在 WorkBuddy 技能市场免费安装「游戏性能优化与掉帧诊断」（v1.0.0）](https://www.workbuddy.cn/share/asset?shareCode=wIJsuHGuCwZecbABmiOTpk&sig=JRjiv8a03un-OsqH)**，也可直接软链/复制至 `~/.workbuddy/skills/game-performance-optimization`，或从 [Release v1.0.0](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/tag/v1.0.0) 下载专用商店包 [`game-performance-optimization-workbuddy-v1.0.0.zip`](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/download/v1.0.0/game-performance-optimization-workbuddy-v1.0.0.zip)。

## 性能采集与验证

以下命令在技能目录下运行。Python 脚本使用标准库，进程监测需要 Python 3.10 及以上版本。原生追踪需要对应平台的工具。旧版 v1.0.0 安装包未包含这些新功能。

| 场景 | 操作 |
|---|---|
| C/C++ 函数采样、GPU 与功耗 | macOS 示例为 `python3 scripts/profile_native.py --pid 1234 --out cpu.txt`，其他平台见[原生采样手册](references/native-profiling.md) |
| 桌面长驻进程 | `python3 scripts/profile_native.py --kind resources --pid 1234 --seconds 120 --out idle.csv` 记录 CPU 和常驻内存 |
| 静态扫描 | `python3 scripts/audit_hotpath.py GAME` 列出规则覆盖的文件和疑点 |
| Godot 4 实测 | `godot --path GAME --script /绝对路径/scripts/godot_probe.gd -- --probe-out=/新路径/run.json` |
| 旧版和新版对照 | `python3 scripts/summarize_frame_probe.py ab.json --warmup 20 --require-keep` 按实际工作分组，核对执行顺序与耗时 |

先读[采集格式和对照方法](references/measurement-and-ab-protocol.md)。只有奇偶帧标记的旧样本需要重采。静态扫描和帧分析支持 `--selftest`。

## 结构与按需路由

| 路径 | 职责 |
|---|---|
| [SKILL.md](SKILL.md) | 主入口、工具选择与结果验证 |
| [README.md](README.md) / [README.zh-CN.md](README.zh-CN.md) | 英文 / 简体中文说明文档 |
| [references/measurement-and-ab-protocol.md](references/measurement-and-ab-protocol.md) | 同帧或同负载对照、采集格式及各引擎接入方法 |
| [references/client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) | GPU 卸载、同步回读消除、Shader 预热、不透明单画布 HUD、`YUV420P`+3-PBO |
| [references/memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md) | 对象池防串味、零分配、Spatial Hash/BVH 与分包裁剪 |
| [references/server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md) | 位置无关 Wasm JIT/磁盘缓存、闭环 `displayLeadMs`、突发闸门、`1 Hz` `fdatasync`、单写者多核与 `on_change` |
| [references/session-postmortem-cases.md](references/session-postmortem-cases.md) | 20 条反直觉翻车与已撤回优化账本（纯负结果，防重复踩坑） |
| [agents/openai.yaml](agents/openai.yaml) | 展示元数据与默认提示词 |
| [LICENSE](LICENSE) | MIT 许可证 |

## 许可证

[MIT License](LICENSE)。文中历史量级仅作索引，不构成任意硬件或引擎版本的收益保证。
