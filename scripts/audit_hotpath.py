"""Static hot-path anti-pattern checker for game clients and authoritative servers.

Usage:
    python3 audit_hotpath.py [path] [--fail-on-hits]
    python3 audit_hotpath.py --diff [REV] [--fail-on-hits]
    python3 audit_hotpath.py --selftest
"""
import argparse, os, re, subprocess, sys

SKIP_DIRS = {".git", "node_modules", "target", "dist", "build", ".godot", "Library", "Temp", "__pycache__", ".venv"}

RULES = [
    ("GPU004", {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".inl", ".mm"},
     re.compile(r"\b(?:glFinish|glReadPixels|vkDeviceWaitIdle|vkQueueWaitIdle|cudaDeviceSynchronize)\s*\("), None,
     "Check the native call stack and GPU timeline for per-frame waits or readbacks. Preserve required resource lifetime fences and verify whether reads are already asynchronous."),
    ("GPU005", {".gd"}, re.compile(r"\.(?:texture|buffer)_get_data(?:_async)?\s*\("), None,
     "Measure readback bytes, rate and callback latency. Async reads can overlap work. Keep CPU/GPU parity and stop redundant requests when hidden."),
    ("GPU001", {".gd", ".ts", ".tsx", ".js", ".cs"},
     re.compile(r"\.get_image\s*\(|\breadPixels\s*\(|\b(?:ReadPixels|GetPixels|GetPixels32)\s*\("), None,
     "Keep base + mask as GPU textures and composite in a Fragment Shader; for offline video export use a 3-slot WebGL2 PIXEL_PACK_BUFFER async ring + GPU YUV420P shader."),
    ("GPU002", {".gd"}, re.compile(r"\bnotify_runtime_tile_data_update\s*\("), None,
     "Drive tile animation via atlas UV/phase uniform in a CanvasItem Shader; diff-update only changed cells."),
    ("GPU003", {".gd"},
     re.compile(r"\b(?:ImageTexture\.create_from_image|ArrayMesh\.new|ShaderMaterial\.new)\s*\("), "gd_loop",
     "Allocate GPU meshes/textures/materials and cache component references once at load/_ready; update dirty regions (update_layer / blit_rect) or dirty-checked uniforms in the frame loop."),
    ("GPU003", {".cs"},
     re.compile(r"\b(?:GetComponent\s*<|FindObjectOfType\b|FindFirstObjectByType\b|Camera\.main\b|new\s+Material\s*\()"), "cs_loop",
     "Allocate GPU meshes/textures/materials and cache component references once at load/Awake; update dirty regions or dirty-checked uniforms in the frame loop."),
    ("HUD001", {".tsx", ".jsx", ".css", ".scss", ".vue", ".svelte"},
     re.compile(r"backdrop-blur|backdrop-filter\s*:\s*blur"), None,
     "Stacked backdrop-blur over WebGL or blurred backgrounds triggers multi-pass GPU offscreen readbacks; replace with opaque/tinted surfaces and merge HUD indicators into 1 opaque Canvas per region."),
    ("NET001", {".ts", ".tsx", ".js", ".jsx"}, re.compile(r"\bsetInterval\s*\([^,]+,\s*[0-8]\s*\)"), None,
     "Replace <=8ms polling intervals (hundreds of timer wakeups/s on low-core CPUs) with exact next-deadline setTimeout wakeups or post-frame callbacks."),
    ("SRV001", {".go"}, re.compile(r"\bcontext\.WithTimeout\s*\("), "go_tick",
     "Never hard-cancel an in-flight finite authoritative tick (amplifies jitter via cancel->rollback->retry); log budget histogram warnings instead and bound scripts with separate step/gas caps."),
]

SUPPORTED = set().union(*(rule[1] for rule in RULES))

