extends SceneTree
## Standalone Godot 4 launcher. Captures the main window without editing the project.
## godot --path GAME --script /absolute/path/godot_probe.gd -- --probe-out=/tmp/run.json

var _path := ""
var _scene_path: String
var _requested := 300
var _rows: Array[Dictionary] = []
var _last_usec := 0
var _last_ticks := 0
var _viewport: RID


func _initialize() -> void:
	_scene_path = ProjectSettings.get_setting("application/run/main_scene")
	for arg: String in OS.get_cmdline_user_args():
		if arg.begins_with("--probe-out="):
			_path = arg.trim_prefix("--probe-out=")
		elif arg.begins_with("--probe-frames="):
			_requested = arg.trim_prefix("--probe-frames=").to_int()
		elif arg.begins_with("--probe-scene="):
			_scene_path = arg.trim_prefix("--probe-scene=")
	if _path.is_empty() or _requested <= 0 or DisplayServer.get_name() == "headless":
		printerr("[FIX] Use a real window, --probe-out=PATH and a positive --probe-frames=N.")
		quit(2)
		return
	if FileAccess.file_exists(_path):
		printerr("[FIX] Choose an unused probe output path.")
		quit(2)
		return
	_start.call_deferred()


func _start() -> void:
	var scene := load(_scene_path) as PackedScene
	if scene == null:
		printerr("[FIX] Import the project and set its main scene.")
		quit(2)
		return
	var game := scene.instantiate()
	root.add_child(game)
	current_scene = game
	if "--probe-focus" in OS.get_cmdline_user_args():
		root.grab_focus()
	_viewport = root.get_viewport_rid()
	RenderingServer.viewport_set_measure_render_time(_viewport, true)
	RenderingServer.frame_post_draw.connect(_after_draw)
	_last_usec = Time.get_ticks_usec()
	_last_ticks = Engine.get_physics_frames()
	var watchdog := Timer.new()
	watchdog.ignore_time_scale = true
	watchdog.process_mode = Node.PROCESS_MODE_ALWAYS
	root.add_child(watchdog)
	watchdog.timeout.connect(func() -> void:
		if Time.get_ticks_usec() - _last_usec > 10000000:
			_finish(false)
	)
	watchdog.start(1.0)


func _after_draw() -> void:
	var now := Time.get_ticks_usec()
	var ticks := Engine.get_physics_frames()
	var row := {
		"frame": _rows.size(), "interval_usec": now - _last_usec,
		"physics_ticks": ticks - _last_ticks, "fps_cap": Engine.max_fps,
		"focused": DisplayServer.window_is_focused(), "can_draw": DisplayServer.window_can_draw(),
		"draw_calls": Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME),
		"render_cpu_usec": RenderingServer.viewport_get_measured_render_time_cpu(_viewport) * 1000.0,
		"render_gpu_usec": RenderingServer.viewport_get_measured_render_time_gpu(_viewport) * 1000.0,
	}
	# Optional instrumentation on the main scene. The project owns phase and section labels.
	if current_scene != null and current_scene.has_method("frame_probe_metrics"):
		row.merge(current_scene.call("frame_probe_metrics"))
	_rows.append(row)
	_last_usec = now
	_last_ticks = ticks
	if _rows.size() >= _requested:
		_finish(true)


func _finish(complete: bool) -> void:
	RenderingServer.frame_post_draw.disconnect(_after_draw)
	RenderingServer.viewport_set_measure_render_time(_viewport, false)
	var output := FileAccess.open(_path, FileAccess.WRITE)
	if output == null:
		printerr("[FIX] Choose a writable probe output directory.")
		quit(2)
		return
	output.store_string(JSON.stringify({
		"complete": complete, "requested": _requested, "rows": _rows,
		"renderer": RenderingServer.get_current_rendering_driver_name(),
		"device": RenderingServer.get_video_adapter_name(), "size": str(root.size),
	}))
	output.close()
	print("FrameProbe: ", _rows.size(), " frames -> ", _path)
	quit(0 if complete else 2)
