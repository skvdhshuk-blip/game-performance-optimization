"""Summarize and gate FrameProbe JSON: frame intervals, catch-up ticks, window state, and paired A/B.

Usage:
    python3 summarize_frame_probe.py frame_probe.json [--warmup 6] [--budget-ms 16.667]
        [--gate auto|baseline|ab|none] [--min-samples 234] [--min-pairs 30]
        [--min-saving-pct 0.5] [--allow-unfocused] [--require-keep]
    python3 summarize_frame_probe.py --selftest
"""
import argparse, json, math, statistics, sys
from collections import defaultdict


def percentile(values, p):
    ordered = sorted(values)
    idx = max(0, math.ceil(p / 100.0 * len(ordered)) - 1)
    return ordered[min(idx, len(ordered) - 1)]


def to_ms(usec):
    return round(usec / 1000.0, 3)


def match_pairs(rows):
    """Use same-frame controls or adjacent visits to each measured work phase."""
    groups = defaultdict(list)
    for row in rows:
        phase = row.get("phase")
        if not isinstance(phase, str) or not phase.strip():
            raise ValueError("record a nonempty phase (e.g. fft/idle) on every A/B frame")
        groups[phase].append(row)

    within_frame = any("control_sections" in row for row in rows)
    pairs, order = [], []
    for phase, visits in groups.items():
        first = []
        if within_frame:
            for row in visits:
                if row.get("variant") or row.get("first_variant") not in ("old", "new") or row.get("equivalent") is not True:
                    raise ValueError("same-frame comparison requires first_variant and equivalent=true")
                control = row.get("control_sections")
                if not isinstance(control, dict) or control.keys() != row.get("sections", {}).keys() or not all(map(duration, control.values())):
                    raise ValueError("same-frame control timings must match all sections")
                pairs.append(({"sections": control}, row))
                first.append(row["first_variant"] == "old")
        else:
            if len(visits) % 2:
                raise ValueError(f"incomplete pair in phase {phase!r}")
            for a, b in zip(visits[::2], visits[1::2]):
                if {a.get("variant"), b.get("variant")} != {"old", "new"}:
                    raise ValueError(f"unmatched variants in phase {phase!r}")
                if a.get("physics_ticks") != b.get("physics_ticks") or a.get("draw_records") != b.get("draw_records"):
                    raise ValueError(f"workload drift in phase {phase!r} (physics_ticks/draw_records)")
                old_first = a["variant"] == "old"
                first.append(old_first)
                pairs.append((a, b) if old_first else (b, a))
        if len(first) < 2 or abs(first.count(True) - first.count(False)) > 1:
            raise ValueError(f"order bias in phase {phase!r}: old first {sum(first)}/{len(first)}")
        order.extend(first)
    return pairs, order, within_frame


