# 客户端渲染优化与“CPU → GPU”卸载清单

AI 编写的游戏代码最普遍的通病是：**习惯用脚本主循环逐对象/逐像素驱动表现，让 CPU 扛下了本应交给 GPU 并行处理的工作，同时忽略着色器首次编译预热。**

## 1. CPU → GPU 卸载对照表

遇到“CPU 单核打满、GPU 占用很低、大量精灵/飘字/特效同时出现就掉帧”时，逐项排查：

| 常见 CPU 错位写法 | 应迁移到的 GPU / 引擎原生方案 | 关键收益与注意点 |
|---|---|---|
| 脚本每帧遍历数百个 `Label`/`Node` 改位置、透明度和缩放来做伤害飘字 | `GPUParticles` / 自定义 Instanced Mesh + Vertex Shader 按生命周期算位移与淡出；或预烤数字纹理图集合批 | 消除节点树变更、布局重算与逐节点 Draw Call |
| 在 CPU 循环里逐像素改 `Image` 做 RGB565/调色板换色、受击闪白、描边、波纹 | 上传原图/索引图 + 调色板纹理，在 Fragment Shader 查表与混合 | 小输入域（如 RGB565 65,536 值）可穷举校验像素零差异 |
| 在 CPU 循环里逐个更新上千棵草/树/岩石/子弹节点 Transform | Godot `MultiMeshInstance2D/3D`、Three.js `InstancedMesh`、Unity `Graphics.DrawMeshInstanced`、Cocos 合批图集/动态合批 | 一次提交批量实例；动态更新优先写入连续 `buffer` 避免逐节点同步 |
| 每帧用 `Noise`/三角函数在 CPU 重算水面、火焰、草浪顶点 | 顶点着色器 / 片段着色器驱动时间 `uniform` | 零 CPU 帧间开销；注意统一暂停/慢放时间源 |
| 把 2D/UI 离线滤镜、抠图、批量切帧塞进主线程 JS/GDScript | 浏览器丢进 Web Worker（WASM 单独 `.wasm` 异步加载）；引擎侧移入 C++/GDExtension 或离线烘焙 | 避免主线程卡顿与掉帧 |

## 2. 消除 GPU → CPU 同步回读

- **典型信号**：热路径中出现 `Texture2D.get_image()`、`Viewport.get_texture().get_image()`、`gl.readPixels()`、`Texture2D.GetPixels()`，随后在 CPU 上做叠加/mask 再重新上传 GPU。
- **为什么致命**：回读强制等待 GPU 渲染管线排空并发生 PCIe/统一内存拷贝，吞吐直接断崖下跌。
- **正确做法**：把底图、覆盖层与 mask 都保留为 GPU 纹理，在 Shader 里通过 `mix`/`step` 完成合成。验证时对 GPU/CPU 最终输出做逐像素比对。

## 3. 合并跨语言 / 跨运行时边界

- **典型信号**：GDScript ↔ C++（GDExtension）、JS ↔ WASM / JSB 之间每帧发生多次碎调用，或跨越边界传递 `Array`、`Dictionary`、`Object`。
- **反例警示**：仅把单个小函数搬进 C++ 但参数仍保留 `Array`/`Dictionary`/`Object` 转换，隔离基准反而可能变慢（实测案例慢了 6.21%）。
- **正确做法**：
  1. 将整条热流水线（如“变换 → 投影 → 剔除 → 光照 → 排序 → 打包”）合并为**一次跨边界调用**，只返回扁平 packed 缓冲（`PackedByteArray` / `Float32Array`）。
  2. 原生层内部用连续结构体数组（如 `std::vector<Struct>`），**禁止**在原生层内部再构造脚本层字典/对象容器。
  3. **批次数下降 ≠ CPU 下降**：就算合批到 1 个 Draw Call，只要 CPU 仍在逐条把 `commands -> calls -> draws -> packed` 反复变形，提交耗时仍会随记录数线性增长。

## 4. GPU 资源驻留、脏区更新与变更守卫

- **拓扑常驻**：`ArrayMesh.add_surface_from_arrays`、Three.js `BufferGeometry` 等只在创建或拓扑变化时构建；常规移动仅更新矩阵、顶点缓冲区域或包围盒。
- **纹理页常驻与增量更新**：动态图集使用 `Texture2DArray` + `update_layer` 增量刷新；**必须带引用淘汰策略**（例如清理无人引用的脏页），否则显存只增不减。
- **同尺寸快路径**：图像复制优先走 `blit_rect` / `copySubImage`，严禁误走带重采样的缩放路径。
- **参数脏检查**：调用 `set_shader_parameter` / `uniform` 更新前先比较旧值，未变化则跳过。
- **懒建必去重**：按批去重懒创建的临时纹理/材质；未去重的懒加载初版反而可能让中位耗时与 P95 恶化。

## 5. Shader / Pipeline 预编译预热（消除首击/首飘瞬卡）

- **典型症状**：“平时 60fps 稳如老狗，但第一次挥刀砍怪、第一次爆伤飘字、第一次放技能、切新关卡时明显卡一下”。
- **诊断顺序**：先确认引擎的 pipeline/shader 编译计数器在卡顿帧是否增长；不要未查证据就盲目归咎于 Shader。
- **处理方案**：
  - 将首屏与高频战斗必用材质、粒子、飘字、受击闪白、描边材质纳入启动加载阶段的**离屏预热（Warmup）**列表，用最小 1×1 / 屏幕外实例在首帧前各绘制一次。
  - **资源加载分阶段**：区分“首屏+核心材质立即加载并预热”与“后续关卡/大音频/低频贴图后台流式异步加载”，避免一次性卡死 Loading，也避免玩到一半突然同步 IO 卡顿。
  - **WebGL / Godot Web 注意**：浏览器端着色器编译阻塞主线程尤为严重，可结合“预热完成再揭开 Loading 幕布 + 减少冗余 Shader 变体分支（变体爆炸）”。

## 6. 像素/高清双模 Viewport 与移动端 Web 策略

- **核心思路**：逻辑坐标与碰撞范围始终保持恒定，渲染输出分辨率由皮肤/画质档位决定。
  - 例如复古像素风皮肤先渲染到低分辨率离屏 `SubViewport`（如 `256×224`），再以最近邻放大至屏幕——可极大降低移动端填充率（Fill Rate）和 Fragment Shader 压力，同时保证画面锐利。
  - 高清皮肤直接走高清分辨率渲染，并配合 DPR 上限夹紧（如移动端 Web 限制 `devicePixelRatio <= 2`）。
- **Eliminate 全图每帧重绘**：静态地图瓦片/分层背景缓存为分块 Chunk，仅镜头跨越边界或图块变化时更新可见 Chunk，严禁每帧更新整张关卡地图。

## 7. 多实例 HTML5 / WebGL 游戏同页预览防护

当一个桌面/Web 页面需要同时嵌入或打开多个 HTML5/WebGL 游戏预览（如 10 开对比）时：

- **WebGL 上下文数量上限**：浏览器通常限制活跃 WebGL Context（常见 8~16 个），超过会导致最早的画面丢失上下文白屏。采用**可见视口按需挂载 + 超额快照降级（冻结成静态截图）**。
- **后台/不可见实例降频**：结合 `IntersectionObserver` 与 `visibilitychange`，对移出视口或非激活的预览暂停 `requestAnimationFrame`、音频上下文与物理步进。
- **隔离渲染模式**：避免在同一页面大量使用 `backdrop-filter` 模糊叠加在 WebGL `<canvas>` 上引发合成器重绘掉帧。