GD_FUNC_RE = re.compile(r"^func\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
CS_FUNC_RE = re.compile(r"\b(?:void|IEnumerator)\s+(Update|LateUpdate|FixedUpdate)\s*\(")
GO_FUNC_RE = re.compile(r"^func\s+(?:\([^)]*\)\s*)?([A-Za-z_][A-Za-z0-9_]*)\s*\(")
COMMENT_RE = re.compile(r"^\s*(?://|#|--|/\*|\*)")


def strip_inline_comment(line, ext):
    if ext in {".gd", ".py"}:
        return line.split("#", 1)[0]
    if ext in SUPPORTED:
        idx = line.find("//")
        if idx >= 0 and "http://" not in line[:idx + 2] and "https://" not in line[:idx + 2]:
            return line[:idx]
    return line


def is_test_path(rel_path):
    norm = rel_path.replace("\\", "/")
    base, parts = os.path.basename(norm), norm.split("/")
    return ("tests" in parts or "__tests__" in parts or base.startswith("test_")
            or base.endswith("_test.go") or ".test." in base or ".spec." in base)


def track_brace_scope(line, key, depth_key, enter_key, state, match_fn):
    if match_fn(line):
        state[key] = True
        state[depth_key] = line.count("{") - line.count("}")
        state[enter_key] = "{" in line
    elif state.get(key):
        state[depth_key] = state.get(depth_key, 0) + line.count("{") - line.count("}")
        if "{" in line:
            state[enter_key] = True
        if state.get(enter_key) and state[depth_key] <= 0:
            state[key] = state[enter_key] = False


def track_scope(line, ext, state):
    if ext == ".gd":
        m = GD_FUNC_RE.match(line)
        if m:
            state["gd_loop"] = m.group(1) in {"_process", "_physics_process"}
        elif line and not line[0].isspace() and not line.startswith(("#", "@")):
            state["gd_loop"] = False
    elif ext == ".cs":
        track_brace_scope(line, "cs_loop", "cs_d", "cs_e", state, CS_FUNC_RE.search)
    elif ext == ".go":
        def is_go_tick(s):
            m = GO_FUNC_RE.match(s)
            return bool(m and re.search(r"(?:Tick|Step|RunTick)$", m.group(1)))
        track_brace_scope(line, "go_tick", "go_d", "go_e", state, is_go_tick)


def scan_lines(rel_path, numbered_lines):
    ext = os.path.splitext(rel_path)[1].lower()
    active = [r for r in RULES if ext in r[1]]
    if not active:
        return []
    hits, state = [], {}
    for lineno, raw in numbered_lines:
        track_scope(raw, ext, state)
        if COMMENT_RE.match(raw):
            continue
        code = strip_inline_comment(raw, ext)
        for rid, _, rx, scope, fix in active:
            if (not scope or state.get(scope)) and rx.search(code):
                hits.append((rel_path, lineno, rid, raw.strip()[:140], fix))
    return hits


def scan_file(fp, display_path, coverage):
    ext = os.path.splitext(fp)[1].lower()
    if ext not in SUPPORTED:
        return []
    try:
        with open(fp, "r", encoding="utf-8", errors="ignore") as f:
            results = scan_lines(display_path, enumerate(f, 1))
            coverage.add(display_path)
            return results
    except OSError as exc:
        print(f"[FIX] Check path access: {exc}", file=sys.stderr)
        raise SystemExit(2)


def collect_diff_hits(rev, coverage):
    cmd = ["git", "diff", "-U0"] + ([rev] if rev else [])
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stderr.strip() or "Error: git diff failed.", file=sys.stderr)
        raise SystemExit(2)
    hits, current_file, lineno, buf = [], None, 0, []

    def flush():
        if current_file and buf and not is_test_path(current_file) and os.path.splitext(current_file)[1].lower() in SUPPORTED:
            coverage.add(current_file)
            hits.extend(scan_lines(current_file, buf))

    for line in res.stdout.splitlines():
        if line.startswith("+++ b/"):
            flush()
            current_file, buf = line[6:], []
        elif line.startswith("@@ "):
            m = re.search(r"\+(\d+)", line)
            lineno = int(m.group(1)) if m else 1
        elif line.startswith("+") and not line.startswith("+++"):
            buf.append((lineno, line[1:]))
            lineno += 1
    flush()
    return hits


