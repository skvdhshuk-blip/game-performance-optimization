"""Bounded local CPU, GPU, power or process capture. Never elevate or kill the target."""
import argparse
import csv
import ctypes as ct
import os
from pathlib import Path
import platform
import re
import statistics
import subprocess
import tempfile
import time
import uuid


if os.name == "nt":
    _kernel = ct.WinDLL("kernel32", use_last_error=True)
    _kernel.OpenProcess.restype = ct.c_void_p


class ProcessMemoryCounters(ct.Structure):
    _fields_ = [("cb", ct.c_uint32), ("faults", ct.c_uint32),
                ("peak", ct.c_size_t), ("working_set", ct.c_size_t),
                ("quota_and_pagefile", ct.c_size_t * 6)]


def read_windows_process(pid):
    # Calling PowerShell on every sample can cost more than the sampling interval.
    access = 0x1000 | 0x100000  # PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE
    handle = ct.c_void_p(_kernel.OpenProcess(access, False, pid))
    if not handle:
        raise ct.WinError(ct.get_last_error())
    try:
        birth, exit_time, system, user = (ct.c_uint64() for _ in range(4))
        if not _kernel.GetProcessTimes(handle, ct.byref(birth), ct.byref(exit_time), ct.byref(system), ct.byref(user)):
            raise ct.WinError(ct.get_last_error())
        memory = ProcessMemoryCounters()
        if not _kernel.K32GetProcessMemoryInfo(handle, ct.byref(memory), ct.sizeof(memory)):
            raise ct.WinError(ct.get_last_error())
        if _kernel.WaitForSingleObject(handle, 0) != 258:  # WAIT_TIMEOUT means the process is still running
            raise ValueError(f"PID {pid} is no longer running")
        return (system.value + user.value) / 1e7, memory.working_set / 1048576, birth.value
    finally:
        _kernel.CloseHandle(handle)


def read_process(pid, system):
    """Cumulative CPU seconds, resident MiB, process birth marker."""
    if system == "Windows":
        return read_windows_process(pid)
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
    print(f"WPR instance {session[1]} | machine-wide {kind} capture", flush=True)
    subprocess.run(["wpr", "-start", kind.upper(), *session], check=True)
    try:
        time.sleep(seconds)
    finally:
        # A blocked ETW flush can outlive even a kill request. Keep it off the
        # caller's pipes and let WPR finish writing if it exceeds our wait.
        with tempfile.TemporaryFile() as log:
            stop = subprocess.Popen(["wpr", "-stop", output, *session], stdin=subprocess.DEVNULL,
                                    stdout=log, stderr=subprocess.STDOUT)
            try:
                code = stop.wait(timeout=120)
            except subprocess.TimeoutExpired as exc:
                raise ValueError(f"WPR stop still pending (PID {stop.pid}). Check wpr -status "
                                 f"-instancename {session[1]} before retrying. Capture unverified.") from exc
            if code:
                log.seek(0)
                message = log.read().decode(errors="replace").strip()
                raise ValueError(f"WPR stop failed for {session[1]} ({code}): {message}")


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
