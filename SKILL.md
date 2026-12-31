---
name: game-performance-optimization
description: "Profile and optimize games including native C/C++ executables, Godot 4, Unity, Cocos Creator, Three.js/WebGL/Canvas, deterministic rollback and Go/Rust/Lua game servers. Use for frame drops, stutter, CPU/GPU hotspots, shader hitches, desktop idle power, draw call batching, GC spikes, memory growth, spatial indexing, collision, tick or AOI load (游戏性能优化、C++ 采样、卡顿、掉帧、显存、待机功耗、游戏服压测). Excludes CRUD backends, standalone SQL tuning and static art."
---

# Game performance optimization

Reply in the user's language. Resolve bundled scripts relative to this skill. Establish the target build, scene, device, workload and frame cap. Preserve visual quality, gameplay and the user's work.

## Collect evidence

| Task | First action |
|---|---|
| Native C/C++ or engine hot functions | Attach to the identified game process with `python3 scripts/profile_native.py --pid PID --seconds 5 --out cpu.txt` on macOS. For Linux, Windows, GPU or power, follow [native profiling](references/native-profiling.md). |
| Godot 4 project | After import run `godot --path GAME --script ABSOLUTE_SKILL_PATH/scripts/godot_probe.gd -- --probe-out=ABSOLUTE_NEW_JSON`. Use a real window. |
| Source available | Run `python3 scripts/audit_hotpath.py GAME` for candidates. Report supported files. Zero hits cannot rule out a bottleneck. |
| Resident desktop game | Separate interactive, idle, low power and hidden runs. Use `python3 scripts/profile_native.py --kind resources --pid PID --seconds 60 --out idle.csv`. Hidden windows may have no render events. |
| Frame timing | Run `python3 scripts/summarize_frame_probe.py capture.json --warmup 30`. The budget follows the recorded FPS cap or defaults to 60 Hz. Missing GPU timing requires an independent capture. |

## Read one reference for the current question

- [Measurement and A/B](references/measurement-and-ab-protocol.md) for section timers, phase matching, correctness and recapture.
- [Native profiling](references/native-profiling.md) for CPU stacks, GPU traces, power and process memory.
- [Client rendering](references/client-rendering-and-gpu.md) for batching, shader warmup, readbacks and HUD.
- [Memory and spatial indexing](references/memory-pooling-and-spatial.md) for allocations, pooling, collisions and large maps.
- [Server and rollback](references/server-tick-aoi-and-netcode.md) for catch-up, latency and load. Load-test only on loopback or isolated infrastructure.
- [Negative results](references/session-postmortem-cases.md) for surprising regressions.

## Decide and report

1. Rank suspects with a profiler. Disable it for timing. Estimate unit cost × calls per frame. Change one boundary at a time.
2. Prove equivalence with state traces or pixel checks. Compare the same workload in both execution orders. Never assign variants by frame parity alone.
3. Use `python3 scripts/summarize_frame_probe.py ab.json --require-keep`. Exit 2 needs recapture. Exit 3 means the comparison did not establish a win. Investigate order bias and regressions. Undo only your own losing experiments.
4. Report build, mode, focus, baseline P50/P95/P99, hotspot evidence, equivalence scope, paired savings, wins and untested targets. Distinguish section time from whole-frame speed and power. Disclose any throttling or quality trade-off. Remove temporary instrumentation.
