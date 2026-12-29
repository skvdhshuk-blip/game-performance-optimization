# 测量口径、配对 A/B 与跨引擎探针接入

本文是 `game-performance-optimization` Skill 的测量与验证手册。**所有归因结论必须写明证据类型**，不得把弱证据写成强证据。

## 1. 核心术语与证据强弱分级

| 证据类型 | 定义 | 能否用于因果归因 |
|---|---|---|
| **相邻帧配对 A/B** | 同一次真实运行里，偶数帧走旧路径、奇数帧走新路径，`(旧, 新)` 两两配对 | **强证据（客户端首选）** |
| **同负载回环压测 A/B** | 同一本机回环/隔离环境、相同机器人数量与指令曲线，切换单一开关或二进制 | **强证据（服务端首选）** |
| **独立运行（基线/复测）** | 不切换实现的完整真实运行，采集 P50 / P95 / P99 / Max | 仅描述当次体验，**不做归因** |
| **微基准** | 隔离循环测单个函数或算子 | 仅验证局部算子，**不能推导整帧 FPS** |
| **脚本 Profiler 快照** | 采样器定期抓取调用栈 | **仅排热点顺序**，不可与无采样帧耗时对比 |

关键口径约束：

- **配对节省** = `median(old_i - new_i)`（逐对相减再取中位数），**不等于** `median(old) - median(new)`。
- **胜率** = 新实现更快的对数 / 总对数（例如 `42/42`）。42 对中 `20~24/42` 视为纯噪声。
- **热样本** = 丢弃开头 N 个热身呈现后的样本（A/B 时 N 必须是偶数，如 6）。
- **分位数算法固定**：前后对比必须使用同一个汇总脚本（`scripts/summarize_frame_probe.py` 采用最近秩法），避免不同算法造成假差值。
- **追帧积压（dropped catch-up）**：超出追帧预算而被丢弃的墙钟时间；非零代表逻辑在慢放，不是算力提升。

## 2. 七大测量陷阱清单

| 陷阱 | 典型现象 | 规避动作 |
|---|---|---|
| **单步测试掩盖追帧螺旋** | 手动单步调试看似流畅；真实主循环每帧补算 7~9 个 tick，帧间隔飙升到秒级 | 永远测真实主循环，统计 `0-tick` 与 `>=2-tick` 分布 |
| **窗口不可绘制 / 后台失焦** | 连续数秒无新呈现但逻辑空跑；或失焦导致 OS 限频，帧耗时虚高 | 记录焦点与 `can_draw`，挂约 5 秒停帧看门狗 |
| **残留后台进程抢 CPU** | 多个遗留测试/游戏进程暗中占用 10%+ CPU，污染多轮 A/B | 每次测量前先清理同名残留进程 |
| **Profiler 自身开销污染** | 开启脚本采样器自身带来约数毫秒开销，导致误判优化收益 | Profiler 只排热点名次，量化一律关掉采样器 |
| **VSync 掩盖局部收益** | 60Hz VSync 将整帧钉在 16.67 ms，局部段 `42/42` 大幅提速但整帧仅 `25/42` | 因果判定看直接受影响的分段；必要时记录 CPU 工作时间与 draw 记录数 |
| **引擎异常计数器与内存误读** | 纹理内存监视器溢出（如 `1.84e19`）、把 RSS 当显存、未查 pipeline 编译计数器就断言运行期编译 | 异常计数器不作泄漏证据；先核实编译计数器热身后增量 |
| **GDI `BitBlt` 轮流截屏测端到端呈现延迟** | `BitBlt` 读不到桌面合成器（DWM）实际合成画面，且双窗口轮流截屏自带固定先后偏差，误差大于几毫秒的真实差距 | 跨渲染栈测“按键到上屏”必须使用同帧桌面合成复制（如 DXGI Desktop Duplication，取 QPC present 时间戳） |

## 3. 客户端基线与 A/B 执行清单

### 3.1 基线 run（不少于 240 个呈现）

1. 关闭无关游戏与测试进程，使用正常前台窗口（**非 headless**）。
2. 请求 `>= 240` 次呈现，丢弃前 6 次热身帧。
3. 报告必须含：
   - 帧间隔 `P50 / P95 / P99 / Max` 与超过 `1.5x` 预算的帧数；
   - `0-tick` 帧数、`>=2-tick` 帧数、追帧积压秒数；
   - 失焦帧数与 `can_draw=false` 帧数；
   - GPU `draw_calls` 与 CPU `draw_records` 范围。
4. 触发看门狗停帧（非零退出码 / `complete=false`）时保留日志查根因，**禁止混入正常基线**。

### 3.2 相邻帧配对 A/B（90 帧 → 42 对）

1. 保持同一个进程、同一个场景与镜头，偶数帧走旧实现、奇数帧走新实现。
2. 对**直接受影响的代码段**单独包 `begin(section)` / `end(section)`。
3. 丢弃前 6 帧，用 `python3 scripts/summarize_frame_probe.py ab.json --warmup 6` 汇总。
4. **draw 记录数差异较大时**：额外按“每条 draw 记录耗时”归一化，或筛选 draw 数一致的配对子集。
5. 保留标准：直接分段配对节省明显、胜率高（建议 `>= 34/42`）、且隔离基准无退化。满足任一撤回条件（节省近 0、胜率 `<= ~25/42`、引入专用 API 但收益 `< 0.5%` 帧预算、基准变慢）即刻回退。

## 4. 各引擎轻量探针接入方式

输出统一 JSON 结构即可直接喂给 `scripts/summarize_frame_probe.py`：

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

### 4.1 Godot 4（GDScript `FrameProbe`）

在诊断场景挂临时节点，收口后移除：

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

> 注：同名分段支持单帧内多次累加，不支持同名递归嵌套，也非线程安全；完全阻塞事件循环时看门狗不会触发。

### 4.2 Web / Three.js / Cocos Creator 3.x

- 用 `requestAnimationFrame` 记录相邻 `performance.now() * 1000` 得到 `interval_usec`。
- 用 `document.visibilityState === "visible"` 和 `document.hasFocus()` 映射 `can_draw` 与 `focused`。
- 渲染批次：Three.js 读 `renderer.info.render.calls`（关闭 `autoReset` 时手工 reset）；Cocos 读 `director.root.device.numDrawCalls`（不同小版本以引擎面板统计为准）。
- 配对 A/B 在 `rAF` 顶部按 `frame % 2` 切换开关，并用 `performance.now()` 包裹直接分段写入 `sections`。
- 警惕浏览器长任务：可同时挂载 `PerformanceObserver({ type: "longtask", buffered: true })` 识别主线程 JS/WASM/GC 抖动，与 GPU 瓶颈区分开。

### 4.3 Unity（C#）

- 用 `Stopwatch.GetTimestamp()` 算微秒级帧间隔与分段耗时，避免 `GC.Alloc`。
- 预先分配固定长度 `Sample[]` 数组存放 240/90 帧数据，跑完再统一序列化为 JSON，防止采样逻辑自身触发 GC。
- 区分主线程耗时与 `FrameTimingManager` 报告的 GPU 帧耗时；首次进战斗卡顿时检查 `Shader.WarmupAllShaders` 或 `ShaderVariantCollection` 状态。
