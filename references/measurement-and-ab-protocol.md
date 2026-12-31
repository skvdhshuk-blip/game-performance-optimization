# Measurement Protocol, Paired A/B, and Engine Probes

This guide covers evidence tiers, measurement traps, and probe templates that scripts cannot infer automatically. Completeness, foreground focus, sample count, workload phase and order balance, the `0.5%` frame-budget floor, and VSync-masking warnings are enforced by `scripts/summarize_frame_probe.py`.

## 1. Evidence Hierarchy

| Evidence Type | Definition | Causal Attribution? |
|---|---|---|
| **Phase-matched A/B** | Same-frame controls or pairs of comparable frames with balanced order | Section only, after equivalence checks |
| **Same-load loopback A/B** | Isolated local loopback, identical bot count & command curve, single toggle | **Strong (server default)** |
| **Standalone baseline** | Single path capturing P50 / P95 / P99 / Max | Experience snapshot only |
| **Microbenchmark** | Isolated function loop | Operator check only; never extrapolate to FPS |
| **Sampling profiler** | Periodic call-stack sampling | Hotspot ranking only |

Definitions: `paired saving = median(old_i - new_i)` (not `median(old) - median(new)`); P50 uses the median, P95/P99 use nearest rank; `dropped_catchup > 0` means overload slow-motion, not faster compute.

## 2. Seven Measurement Traps

| Trap | Symptom | Mitigation |
|---|---|---|
| **Single-step hides catch-up spiral** | Smooth when stepped manually; real loop runs 7–9 ticks/frame and hits seconds | Measure real main loop; inspect `0-tick / >=2-tick` counts |
| **Unfocused / non-drawable throttling** | OS caps background frame rate or stalls rendering | Focus foreground window; gate auto-rejects `focused=false` |
| **Background zombie processes** | Stale test/game processes steal 10%+ CPU across runs | Identify competing work and stop only your own temporary instances |
| **Profiler self-overhead** | Script sampling adds several ms per frame | Rank with profiler, disable for all quantitative runs |
| **VSync masking** | 60 Hz pins full frame at `16.67 ms`; section wins `42/42` while frame wins `25/42` | Judge causality by direct section (script auto-warns) |
| **Overflowing counters / RSS vs VRAM** | Bogus VRAM numbers, mistaking RSS for GPU memory, ignoring compile counters | Verify post-warmup counter deltas |
| **GDI `BitBlt` for input-to-photon** | Misses DWM composite frames and biases alternating two-window captures | Use DXGI Desktop Duplication with QPC present timestamps |

## 3. Collect a baseline

```bash
# Use absolute paths. Import first if the project has no Godot cache.
godot --headless --path GAME --import
godot --path GAME --script /path/to/skill/scripts/godot_probe.gd -- --probe-out=/path/to/new.json
python3 scripts/summarize_frame_probe.py /path/to/new.json --warmup 30
```

The launcher starts the project main scene. Optional user arguments include `--probe-frames=300`, `--probe-scene=res://path/to/bench.tscn` and `--probe-focus` (requests foreground once). Use a quiet local profile. The game can still write its own saves. Capture one stable FPS cap per run. Allow at least 234 samples after warmup. For background diagnostics use `--gate none` without any verdict.

Godot captures frame intervals, draw calls, physics ticks, focus, cap and viewport render timings. A viewport timer can lag, omit offscreen work or be unavailable. Instrument specific functions with `Time.get_ticks_usec()` and supply **fresh** dictionaries from an optional main-scene method `frame_probe_metrics() -> Dictionary`. Sum repeated calls per frame. Write only after capture. Never report a renderer timer as total game CPU time.

## 4. Compare a single change

Each JSON file needs `complete: true`, integer `requested` equal to the length of `rows`, consecutive integer `frame` IDs, positive `interval_usec`, boolean `focused` and `can_draw`. A/B also requires named `sections` in microseconds and a nonempty `phase` identifying actual work. Keep the same metric names throughout.

A game rendering at 60 Hz can update waves at 30 Hz. Frame parity would put all updates on one version. Derive phase from an actual update counter or work flag. Use `steady` only after ruling out periodic work.

| Comparison | Extra fields from the producer | Schedule |
|---|---|---|
| Independent copies of simulation state, same frame | `control_sections` for old, `sections` for new, `first_variant` and `equivalent` | Feed identical inputs to both and alternate old-first/new-first within each phase. Compare states every step and latch any difference. This run cannot measure whole-frame improvement. |
| One path per frame | `variant` set to `old` or `new` | Within each phase, repeat old/new/new/old **after warmup**. Match physics ticks and work counts. Check equivalence separately. |

Example return value for a same-frame Godot benchmark:

```gdscript
return {
    "phase": "fft" if updated else "between",
    "first_variant": "old" if old_first else "new",
    "equivalent": states_still_match,
    "control_sections": {"step": old_usec},
    "sections": {"step": new_usec},
}
```

Run `python3 scripts/summarize_frame_probe.py ab.json --warmup 20 --budget-ms 16.667 --require-keep`. Use at least 30 complete pairs in total and both orders in each phase. Adjust the example budget for the target cap or omit it to use the recorded cap (fallback 60 Hz). Run an unchanged control first. Expect no proven win. Older parity-only files need recapture. A KEEP requires at least 80% wins and median savings of at least 0.5% of the target frame budget. A phase regression or order-dependent sign blocks the win. Strict mode requires all measured sections to win. Repeat a normal single-path baseline after removing instrumentation.

## 5. Web / Three.js / Cocos Creator 3.x

- `rAF` delta `performance.now() * 1000` -> `interval_usec`; `document.visibilityState === "visible"` / `hasFocus()` -> `can_draw` / `focused`.
- Three.js: `renderer.info.render.calls`; Cocos: `director.root.device.numDrawCalls`.
- Schedule by work phase at the top of `rAF`. Attach `PerformanceObserver({ type: "longtask", buffered: true })` to separate main-thread stalls from GPU cost.

## 6. Unity (C#)

- Record `Stopwatch.GetTimestamp()` into a pre-allocated `Sample[]` array and serialize JSON only at the end to avoid probe-induced GC.
- Separate main-thread time from `FrameTimingManager` GPU frame time; check `Shader.WarmupAllShaders` / `ShaderVariantCollection` on first-combat hitches.
