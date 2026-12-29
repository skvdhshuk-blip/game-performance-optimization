# Rollback Netcode, Authoritative Server Tick, AOI & Weak-Network Tuning

Run `python3 scripts/audit_hotpath.py <dir>` first for `NET001` (`<=8 ms` polling) and `SRV001` (`context.WithTimeout` inside `Tick`).

## 1. 60fps Deterministic Rollback & Low-Latency Host

### 1.1 Emulation/Simulation Core CPU (Bit-Exact Gate First)

- **Async position-independent Wasm JIT + disk cache**: Compile read-only instruction pages (e.g., 1 KB) asynchronously in a worker thread and install between frames. Emit **position-independent** modules so different matches reuse compiled bytes (`~18% -> ~70%` cacheable); **persist compiled Wasm modules to disk** so background compile threads stop starving match-start rasterization (`320–440 ms` hitches). Fall back to interpreter on writable/callback regions and recheck epoch on writes; inline hot bulk-register ops.
- **SIMD row batching & pruned builds**: Render sprites in full-row SIMD batches (scalar fallback for edges and older CPUs); use palette LUTs and skip unchanged dimming. Prune unused hardware/features per catalog to prevent LTO mega-function bloat (cuts build times sharply).
- **Wait-loop fast-forward, boot snapshots & silent resim**: Fast-forward idle audio-coprocessor polling loops (running the final iteration through the interpreter for cycle parity); cache deterministic power-on warmup frames as a baseline snapshot; skip PCM synthesis on silent/resim frames; use C trampolines for hot callbacks; deduplicate savestate memory blocks by content ID.
- **Mandatory gate**: Verify multi-game, multi-thousand-frame straight runs and randomized rollbacks stay bit-exact across video, audio, and RAM before shipping any JIT/SIMD/LTO/pruning/audio-skip change.

### 1.2 Zero-Copy Pipeline, Zero-Object Telemetry & Desync Guard

- **Wasm linear-memory ring + confirmed-frame skip**: Pin rollback slots in Wasm linear memory to avoid JS heap GC. **Skip copying large savestate slots on already-confirmed frames**; reuse an in-core preview slot; skip throwaway preview renders when the same tick renders a real frame; **compute sync `ramHash` inside Wasm** rather than copying RAM to JS.
- **Zero-JS-object telemetry & unified Wasm**: Deduplicate per-frame telemetry rules with 16-bit indices and stop pushing unused frame counters to UI (halves core binary size and trims peak RAM/messages). Replace per-field JS queries with batch numeric snapshots (`-60% to -80%` report-frame cost). Consolidate rollback, pacing, link protocol, clock, and replay reader into one Rust/Wasm module to remove cross-Wasm buffer copies.
- **Direct rings & 1.5-frame autonomous advance**: Upload `RGB565` directly to WebGL (`UNSIGNED_SHORT_5_6_5`), write 48 kHz PCM straight into a shared audio ring, and decouple rendering via a capacity-1 latest-frame slot / shared-memory double buffer. Cap worker wait for `rAF` at **1.5 frames** before stepping autonomously (prevents permanent desync when main thread stalls `>=50 ms`); throttle the leading peer when frame delta exceeds `~6` frames.

### 1.3 Prediction, Burst Resim Cap, Delay Hysteresis & Transport/Replay I/O

