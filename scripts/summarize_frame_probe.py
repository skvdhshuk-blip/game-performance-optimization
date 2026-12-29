"""Summarize and gate FrameProbe JSON: frame intervals, catch-up ticks, window state, and paired A/B.

Usage:
    python3 summarize_frame_probe.py frame_probe.json [--warmup 6] [--budget-ms 16.667]
        [--gate auto|baseline|ab|none] [--min-samples 234] [--min-pairs 30]
        [--min-saving-pct 0.5] [--allow-unfocused] [--require-keep]
    python3 summarize_frame_probe.py --selftest
"""
import argparse, json, math, statistics, sys


def percentile(values, p):
    ordered = sorted(values)
    idx = max(0, math.ceil(p / 100.0 * len(ordered)) - 1)
    return ordered[min(idx, len(ordered) - 1)]


def to_ms(usec):
    return round(usec / 1000.0, 3)


def evaluate(data, warmup=6, budget_ms=1000.0 / 60.0, gate="auto", min_samples=234,
             min_pairs=30, min_saving_pct=0.5, allow_unfocused=False, require_keep=False):
    lines, errors = [], []
    all_rows = data.get("rows", [])
    complete = data.get("complete", True)
    requested = data.get("requested", len(all_rows))

    if not complete or len(all_rows) < requested:
        msg = (f"[GATE FAILED] Incomplete run: requested {requested} frames, saved {len(all_rows)}. "
               "Investigate stall/exit reason before trusting this sample.\n"
               "  -> [FIX] Fix the stall/crash and re-capture a complete foreground run.")
        (errors if gate != "none" else lines).append(msg)

    rows = all_rows[warmup:]
    if not rows:
        return lines, ["Error: no samples left after discarding warmup frames."], 1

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
        lines.append(f"Tick distribution: 0-tick frames = {zero_ticks}, >=2-tick (catch-up) frames = {catchup_frames}")

    dropped_usec, dropped_sec = data.get("dropped_catchup_usec", 0), data.get("dropped_catchup_sec", 0)
    if catchup_frames > 0 or dropped_usec > 0 or dropped_sec > 0:
        lines.append(f"[WARN] Catch-up / slow-motion check: >=2-tick={catchup_frames}, "
                     f"dropped_catchup_usec={dropped_usec}, dropped_catchup_sec={dropped_sec}. "
                     "Do not report catch-up clamping or slow-motion as compute speedup.")

    unfocused = not_drawable = 0
    if "focused" in rows[0] or "can_draw" in rows[0]:
        unfocused = sum(not r.get("focused", True) for r in rows)
        not_drawable = sum(not r.get("can_draw", True) for r in rows)
        lines.append(f"Window state: unfocused = {unfocused}, can_draw=false = {not_drawable}")

    if "draw_calls" in rows[0]:
        dcs = [r["draw_calls"] for r in rows if "draw_calls" in r]
        lines.append(f"GPU draw_calls range: {min(dcs)} ~ {max(dcs)} (median {statistics.median(dcs)})")
    if "draw_records" in rows[0]:
        drs = [r["draw_records"] for r in rows if "draw_records" in r]
        lines.append(f"CPU draw_records range: {min(drs)} ~ {max(drs)} (median {statistics.median(drs)})")

    mode = ("ab" if any(r.get("variant") for r in rows) else "baseline") if gate == "auto" else gate
    if gate != "none":
        if (unfocused > 0 or not_drawable > 0) and not allow_unfocused:
            errors.append(f"[GATE FAILED] Window lost focus ({unfocused}) or can_draw=false ({not_drawable}).\n"
                          "  -> [FIX] Capture in a real focused foreground window (pass --allow-unfocused only to inspect background throttling).")
        if mode == "ab" and warmup % 2 != 0:
            errors.append(f"[GATE FAILED] Odd --warmup ({warmup}) misaligns (old, new) frame pairs.\n"
                          "  -> [FIX] Pass an even --warmup (e.g. --warmup 6).")

    section_names = sorted(set().union(*(r.get("sections", {}).keys() for r in rows)))
    if section_names:
        lines.append("\nSection medians (ms):")
        for name in section_names:
            vals = [r.get("sections", {}).get(name, 0) for r in rows]
            lines.append(f"  - {name}: P50 {to_ms(statistics.median(vals))} / P95 {to_ms(percentile(vals, 95))} / Max {to_ms(max(vals))}")

    pairs = [(rows[i], rows[i + 1]) for i in range(0, len(rows) - 1, 2)
             if rows[i].get("variant") == "old" and rows[i + 1].get("variant") == "new"]
    if mode == "ab" and gate != "none" and len(pairs) < min_pairs:
        errors.append(f"[GATE FAILED] Only {len(pairs)} aligned (old, new) pairs (< {min_pairs}).\n"
                      "  -> [FIX] Capture >= 90 frames (--warmup 6 -> 42 pairs) with alternating old/new variants.")
    elif mode == "baseline" and gate != "none" and len(rows) < min_samples:
        errors.append(f"[GATE FAILED] Only {len(rows)} warm frames (< {min_samples}).\n"
                      "  -> [FIX] Capture >= 240 frames (--warmup 6 -> >= 234 warm frames).")

    keep_count = revert_count = 0
    if pairs:
        min_saving_ms = budget_ms * (min_saving_pct / 100.0)
        lines.append(f"\nAdjacent-frame paired A/B: {len(pairs)} pairs (old -> new). "
                     f"Paired savings = median(old - new), budget floor = {min_saving_ms:.3f} ms ({min_saving_pct}%).")
        if "draw_records" in pairs[0][0] and "draw_records" in pairs[0][1]:
            old_dr = statistics.median(o["draw_records"] for o, _ in pairs)
            new_dr = statistics.median(n["draw_records"] for _, n in pairs)
            if old_dr != new_dr:
                lines.append(f"[WARN] draw_records drift: old median {old_dr} vs new median {new_dr}. "
                             "Normalize per record or match draw_records before attributing CPU savings.")

        interval_wins = 0
        interval_med_new = to_ms(statistics.median(n["interval_usec"] for _, n in pairs))
        for metric in ["interval_usec"] + [f"sections.{name}" for name in section_names]:
            def get_val(row, m=metric):
                return row.get("sections", {}).get(m[9:], 0) if m.startswith("sections.") else row[m]
            old_vals, new_vals = [get_val(o) for o, _ in pairs], [get_val(n) for _, n in pairs]
            diffs = [o - n for o, n in zip(old_vals, new_vals)]
            wins, med_saving, verdict = sum(d > 0 for d in diffs), to_ms(statistics.median(diffs)), ""
            if metric == "interval_usec":
                interval_wins = wins
            else:
                win_hi, win_lo = math.ceil(len(pairs) * 0.80), math.ceil(len(pairs) * 0.60)
                if wins >= win_hi and med_saving >= min_saving_ms:
                    verdict, keep_count = " [VERDICT: KEEP]", keep_count + 1
                elif wins >= win_hi and 0 < med_saving < min_saving_ms:
                    verdict, revert_count = f" [VERDICT: REVERT — micro-saving < {min_saving_pct}% frame budget; move upstream]", revert_count + 1
                elif med_saving <= 0 or wins <= win_lo:
                    verdict, revert_count = " [VERDICT: REVERT — noise or regression]", revert_count + 1
                else:
                    verdict = " [VERDICT: INCONCLUSIVE]"
            lines.append(f"  {metric}: old/new median {to_ms(statistics.median(old_vals))} -> {to_ms(statistics.median(new_vals))} ms | "
                         f"paired savings {med_saving} ms | new faster {wins}/{len(pairs)}{verdict}")

        if keep_count > 0 and abs(interval_med_new - budget_ms) <= budget_ms * 0.06 and interval_wins < math.ceil(len(pairs) * 0.80):
            lines.append(f"[NOTE] VSync masking detected: section is KEEP while frame interval stays pinned "
                         f"near {budget_ms:.2f} ms ({interval_wins}/{len(pairs)} wins). Judge causality by the direct section.")

    if errors:
        return lines, errors, 2
    if require_keep and mode == "ab" and (keep_count == 0 or revert_count > 0):
        return lines, [f"[GATE FAILED] --require-keep failed (keep={keep_count}, revert={revert_count}).\n"
                       "  -> [FIX] Revert non-winning changes or move upstream to a larger bottleneck."], 3
    return lines, [], 0


