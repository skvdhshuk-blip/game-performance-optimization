# Client Rendering & CPU-to-GPU Offload

Run `python3 scripts/audit_hotpath.py <dir>` first for `GPU001`–`GPU003` and `HUD001`, then apply the matching boundary fix below.

## 1. CPU-to-GPU Offload Matrix

| CPU Anti-Pattern | GPU / Native Replacement | Notes |
|---|---|---|
| Per-frame script loop updating hundreds of `Label`/`Node` floating numbers | `GPUParticles` / instanced mesh + vertex shader / baked digit atlas | Removes scene-tree & layout churn |
| Per-pixel CPU loops for RGB565/palette swaps, hit-flashes, outlines | Indexed/source texture + palette lookup in fragment shader | Exhaustively verify small domains (e.g., 65,536 RGB565 values) |
| Updating thousands of grass/tree/rock/bullet nodes individually | `MultiMesh` / `InstancedMesh` / `DrawMeshInstanced` / batching | Write contiguous buffers; avoid per-node sync |
| CPU trig/noise recalculating water or grass vertices every frame | Shader time `uniform` | Keep pause/slow-mo time source unified |
| Matting, filters, or frame slicing on JS/GDScript main thread | Web Worker (standalone async `.wasm`) / native code / offline bake | Keeps main loop hitch-free |

## 2. Readbacks, Cross-Runtime Boundaries & GPU Residency

- **Eliminate per-frame readbacks (`GPU001`)**: Keep base, overlay, and mask textures on the GPU and composite via `mix`/`step` in a fragment shader; verify pixel parity.
- **Coalesce cross-runtime calls**: Combine "transform -> cull -> sort -> pack" into **one** GDScript↔C++ or JS↔Wasm call passing flat packed buffers (`Float32Array` / `PackedByteArray`); never build script dicts/objects inside native code. **1 draw call ≠ low CPU** if intermediate containers are still rebuilt every frame.
- **Residency & dirty updates (`GPU003`)**: Rebuild `ArrayMesh`/`BufferGeometry` only on topology changes. Use `Texture2DArray` + `update_layer` with unreferenced-page eviction. Use `blit_rect`/`copySubImage` for same-size copies, guard `uniform` sets with equality checks, and deduplicate per-batch lazy texture creation.

## 3. Shader Pre-Warming (First-Hit / Smoke Hitches)

Verify pipeline/shader compile counters actually increment on hitch frames, then offscreen-draw 1×1 warmup quads for core combat materials (floating text, hit-flash, skills, smoke) during loading. Split first-screen assets from later levels/audio loaded asynchronously; control WebGL shader variant explosion.

## 4. Dual-Mode Viewports, Multi-Pass Upscalers & OS Compositor Scaling

- **Dual-mode viewport**: Keep logic/collision coordinates invariant; render retro skins to a low-res `SubViewport` (e.g., `256×224`) and nearest-upscale, while clamping HD DPR (`<= 2` on mobile Web). Cache static map chunks; ban full-map `notify_runtime_tile_data_update()` (`GPU002`).
- **Multi-pass / 4-pixel-batch upscalers**: Split heavy xBRZ/MMPX/xBR/HQ4x/CRT/2xSaI shaders into multi-pass stages, batch 4 pixels per 2x invocation, and reuse neighbor color comparisons (iGPU frame `4.06 -> 1.51 ms`; fullscreen filters `-60% to -80%`). Handle GPU device-reset recovery and assert zero diff across hundreds of millions of pixels.
- **Delegate final window scale to OS compositor**: Output native enhanced resolution directly from the canvas to skip an extra fullscreen blit (software/no-WebGL2 fallback GPU `27% -> 2%`, single-core CPU `84% -> 46%`). Remove unread per-frame GPU completion queries.

## 5. 60fps Combat HUD Compositing, DOM/React Isolation & Multi-Tab Safety

- **One opaque canvas per HUD region**: Multiple small *transparent* canvases (stick + individual buttons) cannot be promoted to independent OS composition layers, forcing full-window repaints on every input. Merge into **1 opaque canvas per seat/region** drawn on the same tick (`20 Hz`, capped at `12 Hz` on `<=4` hardware threads) — spectator single-core CPU can drop from `~45%` to `~2.5%` with `0` style recalcs.
- **Layer hygiene & low-end static fallback**: Isolate fast-changing digits (e.g., ping) into their own layer to avoid rebuilding masks; mount shake wrappers **only during active shake** (`~4%` idle single-core CPU saved); sync dual-seat VFX & shake at `30 fps`; remove stacked `backdrop-blur` (`HUD001`) and CSS color transitions on combat-highlighted lists; default `<=4`-thread devices to static VFX & static match-end screens.
- **Zero full-room re-renders & lobby scroll deferral**: Isolate frame/ping/streak/chat/spectator state from root UI trees; schedule non-urgent UI updates **right after drawing a game frame**; pause background lobby animations, SSE streams, and idle `60 fps` `rAF` loops inside a match; defer room-card mutations until `~150 ms` after scrolling stops (low-end no-GPU scroll `7.5 -> 57.5 fps`).
- **Multi-instance WebGL pages**: Mount contexts only inside the viewport and freeze offscreen previews to snapshots; pause `rAF`, audio, and physics via `IntersectionObserver` + `visibilitychange`.

## 6. Offline WebGL2 Replay-to-Video GPU Pipeline

- **Two-tier HUD cache + partitioned state hash**: Filter non-visual telemetry fields and hash independent horizontal strips (`left / score / right`, reducing `O(A×B)` to `O(A+B)`) to cut redundant HUD captures by `>95%` (`240 -> 9` over 480 frames).
- **GPU `YUV420P` + `3-PBO` async readback**: Pack `BT.601 YUV420P` + `vflip` in a fragment shader (eliminates CPU `swscale`, cuts readback/pipe bandwidth by **`2.67×`**), fed through a 3-slot `PIXEL_PACK_BUFFER` async ring, raw BGRA overlay pipe, and hardware encoder (`0.63× -> 2.49×` realtime).
