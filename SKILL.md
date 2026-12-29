---
name: game-performance-optimization
description: "跨引擎游戏性能优化与瓶颈诊断协议。覆盖掉帧、卡顿（stutter/jank）、低 FPS、高帧耗时、首击/切图瞬卡、Draw Call/合批/MultiMesh/Instancing、CPU 渲染热点向 GPU 卸载、Shader 预编译预热、GC/内存泄漏/对象池、空间索引（Spatial Hash/BVH/QuadTree）、60fps 确定性回滚联机线程解耦、多人游戏服务器权威 Tick/AOI 扇出/抗抖缓冲/高并发压测，以及审查 AI 编写的游戏代码是否存在“重 CPU 轻 GPU”隐患。适用于 Godot 4、Cocos Creator、Unity、Three.js/WebGL/Canvas 与 Go/Rust/Lua 游戏服。不用于与游戏无关的普通 CRUD 后台、PostgreSQL 等数据库专项调优或纯静态美术提示词创作。"
---

# 游戏性能优化与瓶颈诊断

工具硬门禁优先，文字规则极简：先用零依赖脚本拦住已知反模式与失真样本，再用单边界改动和配对证据证明净收益。案例量级仅作索引，**禁止跳过实测直接套常数**。

## 1. 工具硬门禁先行（先取证，后动刀）

1. **静态反模式快扫**（规则 `GPU001`–`SRV001`，每条命中自带 `[FIX]`）：
   ```bash
   python3 scripts/audit_hotpath.py <目录或文件>
   python3 scripts/audit_hotpath.py --diff --fail-on-hits   # 审改动时用
   ```
2. **运行时基线与配对 A/B 门禁**（自动拦停帧/失焦/样本不足/奇偶错位，并执行 `0.5%` 帧预算阈值）：
   ```bash
   python3 scripts/summarize_frame_probe.py <probe.json> --warmup 6 --budget-ms 16.667
   python3 scripts/summarize_frame_probe.py <ab.json> --warmup 6 --require-keep   # 严格验收
   ```
   - 退出码 `2` = 样本无效，按报错 `[FIX]` 重采；`[VERDICT: REVERT]` 或退出码 `3` = 噪声、退化或微优化，直接回退。

## 2. 负面路由（每次只读命中瓶颈的唯一 1 份参考文件）

严禁预读全目录；仅在证据指向另一域时追加第二份。

| 当前症状 / 任务 | 唯一先读 | 核心边界 |
|---|---|---|
| 需要接入探针、设计基线或配对 A/B 采样 | [measurement-and-ab-protocol.md](references/measurement-and-ab-protocol.md) | 证据分级、7 大失真陷阱、Godot/Web/Unity 探针模板 |
| 低 FPS、CPU 高 GPU 低、首击瞬卡、HUD 掉帧、像素滤镜/回放导出慢、多开卡死 | [client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) | GPU 卸载、同步回读、预热、不透明单画布 HUD、`YUV420P`+3-PBO |
| GC 尖峰、内存单调上涨、海量实体碰撞/索敌、大地图加载慢 | [memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md) | 对象池复位、零分配、Spatial Hash/BVH、分包与裁剪 |
| 回滚掉帧、突发重算、切延迟吞招、录像 IOPS 高、Tick 超时、扇出雪崩 | [server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md) | 位置无关 Wasm JIT/磁盘缓存、闭环 `displayLeadMs`、突发闸门、`1 Hz` `fdatasync`、单写者多核、`on_change` |
| 怀疑优化方向踩坑或出现反直觉退化 | [session-postmortem-cases.md](references/session-postmortem-cases.md) | 20 条已撤回负收益与线上回归反例账本 |

## 3. 工具无法替代的 5 条工程判断

1. **算总账（`单次节省 × 每帧调用次数`）**：Profiler 只排热点名次，定量必关采样器；预期收益 `< 0.5%` 帧预算（60Hz 下 `0.083 ms`）不加专用代码，往上游砍整段容器转换或重复绘制。
2. **单边界改动 + 等价性先于测速**：一次只改一个边界并留旧路径跑相邻帧配对 A/B（偶旧/奇新）；小输入域穷举、渲染逐像素零误差、模拟/池化确定性逐位一致先行；临时探针收口必删。
3. **隔离环境假象**：客户端必跑真实前台窗口（非 headless），VSync 钉死整帧时以直接受影响分段为准；服务端高并发压测默认走**本地回环/隔离环境**，**严禁把压测机器人设为随业务服默认自启**。
4. **区分算力提速与保护/降级**：限制追帧步数（慢放）、低配静态特效降级、动态切输入延迟帧属于体验折中，必须向用户如实披露权衡。
5. **无净增益立即 `git checkout` 撤回**：负结果只留一行“触发条件 + 实测数据 + 失败机制”，不留死代码。

## 4. 交付汇报契约

```text
环境与基线：<硬件/OS/引擎/前后台 + 脚本输出 P50/P95/P99/Max 或压测拒单/ACK/内存斜率>
瓶颈总账：<分段名、调用次数 × 单次耗时、audit_hotpath 命中>
单点改动与等价证明：<一句话边界 + 穷举/像素/逐位一致验证范围>
门禁脚本结论：<summarize_frame_probe 退出码、配对节省、胜率、KEEP/REVERT>
遗留与热点迁移：<下一步最值钱瓶颈、未测机型或折中权衡>
```