def make_ab_data(total=90, old_sec=5000, new_sec=1200, old_iv=16700, new_iv=16660,
                 complete=True, focused=True, requested=None):
    rows = [{"frame": i, "interval_usec": new_iv if i % 2 else old_iv, "physics_ticks": 1,
             "draw_calls": 10 if i % 2 else 40, "draw_records": 350, "focused": focused, "can_draw": True,
             "variant": "new" if i % 2 else "old", "sections": {"submit": new_sec if i % 2 else old_sec}}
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
    print("summarize_frame_probe.py selftest: PASS (6/6 cases: valid_ab_keep, micro_saving_revert, incomplete_exit_2, unfocused_exit_2, odd_warmup_exit_2, short_baseline_exit_2)")


def main():
    parser = argparse.ArgumentParser(description="Summarize and gate FrameProbe JSON.")
    parser.add_argument("path", nargs="?", help="Path to FrameProbe JSON file.")
    parser.add_argument("--warmup", type=int, default=6, help="Leading warmup frames to discard (even for A/B). Default: 6.")
    parser.add_argument("--budget-ms", type=float, default=1000.0 / 60.0, help="Target frame budget in ms. Default: 16.667.")
    parser.add_argument("--gate", choices=["auto", "baseline", "ab", "none"], default="auto", help="Gate mode. Default: auto.")
    parser.add_argument("--min-samples", type=int, default=234, help="Min warm frames for baseline gate. Default: 234.")
    parser.add_argument("--min-pairs", type=int, default=30, help="Min aligned pairs for A/B gate. Default: 30.")
    parser.add_argument("--min-saving-pct", type=float, default=0.5, help="Min saving %% of frame budget for KEEP. Default: 0.5.")
    parser.add_argument("--allow-unfocused", action="store_true", help="Do not fail on unfocused/not-drawable frames.")
    parser.add_argument("--require-keep", action="store_true", help="Exit 3 in A/B mode unless >=1 section is KEEP and 0 REVERT.")
    parser.add_argument("--selftest", action="store_true", help="Run built-in gate assertions.")
    args = parser.parse_args()
    if args.selftest:
        run_selftest()
        return
    if not args.path:
        parser.error("path is required unless --selftest is given")
    with open(args.path, encoding="utf-8") as f:
        data = json.load(f)
    out, err, rc = evaluate(data, args.warmup, args.budget_ms, args.gate, args.min_samples,
                            args.min_pairs, args.min_saving_pct, args.allow_unfocused, args.require_keep)
    if out:
        print("\n".join(out))
    if err:
        print("\n".join(err), file=sys.stderr)
    raise SystemExit(rc)


if __name__ == "__main__":
    main()
