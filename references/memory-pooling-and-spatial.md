# Memory, Object Pooling, Zero Allocation & Spatial Indexing

## 1. Object Pooling & Reset Discipline

Pool only high-churn entities (projectiles, floating text, debris, pickups, telegraph rings). Never pool objects spawned only a few times per minute.

- **Bounded capacity & safe eviction**: Pre-warm per type; overflow may evict cosmetic items only (never critical gameplay projectiles or rewards). Return/release everything on scene transitions or retries so orphan references do not pin level textures.
- **Single `reset()` checklist**: Reset position, velocity, lifetime, timers, hit-set collections, faction tags, scale/alpha, and attached tweens/signals on reuse to prevent "born already hit" or stale-velocity bugs.

## 2. Zero-Allocation Hot Paths & Block Copies

- **Reuse scratch containers**: Hold collision candidates, sort buffers, and pathfinding `open/closed` tables on the system instance and `clear()` each frame; ban `new Array`/`Map` and closures in frame loops.
- **Precompile descriptors & drop string formatting**: Never concatenate hex addresses or debug strings in hot loops (one historical pass dropped `7.424 -> 4.147 ms`). Precompile field offsets and lookup tables once at startup.
- **Block memory copies**: In GDScript, overwrite `PackedByteArray` via `dst.resize(0); dst.append_array(src)` to preserve external aliases; copy partial slices in `u64` chunks then 4/2/1-byte tails. Always test self-copy, zero offset/length, partial ranges, and alias visibility.
- **Diagnose leaks by slope**: Distinguish bounded cache warmup (rises then plateaus) from leaks (monotonic growth per round/scene). Check unregistered listeners, active timers/tweens, un-evicted dynamic atlas pages, and unbounded caches.

## 3. Spatial Indexing & Culling

Once dynamic entities exceed `~100–200` with pairwise collision/targeting, ban `O(N²)` loops:

| Scene Profile | Recommended Structure | Key Detail |
|---|---|---|
| Uniform/near-uniform dynamic entities (bullets, AOI, close collisions) | **Fixed-grid Spatial Hash** | Cell size ≈ `1–2×` query radius or max diameter; rebuild into pre-allocated flat arrays with zero allocations |
| Large sparse/static or highly varied sizes (buildings, raycasts, 3D frustum) | **BVH / QuadTree / Octree** | Build once for static geometry; high-churn moving bodies incur split/merge overhead |
| Scrolling / top-down tile maps | **Chunked streaming + viewport cull** | Render/update visible chunks `±1` margin only |

**Culling checks**: For bottom-anchored sprites with tall artwork, cull by the **full visual AABB** (max action frame + scale margin) plus padding so edges never clip. **Decouple render culling from logic sleep** so offscreen triggers and projectile cleanup keep running.

## 4. Paged Asset Loading

- **Page by action + direction**: Do not pack full 8-direction HD sprite sequences into one giant startup atlas; load only the active facing plus idle/move first.
- **Separate thumbnails from source**: Use lightweight WebP previews (e.g., 512 px) in lists/editors and fetch raw textures only when editing or exporting.
- **VRAM caps & dynamic dependencies**: Use compressed formats/size caps to prevent low-end mobile Web crashes; trace combat phases, summons, death VFX, and end screens when splitting bundles.
