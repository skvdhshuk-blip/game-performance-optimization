# game-performance-optimization

**English** | [简体中文](README.zh-CN.md)

![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Python 3 Stdlib · Zero Deps](https://img.shields.io/badge/Python%203-Stdlib%20%C2%B7%20Zero%20Deps-blue.svg)
![Agent Skill](https://img.shields.io/badge/Agent-Skill-6f42c1.svg)
[![Release: v1.0.0](https://img.shields.io/badge/Release-v1.0.0-2ea44f.svg)](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/tag/v1.0.0)
[![YouTube Walkthrough](https://img.shields.io/badge/YouTube-54s%20Walkthrough-FF0000?logo=youtube&logoColor=white)](https://youtu.be/AV84OZmL92g)
[![WorkBuddy](https://img.shields.io/badge/WorkBuddy-Marketplace%20v1.0.0-00A870.svg)](https://www.workbuddy.cn/share/asset?shareCode=wIJsuHGuCwZecbABmiOTpk&sig=JRjiv8a03un-OsqH)

A cross-engine game performance optimization and bottleneck diagnosis **AI Agent Skill** designed around the **Inverse Trust Pyramid** (*deterministic gates first, minimal prose context*). Known anti-patterns and noisy-measurement traps are enforced by zero-dependency Python 3 scripts, leaving Markdown strictly for single-file routing and engineering judgments that tooling cannot automate.

Built for **native C/C++, Godot 4, Cocos Creator, Unity, Three.js / WebGL / Canvas** clients, **60fps deterministic rollback netcode**, and **Go / Rust / Lua authoritative multiplayer game servers**.

## 54-Second Video Walkthrough

<a href="https://youtu.be/AV84OZmL92g">
  <img src="assets/video-walkthrough-cover.jpg" alt="Watch the 54-second walkthrough on YouTube (1080p60, English voiceover + EN/zh-CN captions)" width="100%">
</a>

▶ **[Watch on YouTube (1080p60 · English VO + CC)](https://youtu.be/AV84OZmL92g)** · **[Direct MP4 Mirror (GitHub Release v1.0.0)](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/download/v1.0.0/game-performance-optimization-intro-en.mp4)**

## Before vs After Snapshot

> Spatial Hash indexing & zero-alloc object pooling (metrics reflect historical order-of-magnitude anchors; always verify your own project with `summarize_frame_probe.py`):

![O(N²) Collision and GC Spikes vs Spatial Hash and Zero-Alloc Pool](assets/before-after-spatial-pooling.gif)

Replace `O(N²)` pair checks with a fixed grid and reuse hot entities through a single `reset()` path to flatten heap slope and GC spikes: see [memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md).

For all three side-by-side scenes (including GPU offload / pre-warm and 60fps rollback HUD compositing), watch the 54-second walkthrough above or read [client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) and [server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md).

## Installation

```bash
# Recommended (skills CLI)
npx skills add skvdhshuk-blip/game-performance-optimization

# Manual clone (symlink into ~/.claude/skills, ~/.codex/skills, ~/.cursor/skills, ~/.gemini/skills, ~/.workbuddy/skills)
git clone https://github.com/skvdhshuk-blip/game-performance-optimization.git \
  ~/.agents/skills/game-performance-optimization
```

**WorkBuddy**: **[Install on WorkBuddy Marketplace (Free · v1.0.0)](https://www.workbuddy.cn/share/asset?shareCode=wIJsuHGuCwZecbABmiOTpk&sig=JRjiv8a03un-OsqH)**, symlink/copy into `~/.workbuddy/skills/game-performance-optimization`, or download the standalone package [`game-performance-optimization-workbuddy-v1.0.0.zip`](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/download/v1.0.0/game-performance-optimization-workbuddy-v1.0.0.zip) from [Release v1.0.0](https://github.com/skvdhshuk-blip/game-performance-optimization/releases/tag/v1.0.0).

## Capture and verification

Run commands from the skill directory. The Python tools use the standard library (3.10+ for process monitoring). Native recordings require the corresponding platform tools. These additions are absent from the older v1.0.0 packages.

| Task | Command |
|---|---|
| Native C/C++ stacks, GPU and power | macOS CPU example `python3 scripts/profile_native.py --pid 1234 --out cpu.txt`. See [native profiling](references/native-profiling.md) for other platforms. |
| Desktop CPU and RSS | `python3 scripts/profile_native.py --kind resources --pid 1234 --seconds 120 --out idle.csv` |
| Static candidates and coverage | `python3 scripts/audit_hotpath.py GAME` |
| Godot 4 real window | `godot --path GAME --script /absolute/path/scripts/godot_probe.gd -- --probe-out=/new/path/run.json` |
| Phase-matched comparisons | `python3 scripts/summarize_frame_probe.py ab.json --warmup 20 --require-keep` |

Follow the [measurement protocol](references/measurement-and-ab-protocol.md). Recapture legacy parity-only files. Both the static audit and frame analysis support `--selftest`.

## Repository Layout & On-Demand Routing

| Path | Responsibility |
|---|---|
| [SKILL.md](SKILL.md) | Entrypoint, tool selection and evidence requirements |
| [README.md](README.md) / [README.zh-CN.md](README.zh-CN.md) | English / Simplified Chinese documentation |
| [references/measurement-and-ab-protocol.md](references/measurement-and-ab-protocol.md) | Paired measurements, capture formats and engine integration |
| [references/client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) | GPU offload, sync readback removal, shader pre-warm, opaque HUD layers, `YUV420P` + 3-PBO export |
| [references/memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md) | Object pooling reset discipline, zero-alloc hot paths, Spatial Hash vs BVH, chunked asset loading |
| [references/server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md) | Position-independent Wasm JIT/disk cache, closed-loop `displayLeadMs`, burst resim cap, `1 Hz` `fdatasync`, single-writer multi-core & `on_change` |
| [references/session-postmortem-cases.md](references/session-postmortem-cases.md) | 20 counter-intuitive traps & reverted optimizations ledger (negative results only) |
| [agents/openai.yaml](agents/openai.yaml) | Display metadata and default invocation prompt |
| [LICENSE](LICENSE) | MIT License |

## License

[MIT License](LICENSE). Historical measurements cited in references are order-of-magnitude anchors only, not guaranteed gains on arbitrary hardware or engine versions.
