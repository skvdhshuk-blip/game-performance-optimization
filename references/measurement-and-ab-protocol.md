# Measurement Protocol, Paired A/B, and Engine Probes

This guide covers evidence tiers, measurement traps, and probe templates that scripts cannot infer automatically. Completeness, foreground focus, sample count, even warmup alignment, the `0.5%` frame-budget floor, and VSync-masking warnings are enforced by `scripts/summarize_frame_probe.py`.

## 1. Evidence Hierarchy

| Evidence Type | Definition | Causal Attribution? |
|---|---|---|
| **Adjacent-frame paired A/B** | Same process alternates even = old, odd = new, paired `(old_i, new_i)` | **Strong (client default)** |
| **Same-load loopback A/B** | Isolated local loopback, identical bot count & command curve, single toggle | **Strong (server default)** |
| **Standalone baseline** | Single path capturing P50 / P95 / P99 / Max | Experience snapshot only |
| **Microbenchmark** | Isolated function loop | Operator check only; never extrapolate to FPS |
| **Sampling profiler** | Periodic call-stack sampling | Hotspot ranking only |

Definitions: `paired saving = median(old_i - new_i)` (not `median(old) - median(new)`); percentiles use nearest-rank; `dropped_catchup > 0` means overload slow-motion, not faster compute.

## 2. Seven Measurement Traps

| Trap | Symptom | Mitigation |
|---|---|---|
| **Single-step hides catch-up spiral** | Smooth when stepped manually; real loop runs 7–9 ticks/frame and hits seconds | Measure real main loop; inspect `0-tick / >=2-tick` counts |
| **Unfocused / non-drawable throttling** | OS caps background frame rate or stalls rendering | Focus foreground window; gate auto-rejects `focused=false` |
| **Background zombie processes** | Stale test/game processes steal 10%+ CPU across runs | Kill stray instances before measuring |
| **Profiler self-overhead** | Script sampling adds several ms per frame | Rank with profiler, disable for all quantitative runs |
| **VSync masking** | 60 Hz pins full frame at `16.67 ms`; section wins `42/42` while frame wins `25/42` | Judge causality by direct section (script auto-warns) |
| **Overflowing counters / RSS vs VRAM** | Bogus VRAM numbers, mistaking RSS for GPU memory, ignoring compile counters | Verify post-warmup counter deltas |
| **GDI `BitBlt` for input-to-photon** | Misses DWM composite frames and biases alternating two-window captures | Use DXGI Desktop Duplication with QPC present timestamps |

## 3. Gate Commands

```bash
# Baseline (>=240 frames, drop 6 warmup -> >=234 warm samples)
python3 scripts/summarize_frame_probe.py baseline.json --warmup 6 --budget-ms 16.667

# Adjacent-frame paired A/B (>=90 frames -> 42 pairs; strict mode requires >=1 KEEP and 0 REVERT)
python3 scripts/summarize_frame_probe.py ab.json --warmup 6 --budget-ms 16.667 --require-keep
```

If the script emits `[WARN] draw_records drift`, normalize per record or compare pairs with matching `draw_records` before attributing CPU savings.

## 4. Probe JSON Schema & Templates

```json
{
  "complete": true,
  "requested": 90,
  "rows": [
    {
      "frame": 0,
      "interval_usec": 16680,
      "physics_ticks": 1,
      "draw_calls": 18,
      "draw_records": 351,
      "focused": true,
      "can_draw": true,
      "variant": "old",
      "sections": { "submit": 5120 }
    }
  ]
}
```

### 4.1 Godot 4 (GDScript — remove after diagnosis)

```gdscript
class_name FrameProbe
extends Node

@export var frame_limit := 90
@export var output_path := "user://frame_probe.json"
@export var stall_timeout_sec := 5.0

var ab_switch: Callable
static var _sections := {}
static var _open := {}

static func begin(section: StringName) -> void:
	_open[section] = Time.get_ticks_usec()

static func end(section: StringName) -> void:
	_sections[section] = _sections.get(section, 0) + Time.get_ticks_usec() - _open[section]

var _rows: Array[Dictionary] = []
var _last_usec := 0
var _last_physics := 0
var _watchdog := Timer.new()

func _ready() -> void:
	_last_usec = Time.get_ticks_usec()
	_last_physics = Engine.get_physics_frames()
	_apply_variant()
	RenderingServer.frame_post_draw.connect(_on_frame_post_draw)
	_watchdog.wait_time = 0.5
	_watchdog.timeout.connect(_check_stall)
	add_child(_watchdog)
	_watchdog.start()

func _apply_variant() -> void:
	if ab_switch.is_valid():
		ab_switch.call(_rows.size() % 2 == 1)

func _on_frame_post_draw() -> void:
	var now := Time.get_ticks_usec()
	var physics := Engine.get_physics_frames()
	var idx := _rows.size()
	_rows.append({
		"frame": idx,
		"interval_usec": now - _last_usec,
		"physics_ticks": physics - _last_physics,
		"draw_calls": Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
		"focused": DisplayServer.window_is_focused(),
		"can_draw": DisplayServer.window_can_draw(),
		"variant": ("new" if idx % 2 == 1 else "old") if ab_switch.is_valid() else "",
		"sections": _sections.duplicate(),
	})
	_sections.clear()
	_last_usec = now
	_last_physics = physics
	if _rows.size() >= frame_limit:
		_finish(0)
	else:
		_apply_variant()

func _check_stall() -> void:
	if Time.get_ticks_usec() - _last_usec >= int(stall_timeout_sec * 1_000_000):
		_finish(2)

func _finish(exit_code: int) -> void:
	RenderingServer.frame_post_draw.disconnect(_on_frame_post_draw)
	_watchdog.stop()
	var f := FileAccess.open(output_path, FileAccess.WRITE)
	f.store_string(JSON.stringify({"complete": exit_code == 0, "requested": frame_limit, "rows": _rows}))
	f.close()
	get_tree().quit(exit_code)
```

> Supports multiple accumulations per section per frame; not thread-safe and does not support recursive nesting of the same section name.

### 4.2 Web / Three.js / Cocos Creator 3.x

- `rAF` delta `performance.now() * 1000` -> `interval_usec`; `document.visibilityState === "visible"` / `hasFocus()` -> `can_draw` / `focused`.
- Three.js: `renderer.info.render.calls`; Cocos: `director.root.device.numDrawCalls`.
- Toggle `variant` by `frame % 2` at the top of `rAF`; attach `PerformanceObserver({ type: "longtask", buffered: true })` to separate main-thread stalls from GPU cost.

### 4.3 Unity (C#)

- Record `Stopwatch.GetTimestamp()` into a pre-allocated `Sample[]` array and serialize JSON only at the end to avoid probe-induced GC.
- Separate main-thread time from `FrameTimingManager` GPU frame time; check `Shader.WarmupAllShaders` / `ShaderVariantCollection` on first-combat hitches.
