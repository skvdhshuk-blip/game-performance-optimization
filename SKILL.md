---
name: game-performance-optimization
description: "Cross-engine game performance optimization and bottleneck diagnosis protocol covering frame drops, stutter/jank, low FPS, high frame time, first-hit/scene-load hitches, draw-call batching/MultiMesh/Instancing, CPU-to-GPU offload, shader pre-warming, GC spikes/memory leaks/object pooling, spatial indexing (Spatial Hash/BVH/QuadTree), 60fps deterministic rollback netcode, and authoritative multiplayer server tick/AOI fan-out/jitter/load testing across Godot 4, Cocos Creator, Unity, Three.js/WebGL/Canvas, and Go/Rust/Lua game servers (掉帧/卡顿/低FPS/首击瞬卡/Draw Call合批/CPU转GPU/Shader预热/GC内存池/空间索引/60fps回滚联机/游戏服Tick与AOI压测). Do not use for non-game CRUD backends, standalone PostgreSQL query tuning, or static art prompt writing."
---

# Game Performance Optimization

Deterministic gates first, minimal prose context. Catch known anti-patterns and invalid samples with zero-dependency scripts, then prove net wins with single-boundary edits and paired evidence. Reply in the user's language. Historical numbers are order-of-magnitude anchors only — **never skip measurement to hardcode constants**.

## 1. Run Deterministic Gates First

1. **Static hot-path scan** (`GPU001`–`SRV001`; every hit prints an exact `[FIX]`):
   ```bash
   python3 scripts/audit_hotpath.py <dir-or-file>
   python3 scripts/audit_hotpath.py --diff --fail-on-hits   # patch/pre-commit gate
   ```
2. **Runtime baseline & paired A/B gate** (rejects stalls, unfocused windows, short samples, odd warmup, and `< 0.5%` frame-budget micro-tweaks):
   ```bash
   python3 scripts/summarize_frame_probe.py <probe.json> --warmup 6 --budget-ms 16.667
   python3 scripts/summarize_frame_probe.py <ab.json> --warmup 6 --require-keep   # strict CI gate
   ```
   - Exit code `2` = invalid sample; re-capture per printed `[FIX]`.
   - `[VERDICT: REVERT]` or exit code `3` = noise, regression, or micro-saving; revert immediately.

## 2. Negative Routing (Load ONLY the Single Matching Reference)

Do not preload the whole `references/` directory. Read a second file only when evidence points to a different domain.

| Symptom / Task | Read First (Only One) | Core Boundary |
|---|---|---|
| Wiring frame probes, baselines, or paired A/B runs | [measurement-and-ab-protocol.md](references/measurement-and-ab-protocol.md) | Evidence hierarchy, 7 traps, Godot/Web/Unity probes |
| Low FPS, CPU-bound/GPU-idle, first-hit hitch, HUD jank, slow pixel filters or replay export, multi-tab WebGL crash | [client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) | GPU offload, sync readbacks, pre-warm, opaque HUD layer, `YUV420P`+3-PBO |
| GC spikes, monotonic memory climb, mass-entity collisions/targeting, slow large-map load | [memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md) | Pool `reset()`, zero-alloc hot paths, Spatial Hash/BVH, paged assets & culling |
| Rollback stutter, post-loss resim bursts, delay-shift eaten inputs, high replay IOPS, tick timeouts, fan-out overload | [server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md) | Position-independent Wasm JIT/disk cache, closed-loop `displayLeadMs`, burst cap, `1 Hz` `fdatasync`, single-writer multi-core, `on_change` |
| Suspecting a bad direction or counter-intuitive regression | [session-postmortem-cases.md](references/session-postmortem-cases.md) | 20 reverted & regression traps (negative results only) |

## 3. Five Non-Automatable Engineering Judgments

1. **Multiply unit cost × calls per frame**: Use sampling profilers only to rank suspects (disable them for measurements). Skip bespoke code whose expected gain is `< 0.5%` of frame budget (`0.083 ms` at 60 Hz); move upstream to eliminate container conversions or redundant passes.
2. **One boundary at a time + equivalence before speed**: Keep the old path for same-process adjacent-frame paired A/B (even = old, odd = new). Prove exhaustive small-domain parity, zero-pixel-diff rendering, or bit-exact deterministic state traces before benchmarking. Remove temporary probes afterwards.
3. **Isolate environmental noise**: Measure clients in a real focused foreground window (never headless); under VSync, judge causality by the directly affected section. Run server concurrency benchmarks on **local loopback / isolated infra** — **never auto-start load-test bots with production/staging servers**.
4. **Separate compute speedups from throttling/degradation**: Clamping catch-up steps (slow-motion), static low-end VFX presets, and dynamic input-delay shifts are UX trade-offs; disclose them honestly to the user.
5. **Revert non-winners immediately (`git checkout`)**: Record one line for each negative result (`trigger + measured data + failure mechanism`) and keep zero dead code.

## 4. Evidence Delivery Contract

```text
Environment & Baseline: <HW/OS/engine/focus + script P50/P95/P99/Max or server rejects/ACK/heap slope>
Bottleneck Ledger: <section name, unit cost × calls/frame, audit_hotpath hits>
Single Change & Equivalence: <one-line boundary + exhaustive/pixel/bit-exact proof scope>
Gate Verdict: <summarize_frame_probe exit code, paired saving, win rate, KEEP/REVERT>
Next / Trade-offs: <where the hotspot migrated, untested targets, or UX compromises>
```
