# Native CPU, GPU and desktop capture

Use Python 3.10+ and the platform profiler. Start an authorized local build normally, ideally optimized with matching symbols (dSYM, DWARF or PDB). Confirm the game PID, excluding launchers and editors. For a shell-launched executable, capture `$!` immediately after launching in the background and check the process identity. Let startup finish. Record one stable scenario per file.

Append the options below to `python3 scripts/profile_native.py --pid PID --seconds 5`. Choose a new local output path. Keep traces private as they may include paths, other apps and system events.

| Platform | CPU | GPU | Power |
|---|---|---|---|
| macOS | `--out cpu.txt` via sample | `--kind gpu --out metal.trace` | `--kind power --out energy.csv` |
| Linux | `--out perf.data` via perf | Use the GPU vendor tool | Use supported hardware counters |
| Windows | `--system-trace --out cpu.etl` | `--system-trace --kind gpu --out gpu.etl` | `--system-trace --kind power --out power.etl` |

- On macOS, inspect the sampled leaf ranking and its callers in the call graph. Sleeping and synchronization stacks count too. In Instruments inspect GPU execution alongside command buffer submission and present. For power, the target’s `top` POWER column gives a relative score sampled every second. Exclude the first delta-less reading. Use a power meter for watts.
- On Linux inspect the printed self-time ranking and `perf report -i perf.data` for callers. Report unavailable counters or insufficient access. Leave kernel settings unchanged.
- Windows [WPR](https://learn.microsoft.com/en-us/windows-hardware/test/wpt/wpr-command-line-options#instancename) collects machine-wide events. Use the explicit flag only with authorization for that scope. Check [profile availability](https://learn.microsoft.com/en-us/windows-hardware/test/wpt/built-in-recording-profiles) with `wpr -profiles`. Open in WPA and filter by PID and time range. Never cancel an unrelated session.
- Missing symbols, idle waits and zero GPU counters cannot identify a slow function. Confirm a suspect with a direct section timer on an equivalent workload. Use a monotonic clock such as C++ `std::chrono::steady_clock`, accumulate microseconds in memory and write after the run.

## Desktop modes

On Windows, `--kind resources` reads the selected process's CPU time and working set directly. It needs no system trace and cannot identify hot functions. If WPR takes over 120 seconds to save a trace, the script reports the instance and pending recorder PID. Treat the capture as unverified. Check that instance with `wpr -status -instancename NAME` before retrying. Allow a pending save to finish. Never use an unscoped cancel.

Record one CSV per mode using `--kind resources --seconds 120 --interval 2 --out idle.csv`. CPU is the process time delta divided by wall time, where 100% means one saturated logical core. RSS is resident process memory. A short trend cannot prove a leak. For long runs repeat the same scene transitions after warmup and compare post-cycle plateaus.

Separate focused foreground timing from visible background, minimized and restored operation. Check that hidden GPU submissions stop, the simulation clock behaves as intended and restoration avoids a catch-up spike. Compare energy over equal intervals with the same display, power source and background load. Report system-level measurements as such. CPU usage alone cannot establish watts saved.
