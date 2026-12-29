# 测量口径、配对 A/B 与探针接入

本文只保留脚本无法自动推断的证据分级、失真陷阱与探针模板；样本完整性、焦点、奇偶对齐、`0.5%` 预算线与 VSync 掩盖告警已由 `scripts/summarize_frame_probe.py` 强制校验。

## 1. 证据强弱分级

| 证据类型 | 定义 | 因果归因 |
|---|---|---|
| **相邻帧配对 A/B** | 同进程内偶帧旧、奇帧新，`(旧, 新)` 配对 | **强（客户端首选）** |
| **同负载回环压测 A/B** | 本机回环/隔离环境、同指令曲线切单一开关 | **强（服务端首选）** |
| **独立运行基线** | 单路径采集 P50 / P95 / P99 / Max | 仅描述体验，不做归因 |
| **微基准** | 隔离循环测单函数 | 仅测算子，不推导 FPS |
| **Profiler 快照** | 采样器抓取调用栈 | 仅排热点顺序 |

口径约束：`配对节省 = median(old_i - new_i)`（≠ `median(old) - median(new)`）；分位数统一最近秩法；`dropped_catchup > 0` 代表过载慢放而非算力提升。

## 2. 七大测量陷阱

| 陷阱 | 典型现象 | 规避 |
|---|---|---|
| **单步测试掩盖追帧螺旋** | 单步流畅，真实主循环每帧补算 7~9 tick 掉到秒级 | 测真实主循环，看 `0-tick / >=2-tick` 分布 |
| **失焦 / 不可绘制** | 后台限频或停帧空跑 | 前台运行，`summarize_frame_probe.py` 自动拦截 |
| **残留后台进程抢 CPU** | 旧测试进程吃 10%+ CPU 污染多轮 A/B | 测前清理同名残留进程 |
| **Profiler 自身开销** | 脚本采样自带数 ms 开销 | Profiler 只排顺序，定量必关采样器 |
| **VSync 掩盖局部收益** | 60Hz 钉死整帧，分段 `42/42` 快但整帧 `25/42` | 看直接分段（脚本自动输出 VSync 提示） |
| **异常计数器 / 内存误读** | 显存监视器溢出、把 RSS 当显存、未查管线编译计数 | 核实计数器热身后增量 |
| **GDI `BitBlt` 轮流截屏测端到端延迟** | 读不到 DWM 合成帧且双窗轮流截自带偏差 | 跨渲染栈测按键到上屏必用 DXGI Desktop Duplication |

## 3. 门禁调用

```bash
# 基线（>=240 帧，丢前 6 帧热身 -> >=234 热样本）
python3 scripts/summarize_frame_probe.py baseline.json --warmup 6 --budget-ms 16.667

# 相邻帧配对 A/B（>=90 帧 -> 42 对；严格模式要求 >=1 段 KEEP 且 0 REVERT）
python3 scripts/summarize_frame_probe.py ab.json --warmup 6 --budget-ms 16.667 --require-keep
```

若脚本提示 `draw_records drift`，先按单条记录耗时归一化或筛选 `draw_records` 一致的子集再归因。

## 4. 探针 JSON 与引擎接入

统一格式：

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

### 4.1 Godot 4（GDScript，收口后移除）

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

> 同名分段支持帧内累加，不支持同名嵌套递归或多线程。

### 4.2 Web / Three.js / Cocos Creator 3.x

- `rAF` 间隔 `performance.now() * 1000` → `interval_usec`；`document.visibilityState === "visible"` / `hasFocus()` → `can_draw` / `focused`。
- Three.js：`renderer.info.render.calls`；Cocos：`director.root.device.numDrawCalls`。
- 配对 A/B 在 `rAF` 顶部按 `frame % 2` 切换；挂 `PerformanceObserver({ type: "longtask", buffered: true })` 区分主线程抖动与 GPU。

### 4.3 Unity（C#）

- 用 `Stopwatch.GetTimestamp()` 写入预分配 `Sample[]`，结束再序列化 JSON，防止探针自身触发 GC。
- 区分主线程与 `FrameTimingManager` GPU 耗时；首战卡顿核查 `Shader.WarmupAllShaders` / `ShaderVariantCollection`。
