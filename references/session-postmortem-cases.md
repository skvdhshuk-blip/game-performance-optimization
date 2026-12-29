# Counter-Intuitive Traps & Reverted Optimizations (20 Cases)

Positive engineering guidance lives in the domain manuals. This ledger keeps **only attempts that looked reasonable on paper yet failed or regressed in real measurements**. Numbers are historical order-of-magnitude anchors.

## A. Cross-Runtime Boundaries & Local Micro-Tweaks (6 Cases)

| Reverted Attempt | Measured Evidence | Failure Mechanism & Fix |
|---|---|---|
| Port one small function to C++ (keep container args) | 400 cmds × 2,000 runs **`-6.21%` slower**; frame `25/42` | Cost is container marshaling, not script syntax; batch the whole pipeline over flat buffers |
| C++ scene culling | Paired `-0.003 ms` (`20/42`) | Real bottleneck was upstream state reads (`5.940 ms`), not math (`0.113 ms`) |
| C++ stack vector math | Paired `0.004 ms` (`21/42`) | Passing 2,054 semantic tests still missed the actual bottleneck; revert |
| C++ alias lower-bound search | Paired `0.029 ms` (`22/42`) | Measure the full read chain before optimizing leaf helpers |
| Bypass scheduler / 4-object matrix fuse | `0.00465 ms/frame`; `0.050 ms` (`0.36%` budget) | Failed to multiply by call count; reject bespoke code below `0.5%` frame budget |
| Block event snapshot & un-deduped lazy textures | Snapshot `0.0015 ms` + 28 B overrun; lazy P95 regressed to `44.722 ms` | Test bounds/aliases on fast paths; deduplicate lazy creation per batch |

## B. Client Rendering, HUD Layers & Host Intuition Traps (7 Cases)

| Trap / Reverted Attempt | Measured Evidence | Failure Mechanism & Fix |
|---|---|---|
| Multi-transparent-canvas HUD + stacked `backdrop-blur` | `25` slow frames (`>25 ms`) in 12 s; spectator single-core **`~45%` CPU** | Transparent canvases miss OS independent composition layers -> full-window repaints; merge to 1 opaque canvas (`~2.5%` CPU, `2` slow frames) and drop stacked `backdrop-blur` |
| Enable only pre-refresh sim OR only immediate draw | Still `+1.0` to `+2.2 ms` slower at 160 Hz | Must pair both to bypass full `rAF` wait (`-4.5 ms`) |
| Hardcode fixed `3.5 ms` `displayLeadMs` | Noisy first refresh skews session; slow iGPU misses VSync; Win `Atomics` wakes `>11 ms` late on ~5% of frames | Use rolling-median refresh + closed-loop miss/hit feedback + high-res timer fallback |
| Fixed 1-packet audio output queue | Burst-draining USB/virtual audio pulls 2 packets per 20 ms -> exact **`50.00%`** alternating silence | Start at 2 packets, drop to 1 after ~160 ms steady single-packet drain, jump back to 2 on underrun |
| Raise only process priority / ignore V8 GC & wait forever on `rAF` | 3 concurrent GC markers saturate 4 cores for `30–50 ms`; `>=50 ms` main-thread stall drops 3 frames -> permanent desync | Set `TIME_CRITICAL` per thread + cap V8 concurrent marking to 1 on `<=4` threads; worker advances after `1.5` frames |
| Redundant HTTP `/health` warmup & nested `300 ms` `Suspense` | With core relay pre-dial active, `/health` cut dial `134 -> 115 ms` while spending `129/160 ms`; double `Suspense` stalled lobby `600 ms` | Measure real-node net gain of every warmup/hold; delete net-negative waits |
| Report catch-up clamping or half-rate IPC as FPS | P50 `1,341 -> 208.873 ms` was slow-mo; sim `59.3 FPS` vs `29.6` frames/s displayed | Report simulation FPS and presented FPS separately; label non-zero dropped catch-up honestly |

## C. Rollback Netcode, Replay I/O & Server Amplifiers (7 Cases)

| Trap / Reverted Attempt | Measured Evidence | Failure Mechanism & Fix |
|---|---|---|
| Remove local input delay without early prediction | Slow/weak-network peer resim surged to **`15.6 frames/s`**; forced revert | Ship unconfirmed arrived-input prediction first (`1.1 frames/s`) before dropping local delay |
| Relax slow-side delay threshold & shift mid-combo | Raising `20–25 -> 30/55 ms` spiked live 3–4f rollbacks **`57 -> 95/min`**; mid-fight shifts ate inputs | Revert to `25/45 ms`; require `5–7 s` stability + `~16` neutral frames before inserting/dropping 1 blank frame |
| Uncapped immediate resim on remote packet arrival | Post-loss packet bursts triggered up to **`244` resimulated frames** between two displayed frames | Cap early arrival resim to **at most 1 per display frame** (estimated cost `<= 1` frame); coalesce the rest |
| Proactive retransmit while uplink queue is full | Rate-limited link chokes on its own retransmits -> sustained deep rollbacks | Suppress proactive retransmit when queued; tie RTO to RTT, piggyback ACKs, drop stale datagrams |
| Blindly choose `zstd` for Wasm replays & `20 ms` `fsync` | `zstd` saved only `~10%` more without native browser stream decode; 3× `fsync`/room hit `2,500 IOPS` rejecting 39 rooms | Use `gzip` chunks for low-end Wasm playback; coalesce replay `fdatasync` to **`1 Hz`** (`-90%` writes) |
| Hard `50 ms` `context.WithTimeout` on finite server ticks | Tick cancelled at 51 ms -> rollback -> retry -> jitter storm amplifier | Replace with histogram budget warnings; bound infinite loops with separate script step/gas limits |
| Auto-start load bots with business servers / public load tests | Bots steal test-env CPU; public gateways trigger rate-limit artifacts | Require explicit manual CLI start; benchmark capacity on isolated local loopback |
