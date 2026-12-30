# game-performance-optimization

**English** | [简体中文](README.zh-CN.md)

![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Python 3 Stdlib · Zero Deps](https://img.shields.io/badge/Python%203-Stdlib%20%C2%B7%20Zero%20Deps-blue.svg)
![Agent Skill](https://img.shields.io/badge/Agent-Skill-6f42c1.svg)
[![Release: v1.0.0](https://img.shields.io/badge/Release-v1.0.0-2ea44f.svg)](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/tag/v1.0.0)
[![YouTube Walkthrough](https://img.shields.io/badge/YouTube-54s%20Walkthrough-FF0000?logo=youtube&logoColor=white)](https://youtu.be/AV84OZmL92g)
[![WorkBuddy](https://img.shields.io/badge/WorkBuddy-Compatible%20%C2%B7%20v1.0.0-00A870.svg)](#installation)

A cross-engine game performance optimization and bottleneck diagnosis **AI Agent Skill** designed around the **Inverse Trust Pyramid** (*deterministic gates first, minimal prose context*). Known anti-patterns and noisy-measurement traps are enforced by zero-dependency Python 3 scripts, leaving Markdown strictly for single-file routing and engineering judgments that tooling cannot automate.

Built for **Godot 4, Cocos Creator, Unity, Three.js / WebGL / Canvas** clients, **60fps deterministic rollback netcode**, and **Go / Rust / Lua authoritative multiplayer game servers**.

## 54-Second Video Walkthrough

<a href="https://youtu.be/AV84OZmL92g">
  <img src="assets/video-walkthrough-cover.jpg" alt="Watch the 54-second walkthrough on YouTube (1080p60, English voiceover + EN/zh-CN captions)" width="100%">
</a>

▶ **[Watch on YouTube (1080p60 · English VO + CC)](https://youtu.be/AV84OZmL92g)** · **[Direct MP4 Mirror (GitHub Release v1.0.0)](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/download/v1.0.0/game-performance-optimization-intro-en.mp4)**

## Before vs After Visual Comparisons

> Desensitized visual illustrations of three core optimization patterns (metrics reflect historical order-of-magnitude anchors from the reference manuals; always verify your own project with `summarize_frame_probe.py`):

### 1. GPU Offload & Offscreen Shader Pre-warm (`GPU001` / `GPU003`)
![CPU Node Loop and Cold Shader vs GPU Instancing and Pre-warm](assets/before-after-gpu-offload.gif)

Eliminate per-frame synchronous GPU→CPU readbacks, per-node updates, and cold first-hit shader stalls: see [client-rendering-and-gpu.md](references/client-rendering-and-gpu.md).

### 2. Spatial Hash Indexing & Zero-Alloc Object Pooling
![O(N²) Collision and GC Spikes vs Spatial Hash and Zero-Alloc Pool](assets/before-after-spatial-pooling.gif)

Replace `O(N²)` pair checks with a fixed grid and reuse hot entities through a single `reset()` path to flatten heap slope and GC spikes: see [memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md).

### 3. 60fps Rollback Duel: Opaque Single-Canvas HUD & Burst Resim Cap (`HUD001` / `NET001`)
![Transparent Multi-Canvas HUD and Resim Burst vs Opaque Layer and Resim Cap](assets/before-after-rollback-hud.gif)

Multiple transparent canvases break OS independent composition layers and trigger full-window repaints; merge into one opaque layer and cap early resimulation to `<= 1` per display frame: see [server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md).

## Installation

```bash
# Recommended (skills CLI)
npx skills add skvdhshuk-blip/game-performance-optimization

# Manual clone (symlink into ~/.claude/skills, ~/.codex/skills, ~/.cursor/skills, ~/.gemini/skills, ~/.workbuddy/skills)
git clone https://github.com/skvdhshuk-blip/game-performance-optimization.git \
  ~/.agents/skills/game-performance-optimization
```

**WorkBuddy**: Symlink or copy into `~/.workbuddy/skills/game-performance-optimization`, or download the standalone WorkBuddy package [`game-performance-optimization-workbuddy-v1.0.0.zip`](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/download/v1.0.0/game-performance-optimization-workbuddy-v1.0.0.zip) from [Release v1.0.0](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/tag/v1.0.0) (*WorkBuddy Marketplace listing **游戏性能优化与掉帧诊断** `v1.0.0` submitted & under review*).

## Bundled Deterministic Gates (Zero Dependencies, Python 3 Stdlib)

| Script | Purpose | Command |
|---|---|---|
| [scripts/audit_hotpath.py](scripts/audit_hotpath.py) | Static scan for `GPU001`–`SRV001` (sync readbacks, full-map tile invalidation, in-loop GPU allocation/lookups, stacked `backdrop-blur`, `<=8 ms` polling, hard `Tick` timeouts). Every hit prints an exact `[FIX]`. | `python3 scripts/audit_hotpath.py --diff --fail-on-hits` |
| [scripts/summarize_frame_probe.py](scripts/summarize_frame_probe.py) | Summarizes `FrameProbe` JSON and enforces completeness, foreground focus, sample count, even warmup alignment, the `0.5%` frame-budget floor, and VSync-masking warnings. | `python3 scripts/summarize_frame_probe.py probe.json --warmup 6 --require-keep` |

Both scripts ship with built-in self-tests via `--selftest`.

## Repository Layout & On-Demand Routing

| Path | Responsibility |
|---|---|
| [SKILL.md](SKILL.md) | Minimal entrypoint: gates first, single-file negative routing, 5 judgment rules, delivery contract (bilingual trigger keywords; replies in user's language) |
| [README.md](README.md) / [README.zh-CN.md](README.zh-CN.md) | English / Simplified Chinese documentation |
| [references/measurement-and-ab-protocol.md](references/measurement-and-ab-protocol.md) | Evidence hierarchy, 7 measurement traps, and Godot / Web / Unity probe templates |
| [references/client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) | GPU offload, sync readback removal, shader pre-warm, opaque HUD layers, `YUV420P` + 3-PBO export |
| [references/memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md) | Object pooling reset discipline, zero-alloc hot paths, Spatial Hash vs BVH, chunked asset loading |
| [references/server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md) | Position-independent Wasm JIT/disk cache, closed-loop `displayLeadMs`, burst resim cap, `1 Hz` `fdatasync`, single-writer multi-core & `on_change` |
| [references/session-postmortem-cases.md](references/session-postmortem-cases.md) | 20 counter-intuitive traps & reverted optimizations ledger (negative results only) |
| [agents/openai.yaml](agents/openai.yaml) | Display metadata and default invocation prompt |
| [LICENSE](LICENSE) | MIT License |

## License

[MIT License](LICENSE). Historical measurements cited in references are order-of-magnitude anchors only, not guaranteed gains on arbitrary hardware or engine versions.