def duration(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def evaluate(data, warmup=6, budget_ms=None, gate="auto", min_samples=234,
             min_pairs=30, min_saving_pct=0.5, allow_unfocused=False, require_keep=False):
    lines, errors = [], []
    all_rows = data.get("rows") if isinstance(data, dict) else None
    if not isinstance(all_rows, list) or warmup < 0 or len(all_rows) <= warmup:
        return [], ["[FIX] Capture rows and discard fewer warmup frames."], 2
    rows = all_rows[warmup:]
    cap = rows[0].get("fps_cap") if isinstance(rows[0], dict) else None
    if budget_ms is None:
        budget_ms = 1000.0 / (cap if duration(cap) and cap > 0 else 60)
    if not duration(budget_ms) or not budget_ms or not duration(min_saving_pct) or min(min_samples, min_pairs) < 1:
        return [], ["[FIX] Use positive budgets/counts and a non-negative saving threshold."], 2
    if data.get("complete") is not True or type(data.get("requested")) is not int or data["requested"] != len(all_rows):
        (lines if gate == "none" else errors).append("[GATE FAILED] Incomplete run. [FIX] Capture exactly the requested frames.")
    if any(not isinstance(r, dict) or not duration(r.get("interval_usec")) or not r["interval_usec"]
           or any(not duration(r[key]) for key in ("physics_ticks", "draw_calls", "draw_records", "fps_cap") if key in r)
           or not isinstance(r.get("sections", {}), dict) or not all(map(duration, r.get("sections", {}).values()))
           for r in rows):
        return [], ["[FIX] Supply positive frame intervals and finite non-negative section times in microseconds."], 2
    has_ab = any(r.get("variant") or "first_variant" in r or "control_sections" in r for r in rows)
    mode = ("ab" if has_ab else "baseline") if gate == "auto" else gate
    if mode != "none":
        if any(type(r.get("frame")) is not int or r["frame"] != rows[0]["frame"] + i for i, r in enumerate(rows)):
            errors.append("[FIX] Record consecutive integer frame IDs without gaps or duplicates.")
        if any(r.get("fps_cap") != rows[0].get("fps_cap") or r.get("mode") != rows[0].get("mode") for r in rows):
            errors.append("[FIX] Separate different FPS caps and desktop modes into independent runs.")
        if any(type(r.get("focused")) is not bool or type(r.get("can_draw")) is not bool for r in rows):
            errors.append("[FIX] Record focused and can_draw on every frame.")
        if mode == "baseline" and has_ab:
            errors.append("[FIX] Use --gate ab for mixed variants.")
    if require_keep and mode != "ab":
        errors.append("[FIX] --require-keep needs an A/B capture.")
    intervals = [r["interval_usec"] for r in rows]
    lines.append(f"Warm samples: {len(rows)} (discarded first {warmup}) | Frame interval ms: "
                 f"P50 {to_ms(statistics.median(intervals))} / P95 {to_ms(percentile(intervals, 95))} / "
                 f"P99 {to_ms(percentile(intervals, 99))} / Max {to_ms(max(intervals))}")
    over_budget = sum(v > budget_ms * 1500.0 for v in intervals)
    lines.append(f"Frames > 1.5x budget ({budget_ms * 1.5:.2f} ms): {over_budget}/{len(rows)}")

    catchup_frames = 0
    if "physics_ticks" in rows[0]:
        zero_ticks = sum(r.get("physics_ticks", 0) == 0 for r in rows)
        catchup_frames = sum(r.get("physics_ticks", 0) >= 2 for r in rows)
        lines.append(f"Tick distribution: 0-tick frames = {zero_ticks}, >=2-tick frames = {catchup_frames}")

    dropped_usec, dropped_sec = data.get("dropped_catchup_usec", 0), data.get("dropped_catchup_sec", 0)
    if not duration(dropped_usec) or not duration(dropped_sec):
        return lines, ["[FIX] Supply non-negative dropped time."], 2
    if dropped_usec > 0 or dropped_sec > 0:
        if mode == "ab":
            errors.append("[FIX] A/B cannot attribute speedups with dropped simulation time.")
        lines.append(f"[WARN] Catch-up / slow-motion check: >=2-tick={catchup_frames}, "
                     f"dropped_catchup_usec={dropped_usec}, dropped_catchup_sec={dropped_sec}. "
                     "Do not report catch-up clamping or slow-motion as compute speedup.")

    unfocused = not_drawable = 0
    if any("focused" in r or "can_draw" in r for r in rows):
        unfocused = sum(not r.get("focused", True) for r in rows)
        not_drawable = sum(not r.get("can_draw", True) for r in rows)
        lines.append(f"Window state: unfocused = {unfocused}, can_draw=false = {not_drawable}")

    if "draw_calls" in rows[0]:
        dcs = [r["draw_calls"] for r in rows if "draw_calls" in r]
        lines.append(f"GPU draw_calls range: {min(dcs)} ~ {max(dcs)} (median {statistics.median(dcs)})")
    if "draw_records" in rows[0]:
        drs = [r["draw_records"] for r in rows if "draw_records" in r]
        lines.append(f"CPU draw_records range: {min(drs)} ~ {max(drs)} (median {statistics.median(drs)})")

    for key in ("render_cpu_usec", "render_gpu_usec"):
        if any(key in row for row in rows):
            values = [row[key] for row in rows if duration(row.get(key)) and row[key] > 0]
            if values:
                lines.append(f"{key} ({len(values)}/{len(rows)} positive readings): "
                             f"P50 {to_ms(statistics.median(values))} / P95 {to_ms(percentile(values, 95))} ms")
            else:
                lines.append(f"[WARN] {key} unavailable. Use the platform profiler.")
    if gate != "none":
        if not_drawable > 0 or (unfocused > 0 and (not allow_unfocused or mode == "ab")):
            errors.append(f"[GATE FAILED] Window lost focus ({unfocused}) or can_draw=false ({not_drawable}).\n"
                          "  -> [FIX] Capture in a real focused foreground window (pass --allow-unfocused only to inspect background throttling).")
        if mode == "ab" and warmup % 2 != 0 and "control_sections" not in rows[0]:
            errors.append(f"[GATE FAILED] Odd --warmup ({warmup}) misaligns (old, new) frame pairs.\n"
                          "  -> [FIX] Pass an even --warmup (e.g. --warmup 6).")

    section_names = sorted(set().union(*(r.get("sections", {}).keys() for r in rows)))
    if section_names:
        lines.append("\nSection medians (ms):")
        for name in section_names:
            vals = [r["sections"][name] for r in rows if name in r.get("sections", {})]
            if len(vals) != len(rows) and mode == "ab":
                errors.append(f"[FIX] Missing section {name!r}. Never impute zero for missing samples.")
            lines.append(f"  - {name} ({len(vals)}/{len(rows)}): P50 {to_ms(statistics.median(vals))} / P95 {to_ms(percentile(vals, 95))} / Max {to_ms(max(vals))}")

    if mode == "baseline" and len(rows) < min_samples:
        errors.append(f"[GATE FAILED] Only {len(rows)} warm frames (< {min_samples}). [FIX] Capture more frames.")
    if mode == "ab":
        if not section_names:
            errors.append("[FIX] Record at least one directly affected section.")
        try:
            pairs, order, within_frame = match_pairs(rows)
            if len(pairs) < min_pairs:
                errors.append(f"[FIX] Capture at least {min_pairs} complete pairs.")
        except (ValueError, TypeError) as exc:
            errors.append(f"[GATE FAILED] {exc}. [FIX] After warmup alternate AB/BA within each measured phase.")
    if errors or mode != "ab":
        return lines, errors, 2 if errors else 0

    keep_count = revert_count = 0
    min_saving_ms = budget_ms * (min_saving_pct / 100.0)
    lines.append(f"\nPhase-matched A/B: {len(pairs)} pairs, old first {sum(order)}, new first {len(order)-sum(order)}. "
                 f"Budget floor = {min_saving_ms:.3f} ms ({min_saving_pct}%).")
    interval_wins = 0
    metrics = [f"sections.{name}" for name in section_names]
    if not within_frame:
        metrics.insert(0, "interval_usec")
        interval_med_new = to_ms(statistics.median(n["interval_usec"] for _, n in pairs))
    for metric in metrics:
        def get_val(row, m=metric):
            return row["sections"][m[9:]] if m.startswith("sections.") else row[m]
        old_vals, new_vals = [get_val(o) for o, _ in pairs], [get_val(n) for _, n in pairs]
        diffs = [o - n for o, n in zip(old_vals, new_vals)]
        wins, med_saving, verdict = sum(d > 0 for d in diffs), to_ms(statistics.median(diffs)), ""
        if metric == "interval_usec":
            interval_wins = wins
        else:
            win_hi, win_lo = math.ceil(len(pairs) * 0.80), math.ceil(len(pairs) * 0.60)
            by_order = [statistics.median(d for d, first in zip(diffs, order) if first == flag)
                        for flag in (True, False)]
            lines.append(f"  {metric} savings ms by order: old-first {to_ms(by_order[0])}, new-first {to_ms(by_order[1])}")
            phases = defaultdict(list)
            for (_, row), diff in zip(pairs, diffs):
                phases[row["phase"]].append(diff)
            by_phase = [statistics.median(values) for values in phases.values()]
            for phase, changes in phases.items():
                lines.append(f"  {phase} ({len(changes)} pairs): median saving {to_ms(statistics.median(changes))} ms")
            if min(by_phase) < 0 < max(by_phase):
                verdict = " [VERDICT: INCONCLUSIVE — regression in one phase]"
            elif min(by_order) <= 0 < max(by_order):
                verdict = " [VERDICT: INCONCLUSIVE — depends on execution order]"
            elif wins >= win_hi and statistics.median(diffs) >= min_saving_ms * 1000:
                verdict, keep_count = " [VERDICT: KEEP]", keep_count + 1
            elif wins >= win_hi and 0 < statistics.median(diffs) < min_saving_ms * 1000:
                verdict, revert_count = f" [VERDICT: REVERT — micro-saving < {min_saving_pct}% frame budget; move upstream]", revert_count + 1
            elif med_saving <= 0 or wins <= win_lo:
                verdict, revert_count = " [VERDICT: REVERT — noise or regression]", revert_count + 1
            else:
                verdict = " [VERDICT: INCONCLUSIVE]"
        lines.append(f"  {metric}: old/new median {to_ms(statistics.median(old_vals))} -> {to_ms(statistics.median(new_vals))} ms | "
                     f"paired savings {med_saving} ms | new faster {wins}/{len(pairs)}{verdict}")

    if not within_frame and keep_count > 0 and abs(interval_med_new - budget_ms) <= budget_ms * 0.06 and interval_wins < math.ceil(len(pairs) * 0.80):
        lines.append(f"[NOTE] VSync masking detected: section is KEEP while frame interval stays pinned "
                     f"near {budget_ms:.2f} ms ({interval_wins}/{len(pairs)} wins). Judge causality by the direct section.")

    if require_keep and keep_count != len(section_names):
        return lines, [f"[GATE FAILED] --require-keep failed (keep={keep_count}, revert={revert_count}).\n"
                       "  -> [FIX] Revert non-winning changes or move upstream to a larger bottleneck."], 3
    return lines, [], 0


def make_ab_data(total=90, old_sec=5000, new_sec=1200, old_iv=16700, new_iv=16660,
                 complete=True, focused=True, requested=None):
    rows = [{"frame": i, "phase": "steady", "interval_usec": new_iv if i % 4 in (0, 3) else old_iv, "physics_ticks": 1,
             "draw_calls": 10 if i % 4 in (0, 3) else 40, "draw_records": 350, "focused": focused, "can_draw": True,
             "variant": "new" if i % 4 in (0, 3) else "old", "sections": {"submit": new_sec if i % 4 in (0, 3) else old_sec}}
            for i in range(total)]
    return {"complete": complete, "requested": requested if requested is not None else total, "rows": rows}


def run_selftest():
    out, err, rc = evaluate(make_ab_data(new_iv=16660, old_iv=16660), require_keep=True)
    assert rc == 0 and any("[VERDICT: KEEP]" in l for l in out) and any("VSync masking" in l for l in out), (out, err, rc)
    out, err, rc = evaluate(make_ab_data(old_sec=1000, new_sec=960), require_keep=True)
    assert rc == 3 and any("micro-saving" in l for l in out), (out, err, rc)
    _, err, rc = evaluate(make_ab_data(total=40, requested=90, complete=False))
    assert rc == 2 and any("Incomplete run" in e for e in err), (err, rc)
    _, err, rc = evaluate(make_ab_data(focused=False))
    assert rc == 2 and any("lost focus" in e for e in err), (err, rc)
    _, err, rc = evaluate(make_ab_data(), warmup=5)
    assert rc == 2 and any("Odd --warmup" in e for e in err), (err, rc)
    base = make_ab_data(total=100)
    for r in base["rows"]:
        r["variant"] = ""
    _, err, rc = evaluate(base)
    assert rc == 2 and any("warm frames" in e for e in err), (err, rc)
    samples = make_ab_data()
    for i, row in enumerate(samples["rows"]):
        row.update(phase="fft" if i % 2 else "idle", variant="new" if i % 2 else "old")
    for shift in (0, 1):
        for i, row in enumerate(samples["rows"]):
            row["sections"]["submit"] = 300 if (i + shift) % 2 else 100
        out, _, rc = evaluate(samples, require_keep=True)
        assert rc == 2 and not any("VERDICT" in line for line in out)
    for i, row in enumerate(samples["rows"]):
        del row["variant"]
        row.update(first_variant="old" if i % 4 < 2 else "new", equivalent=True, control_sections={"submit": 600})
    assert evaluate(samples, require_keep=True)[2] == 0
    samples["rows"][-1]["equivalent"] = False
    assert evaluate(samples, require_keep=True)[2] == 2
    capped = make_ab_data(old_sec=1100, new_sec=1000)
    for row in capped["rows"]:
        row["fps_cap"] = 30
    assert evaluate(capped, require_keep=True)[2] == 3
    capped["rows"][-1]["fps_cap"] = 60
    assert evaluate(capped, require_keep=True)[2] == 2
    print("summarize_frame_probe.py selftest: PASS")


def main():
    parser = argparse.ArgumentParser(description="Summarize and gate FrameProbe JSON.")
    parser.add_argument("path", nargs="?", help="Path to FrameProbe JSON file.")
    parser.add_argument("--warmup", type=int, default=6, help="Leading warmup frames to discard (even for A/B). Default: 6.")
    parser.add_argument("--budget-ms", type=float, help="Target frame budget in ms. Defaults to the recorded FPS cap or 60 Hz.")
    parser.add_argument("--gate", choices=["auto", "baseline", "ab", "none"], default="auto", help="Gate mode. Default: auto.")
    parser.add_argument("--min-samples", type=int, default=234, help="Min warm frames for baseline gate. Default: 234.")
    parser.add_argument("--min-pairs", type=int, default=30, help="Min aligned pairs for A/B gate. Default: 30.")
    parser.add_argument("--min-saving-pct", type=float, default=0.5, help="Min saving %% of frame budget for KEEP. Default: 0.5.")
    parser.add_argument("--allow-unfocused", action="store_true", help="Do not fail on unfocused/not-drawable frames.")
    parser.add_argument("--require-keep", action="store_true", help="Exit 3 in A/B mode unless every measured section is KEEP.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in gate assertions.")
    args = parser.parse_args()
    if args.selftest:
        run_selftest()
        return
    if not args.path:
        parser.error("path is required unless --selftest is given")
    try:
        with open(args.path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError) as exc:
        parser.error(f"[FIX] Supply a readable FrameProbe JSON file: {exc}")
    out, err, rc = evaluate(data, args.warmup, args.budget_ms, args.gate, args.min_samples,
                            args.min_pairs, args.min_saving_pct, args.allow_unfocused, args.require_keep)
    if out:
        print("\n".join(out))
    if err:
        print("\n".join(err), file=sys.stderr)
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