- **Early prediction + bounded arrival resim**: Predict with arrived-but-unconfirmed remote inputs (without advancing confirm watermarks) and drop irrelevant coin inputs during live duels. Triggering resim immediately on remote-packet arrival hides rollback cost, **but MUST be capped to at most 1 early resimulation per display frame (when estimated cost `<= 1` frame)** to prevent post-loss bursts from resimulating hundreds of frames between two frames.
- **Delay threshold validation & neutral-frame gear shifts**: Tune slow-side delay thresholds against live `>=3`-frame rollback rates (over-relaxing spikes deep rollbacks and breaks combo rhythm). When dynamically shifting input delay, wait for **`5–7 s` sustained stability + `~16` consecutive neutral/released frames** before inserting/dropping 1 blank frame.
- **Multi-player clock alignment, deadline timers & keepalive**: Align 3–4P intermediate drift smoothly within `±0.4 Hz`. Replace dual `5 ms` polling timers (`NET001`) with exact next-deadline wakeups (`~397/s -> ~27/s`). Prefer WebTransport/QUIC datagrams or direct UDP P2P (WS fallback); suppress proactive retransmits while uplink is queued, tie RTO to live RTT, piggyback ACKs, add light edge redundancy, and drop stale datagrams. Support 1-RTT P2P retransmit and multi-second relay-outage survival; **keep a `~30 s` control-plane WS Ping alive whenever all game traffic moves to UDP** (avoids proxy `3600 s` idle drops).
- **Replay durability, compression & bounded diagnostics**: Group-commit relay logs (`20 ms / 256` entries) outside the session write lock and **coalesce `fdatasync` to `1 Hz`** (`-90%` disk writes). Prefer `gzip` chunks over `zstd` when low-end clients decompress in Wasm without native browser `zstd` streaming. Strip unused config blobs, retire full-replay background indexers, compress diagnostic logs column-wise with **max `2` concurrent uploads**, fix last-spectator/room-close ghost leaks, and avoid scanning 100k-dir archives on timers.

### 1.4 Low-Latency Presentation, Thread Scheduling & Adaptive Audio

- **Paired pre-refresh sim + immediate draw & closed-loop `displayLeadMs`**: On `desynchronized` WebGL2 canvases, wait until `displayLeadMs` before the next refresh to read fresh input, then `Atomics.notify` -> `Atomics.waitAsync` to draw immediately (enabling only one yields almost nothing). **Never hardcode a fixed constant** (e.g., `3.5 ms`): use a **rolling-median refresh interval + closed-loop miss/hit adjustment** with a high-res timer fallback.
- **Matched real-time threads & low-core GC cap**: Elevate capture, gamepad, **Input Worker, and Simulator Worker** to `TIME_CRITICAL` (restore `normal` when paused) with `1 ms` OS timer resolution. Keep a `~250 ms` tracking window during `±0.4 Hz` micro-tuning so native precision cadence does not drop back to browser timers. On `<=4` hardware threads cap V8 concurrent marking to `1` (`--concurrent-marking-max-worker-num=1`). Batch-consume up to a few sealed frames to keep short taps, but flush stale queued inputs (`>250 ms`) after major stalls (`>=85 ms`).
- **Self-present, caches & adaptive audio queue**: Use private IPC into the renderer sandbox and skip unnecessary Raw Input wakes; fix `desynchronized` half-frame drops, enable independent-layer self-present, cache compiled Wasm across windows by SHA-256, and open disk shader caches on a background pool. Disable extra audio prefetch (`~10 ms` saved) and use an **adaptive 1/2-packet output queue** (boot at 2 packets, drop to 1 after `~160 ms` steady single-packet drain, jump back to 2 on burst-drain/underrun).

## 2. Authoritative Game Servers (Single-Writer Multi-Core, `on_change` & AOI)

- **Single-writer + parallel read-only stages**: Keep deterministic single-writer state commits; fan out read-only snapshot projection, AOI visibility, serialization, and send prep across a worker pool.
- **`on_change` sparse tick**: Sleep idle rooms/entities; wake script ticks only on input, pending physics, active timers, or mutations instead of polling thousands of empty tables every `50 ms`.
- **Spatial Hash AOI & bounded fan-out**: Use a fixed-grid Spatial Hash for dense arenas. Bound every socket/mailbox with fast-fail backpressure; split `enter/update/leave` deltas, batch/throttle distant moves, and **share one read-only serialized broadcast slice** across all N spectators.
- **Soft tick warning (`SRV001`)**: Never wrap a finite authoritative tick in a hard `context.WithTimeout` (cancel->rollback->retry amplifies jitter). Log budget histograms; guard infinite loops with script step/gas caps.

## 3. Weak-Network Feel & Loopback Load-Test Discipline

- **Continuous rolling/thrown physics**: Play locally immediately and reconcile only once all bodies come to rest. **Real-time movement**: bounded adaptive interpolation (`100–180 ms`) with capped extrapolation. Run solo AI locally.
- **Load tests**: Default to **local loopback / isolated environments** (avoid public gateway/NAT limits). Gate explicit thresholds (e.g., `0 rejects / 0 drops / ACK p99 < 500 ms` + target Hz + flat heap slope). **Never auto-start load bots with production or staging servers.**
