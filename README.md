# game-performance-optimization

跨引擎游戏性能优化与瓶颈诊断 AI Agent Skill。

适用于 **Godot 4、Cocos Creator、Unity、Three.js / WebGL / Canvas** 客户端，以及 **60fps 确定性回滚联机** 和 **Go / Rust / Lua 多人权威游戏服务器**。核心目标是让 AI 编码助手先立干净基线、算清“调用次数 × 单次耗时”，通过**单边界最小改动**和**同进程相邻帧配对 A/B / 同负载回环压测**证明收益，并诚实撤回没有收益或负收益的优化。

## 安装方式

### 使用 `skills` CLI（推荐）

```bash
npx skills add skvdhshuk-blip/game-performance-optimization
```

### 手动安装

克隆仓库到你的 AI 助手技能目录（保留 `SKILL.md` 与 `references/`、`scripts/` 子目录）：

```bash
# 通用 ~/.agents/skills/
git clone https://github.com/skvdhshuk-blip/game-performance-optimization.git \
  ~/.agents/skills/game-performance-optimization

# 其他常用客户端目录（按需软链或直接克隆）
# ~/.claude/skills/game-performance-optimization
# ~/.codex/skills/game-performance-optimization
# ~/.cursor/skills/game-performance-optimization
# ~/.gemini/skills/game-performance-optimization
```

## 你可以这样问

| 遇到的问题 | 推荐提示词 | 对应参考文档 |
|---|---|---|
| 掉帧、CPU 打满、战斗 HUD 掉帧、像素滤镜/回放导出慢 | 使用 `game-performance-optimization` 诊断当前场景为何掉帧，优先排查同步回读、透明多画布 HUD、叠层 `backdrop-blur`、跨边界碎调用与 GPU 导出回读 | [client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) |
| 第一次挥刀/飘字/爆炸瞬卡 | 检查首次管线/Shader 编译计数器，并补齐离屏预热与分阶段加载方案 | [client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) |
| 测量噪声大、不确定优化是否真有效 | 按相邻帧配对 A/B 协议补一个临时探针，用汇总脚本判断是否保留改动 | [measurement-and-ab-protocol.md](references/measurement-and-ab-protocol.md) |
| 周期性 GC 尖峰、弹幕/怪物数量一多就卡 | 梳理对象池状态复位、热路径零分配和 Spatial Hash / BVH 空间索引选型 | [memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md) |
| 回滚联机掉帧、丢包突发重算、切延迟吞招、录像落盘卡顿、多人房 Tick 超时 | 按位置无关 Wasm JIT/磁盘缓存、零对象遥测、闭环 `displayLeadMs`、帧间最多 1 次提前重算、中性帧切档滞回、`1 Hz` 合并 `fdatasync`、单写者多核与 `on_change` 排查 | [server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md) |
| 想避开常见伪优化和负收益陷阱 | 对照正反账本检查当前优化方向是不是容易翻车 | [session-postmortem-cases.md](references/session-postmortem-cases.md) |

## 核心工作流（5 步铁律）

1. **立干净基线**：客户端必须用正常前台窗口（非 headless），丢弃热身帧并报 `P50 / P95 / P99 / Max`、追帧数、失焦状态与 `draw_calls / draw_records`；服务端默认在本地回环/隔离环境压测。
2. **找真瓶颈**：Profiler 只排热点名次，量化必须关闭采样器；用 `单次节省 × 调用次数` 评估总账，低于帧预算 `0.5%`（60Hz 下约 `0.083 ms`）放弃微优化。
3. **查“重 CPU 轻 GPU”通病**：重点排查脚本逐像素/逐节点更新、每帧 GPU→CPU 同步回读、跨语言传递字典/数组碎调用、Shader 未预热与每帧重建 GPU 资源。
4. **单边界最小改动与等价性先行**：一次只改一个边界并保留旧路径作为 A/B 基准，先证像素/语义等价，再测速度。
5. **配对 A/B 归因与诚实撤回**：客户端优先使用同进程相邻帧配对 A/B（偶数帧旧 / 奇数帧新），VSync 环境下以直接受影响分段为准；无收益或负收益立即回退并留档。

### 关键红线

- 禁止把微基准倍数、跨进程独立差值或开着 Profiler 的数据当成整帧提速。
- 禁止把不同轮次的阶段中位数直接相加（热点会迁移）。
- 禁止在业务服务器启动时默认拉起自动压测机器人。
- 禁止把“硬取消已执行大半的有限权威 Tick”当成超时保护（会放大成卡顿风暴）。
- 禁止把“限制追帧步数 / 过载慢放”包装成算力提速。

## 附带工具：`summarize_frame_probe.py`

零外部依赖的 Python 3 脚本，用于汇总帧间隔分布、追帧/失焦异常和同进程相邻帧配对 A/B 胜率：

```bash
python3 scripts/summarize_frame_probe.py frame_probe.json --warmup 6 --budget-ms 16.667
```

输出会按最近秩法计算 `P50 / P95 / P99 / Max`，并对配对分段（`median(old - new)`，而非 `median(old) - median(new)`）给出参考信号：

- `[SIGNAL: KEEP candidate]`：胜率 `>= 80%` 且配对节省为正。
- `[NOISE/REGRESS: REVERT candidate]`：胜率 `<= 58%` 或配对节省 `<= 0`。

## 目录结构

| 路径 | 说明 |
|---|---|
| [SKILL.md](SKILL.md) | 技能主入口、症状路由表、五步协议、红线与汇报模板 |
| [agents/openai.yaml](agents/openai.yaml) | 展示元数据与默认提示词 |
| [scripts/summarize_frame_probe.py](scripts/summarize_frame_probe.py) | 帧探针 JSON 汇总与配对 A/B 判定脚本（Python 标准库） |
| [references/measurement-and-ab-protocol.md](references/measurement-and-ab-protocol.md) | 测量口径、7 大陷阱、Godot / Web / Unity 轻量探针接入模板 |
| [references/client-rendering-and-gpu.md](references/client-rendering-and-gpu.md) | CPU→GPU 卸载、同步回读消除、跨边界合并、Shader 预热与多开防护 |
| [references/memory-pooling-and-spatial.md](references/memory-pooling-and-spatial.md) | 对象池防串味、热路径零分配、Spatial Hash / BVH 选型与资产分页 |
| [references/server-tick-aoi-and-netcode.md](references/server-tick-aoi-and-netcode.md) | 60fps 回滚 Wasm 模拟核与低延迟宿主、零延迟预测、单写者只读多核扩展、`on_change` 与压测纪律 |
| [references/session-postmortem-cases.md](references/session-postmortem-cases.md) | 脱敏后的跨引擎实战案例与已撤回负收益反例账本 |
| [LICENSE](LICENSE) | MIT 许可证 |

## 许可证

基于 [MIT License](LICENSE) 开源。案例数字仅作历史量级参照，不构成任意硬件或引擎版本的收益保证。
