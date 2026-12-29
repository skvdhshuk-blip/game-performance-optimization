"""Summarize frame-probe JSON: frame intervals, catch-up ticks, window anomalies, and adjacent-frame paired A/B.

Usage:
    python3 summarize_frame_probe.py frame_probe.json [--warmup 6] [--budget-ms 16.667]
"""
import argparse
import json
import math
import statistics
import sys


def percentile(values, p):
    """Nearest-rank percentile: at least p% of samples are <= returned value."""
    ordered = sorted(values)
    idx = max(0, math.ceil(p / 100.0 * len(ordered)) - 1)
    return ordered[min(idx, len(ordered) - 1)]


def to_ms(usec):
    return round(usec / 1000.0, 3)


def main():
    parser = argparse.ArgumentParser(
        description="Summarize FrameProbe JSON (frame pacing, tick catch-up, window focus, paired A/B)."
    )
    parser.add_argument("path", help="Path to FrameProbe JSON file.")
    parser.add_argument(
        "--warmup",
        type=int,
        default=6,
        help="Leading warmup frames to discard (use an even number for paired A/B). Default: 6.",
    )
    parser.add_argument(
        "--budget-ms",
        type=float,
        default=1000.0 / 60.0,
        help="Target frame budget in milliseconds. Default: 16.667 (60 Hz).",
    )
    args = parser.parse_args()

    with open(args.path, encoding="utf-8") as f:
        data = json.load(f)

    all_rows = data.get("rows", [])
    complete = data.get("complete", True)
    requested = data.get("requested", len(all_rows))
    if not complete:
        print(
            f"[WARN] Incomplete run: requested {requested} frames, saved {len(all_rows)}. "
            "Investigate stall/exit reason before treating as a valid baseline."
        )

    rows = all_rows[args.warmup:]
    if not rows:
        print("Error: no samples left after discarding warmup frames.", file=sys.stderr)
        raise SystemExit(1)

    intervals = [r["interval_usec"] for r in rows]
    print(
        f"Warm samples: {len(rows)} (discarded first {args.warmup}) | "
        f"Frame interval ms: P50 {to_ms(statistics.median(intervals))} / "
        f"P95 {to_ms(percentile(intervals, 95))} / "
        f"P99 {to_ms(percentile(intervals, 99))} / "
        f"Max {to_ms(max(intervals))}"
    )

    over_budget = sum(v > args.budget_ms * 1500.0 for v in intervals)
    print(f"Frames > 1.5x budget ({args.budget_ms * 1.5:.2f} ms): {over_budget}/{len(rows)}")

    if "physics_ticks" in rows[0]:
        zero_ticks = sum(r.get("physics_ticks", 0) == 0 for r in rows)
        catchup_ticks = sum(r.get("physics_ticks", 0) >= 2 for r in rows)
        print(f"Tick distribution: 0-tick frames = {zero_ticks}, >=2-tick (catch-up) frames = {catchup_ticks}")

    if "focused" in rows[0] or "can_draw" in rows[0]:
        unfocused = sum(not r.get("focused", True) for r in rows)
        not_drawable = sum(not r.get("can_draw", True) for r in rows)
        print(f"Window state: unfocused = {unfocused}, can_draw=false = {not_drawable}")

    if "draw_calls" in rows[0]:
        dcs = [r["draw_calls"] for r in rows if "draw_calls" in r]
        print(f"GPU draw_calls range: {min(dcs)} ~ {max(dcs)} (median {statistics.median(dcs)})")

    if "draw_records" in rows[0]:
        drs = [r["draw_records"] for r in rows if "draw_records" in r]
        print(f"CPU draw_records range: {min(drs)} ~ {max(drs)} (median {statistics.median(drs)})")

    section_names = sorted(set().union(*(r.get("sections", {}).keys() for r in rows)))
    if section_names:
        print("\nSection medians (ms):")
        for name in section_names:
            vals = [r.get("sections", {}).get(name, 0) for r in rows]
            print(
                f"  - {name}: P50 {to_ms(statistics.median(vals))} / "
                f"P95 {to_ms(percentile(vals, 95))} / Max {to_ms(max(vals))}"
            )

    pairs = [
        (rows[i], rows[i + 1])
        for i in range(0, len(rows) - 1, 2)
        if rows[i].get("variant") == "old" and rows[i + 1].get("variant") == "new"
    ]
    if pairs:
        print(
            f"\nAdjacent-frame paired A/B: {len(pairs)} pairs (old -> new). "
            "Paired savings = median(old - new), NOT median(old) - median(new)."
        )
        metrics = ["interval_usec"] + [f"sections.{name}" for name in section_names]
        for metric in metrics:
            def get_val(row, m=metric):
                if m.startswith("sections."):
                    return row.get("sections", {}).get(m[9:], 0)
                return row[m]

            old_vals = [get_val(o) for o, _ in pairs]
            new_vals = [get_val(n) for _, n in pairs]
            diffs = [o - n for o, n in zip(old_vals, new_vals)]
            wins = sum(d > 0 for d in diffs)
            med_saving = to_ms(statistics.median(diffs))
            verdict = ""
            if metric.startswith("sections."):
                if wins >= math.ceil(len(pairs) * 0.8) and med_saving > 0:
                    verdict = " [SIGNAL: KEEP candidate]"
                elif wins <= math.ceil(len(pairs) * 0.58) or med_saving <= 0:
                    verdict = " [NOISE/REGRESS: REVERT candidate]"
            print(
                f"  {metric}: old/new median {to_ms(statistics.median(old_vals))} -> "
                f"{to_ms(statistics.median(new_vals))} ms | "
                f"paired savings {med_saving} ms | new faster {wins}/{len(pairs)}{verdict}"
            )


if __name__ == "__main__":
    main()