def collect_path_hits(target, coverage):
    if os.path.isfile(target):
        return scan_file(target, target, coverage)
    if not os.path.exists(target):
        print(f"Error: path not found: {target}", file=sys.stderr)
        raise SystemExit(2)
    hits = []
    for root, dirs, files in os.walk(target):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
        for fn in sorted(files):
            fp = os.path.join(root, fn)
            rel = os.path.relpath(fp, target)
            if not is_test_path(rel):
                hits.extend(scan_file(fp, os.path.join(target, rel) if target != "." else rel, coverage))
    return hits


def run_selftest():
    samples = [
        ("a.gd", [(1, "var img = tex.get_image()")], {"GPU001"}),
        ("b.gd", [(1, "layer.notify_runtime_tile_data_update()")], {"GPU002"}),
        ("c.gd", [(1, "func _ready():"), (2, "    var m = ArrayMesh.new()"),
                  (3, "func _process(delta):"), (4, "    var t = ImageTexture.create_from_image(img)")], {"GPU003"}),
        ("d.cs", [(1, "void Awake() { rb = GetComponent<Rigidbody>(); }"),
                  (2, "void Update() { var c = Camera.main; }")], {"GPU003"}),
        ("e.tsx", [(1, '<div className="backdrop-blur-md" />')], {"HUD001"}),
        ("f.ts", [(1, "setInterval(pollNet, 5);"), (2, "setInterval(slow, 1000);")], {"NET001"}),
        ("g.go", [(1, "func (r *Room) RunTick() {"),
                  (2, "    ctx, cancel := context.WithTimeout(bg, 50*time.Millisecond)"), (3, "}")], {"SRV001"}),
        ("h.gd", [(1, "# tex.get_image() commented out")], set()),
        ("gpu.cpp", [(1, "glFinish();")], {"GPU004"}),
        ("gpu.hpp", [(1, "int x = 1; // vkDeviceWaitIdle(dev);")], set()),
        ("waves.gd", [(1, "rd.texture_get_data_async(tex, 0, done)")], {"GPU005"}),
    ]
    for name, lines, expected in samples:
        got = {h[2] for h in scan_lines(name, lines)}
        assert got == expected, f"selftest failed for {name}: expected {expected}, got {got}"
    print(f"audit_hotpath.py selftest: PASS ({len(samples)}/{len(samples)} cases)")


def main():
    parser = argparse.ArgumentParser(description="Static hot-path anti-pattern scanner for game code.")
    parser.add_argument("path", nargs="?", default=".", help="File or directory to scan (default: .)")
    parser.add_argument("--diff", nargs="?", const="", default=None, metavar="REV",
                        help="Scan only added lines in `git diff [REV]`.")
    parser.add_argument("--fail-on-hits", action="store_true", help="Exit 1 when any hit is found.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in rule assertions.")
    args = parser.parse_args()
    if args.selftest:
        run_selftest()
        return
    coverage = set()
    hits = collect_diff_hits(args.diff, coverage) if args.diff is not None else collect_path_hits(args.path, coverage)
    if not coverage:
        print("[SKIPPED] No supported source files or added lines. [FIX] Check the target or use a native profiler.")
        return
    extensions = sorted({os.path.splitext(path)[1].lower() for path in coverage})
    print(f"Static rules applied to {len(coverage)} files ({', '.join(extensions)}). Other formats are unassessed.")
    if not hits:
        print("audit_hotpath: 0 candidate hits.")
        return
    for rel, lineno, rule_id, snippet, fix in hits:
        print(f"{rel}:{lineno} [{rule_id}] {snippet}\n  -> [FIX] {fix}")
    print(f"\nFound {len(hits)} candidate hit(s).\n"
          "Note: Static hits are candidates. Multiply unit cost × call frequency/frame; "
          "only pursue fixes >= 0.5% frame budget and verify via summarize_frame_probe.py.")
    if args.fail_on_hits:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
