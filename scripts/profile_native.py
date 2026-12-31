"""Bounded local CPU, GPU, power or process capture. Never elevate or kill the target."""
import argparse
import csv
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import time
import uuid


def read_process(pid, system):
    """Cumulative CPU seconds, resident MiB, process birth marker."""
    if system == "Windows":
        cmd = f'$p=Get-Process -Id {pid} -ErrorAction Stop; $p.TotalProcessorTime.Ticks; $p.WorkingSet64; $p.StartTime.Ticks'
        ticks, size, start = subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", cmd], text=True).split()
        return int(ticks) / 1e7, int(size) / 1048576, start
    if system == "Linux":
        fields = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        cpu = (int(fields[11]) + int(fields[12])) / os.sysconf("SC_CLK_TCK")
        return cpu, int(fields[21]) * os.sysconf("SC_PAGE_SIZE") / 1048576, fields[19]
    line = subprocess.check_output(["ps", "-p", str(pid), "-o", "time=,rss=,lstart="], text=True)
    elapsed, rss, start = line.strip().split(maxsplit=2)
    cpu = 0.0
    for part in elapsed.split(":"):
        cpu = 60 * cpu + float(part)
    return cpu, int(rss) / 1024, start


def monitor(pid, system, seconds, interval, output):
    rows = []
    with output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["elapsed_s", "cpu_s", "rss_mib"])
        while True:
            cpu, rss, birth = read_process(pid, system)
            if not rows:
                start, identity = time.monotonic(), birth
            if birth != identity:
                raise ValueError("PID changed owner during capture")
            elapsed = time.monotonic() - start
            rows.append((elapsed, cpu, rss))
            writer.writerow(rows[-1])
            if elapsed >= seconds:
                break
            time.sleep(min(interval, seconds - elapsed))
    pct = (cpu - rows[0][1]) * 100 / elapsed
    print(f"CPU {pct:.2f}% of one core | RSS {rows[0][2]:.1f} -> {rss:.1f} MiB, peak {max(r[2] for r in rows):.1f} MiB")
    if len(rows) >= 3:
        slope = statistics.linear_regression([r[0] for r in rows], [r[2] for r in rows]).slope
        print(f"RSS trend {slope * 60:+.3f} MiB/min over {elapsed:.1f}s (descriptive only)")


def power_index(pid, seconds, output):
    """macOS top reports a relative POWER score. Its first sample has no prior interval."""
    stats = subprocess.check_output(["top", "-l", str(seconds + 1), "-s", "1",
                                     "-pid", str(pid), "-stats", "pid,power"], text=True)
    values = [float(v) for v in re.findall(rf"^ *{pid} +([0-9.]+) *$", stats, re.M)][1:]
    if len(values) != seconds:
        raise ValueError("incomplete top POWER series; check PID and macOS support")
    with output.open("x", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream)
        writer.writerow(["sample", "relative_power_index"])
        writer.writerows(enumerate(values, 1))
    print(f"Median top POWER index {statistics.median(values):.2f} (relative, not watts)")


def record_windows(kind, seconds, output):
    session = ["-instancename", "GamePerf" + uuid.uuid4().hex]
    subprocess.run(["wpr", "-start", kind.upper(), *session], check=True)
    try:
        time.sleep(seconds)
    finally:
        subprocess.run(["wpr", "-stop", output, *session], check=True)


def capture(args, system):
    pid, kind, seconds, out = args.pid, args.kind, args.seconds, args.out.absolute()
    if out.exists():
        raise ValueError("choose a new output path")
    if kind == "resources":
        monitor(pid, system, seconds, args.interval, out)
    elif system == "Windows":
        if not args.system_trace or out.suffix != ".etl":
            raise ValueError("WPR is machine-wide. Use --system-trace with permission and a .etl output")
        read_process(pid, system)
        record_windows(kind, seconds, out)
        print(f"Open in WPA and filter by PID {pid}. The file contains system-wide events.")
    elif system == "Darwin" and kind == "cpu":
        subprocess.run(["sample", str(pid), str(seconds), "1", "-file", out], check=True)
        text = out.read_text(errors="replace")
        if "Call graph:" not in text:
            raise ValueError("no call graph captured")
        top = text.partition("Sort by top of stack")[2].partition("Binary Images:")[0]
        print("Top stack samples (includes waits). Inspect the full call graph for callers.")
        for name, count in re.findall(r"^\s*(.+?\(in .+?\))\s+(\d+)\s*$", top, re.M)[:10]:
            print(f"{count:>7}  {name}")
    elif system == "Darwin" and kind == "power":
        power_index(pid, seconds, out)
    elif system == "Darwin":
        if out.suffix != ".trace":
            raise ValueError("use a .trace output path for Instruments")
        subprocess.run(["xctrace", "record", "--no-prompt", "--template", "Metal System Trace", "--attach", str(pid),
                        "--time-limit", f"{seconds}s", "--output", out], check=True)
    elif system == "Linux" and kind == "cpu":
        subprocess.run(["perf", "record", "-F", "199", "-p", str(pid), "--call-graph", "dwarf",
                        "-o", out, "--", "sleep", str(seconds)], check=True)
        subprocess.run(["perf", "report", "-i", out, "--stdio", "--no-children", "-n",
                        "--percent-limit", "1", "--call-graph", "none"], check=True)
    else:
        raise ValueError("use a vendor profiler for this platform and metric")
    if not out.exists() or (out.is_file() and not out.stat().st_size) or (out.is_dir() and not any(out.iterdir())):
        raise ValueError("profiler produced no capture")
    print(f"{kind} capture: {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pid", type=int, required=True)
    parser.add_argument("--kind", choices=["cpu", "gpu", "power", "resources"], default="cpu")
    parser.add_argument("--seconds", type=int, default=5)
    parser.add_argument("--interval", type=float, default=1, help="Seconds between resource samples (default 1)")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--system-trace", action="store_true", help="Explicitly allow machine-wide Windows WPR recording")
    args = parser.parse_args()
    if args.pid <= 0 or args.seconds < 1 or not 0.2 <= args.interval <= args.seconds:
        parser.error("[FIX] Use a positive PID, seconds >= 1 and interval from 0.2 to seconds.")
    try:
        capture(args, platform.system())
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(f"[FIX] Check target, profiler installation, access and output: {exc}")


if __name__ == "__main__":
    main()
