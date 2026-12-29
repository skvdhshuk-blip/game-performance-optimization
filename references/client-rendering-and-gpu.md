# 客户端渲染优化与 CPU → GPU 卸载

先跑 `python3 scripts/audit_hotpath.py <目录>` 扫 `GPU001`–`GPU003` 与 `HUD001`，再按命中域查下表。

## 1. CPU → GPU 卸载对照

| CPU 错位写法 | GPU / 引擎原生替代 | 注意点 |
|---|---|---|
| 脚本每帧改数百个 `Label`/`Node` 做飘字 | `GPUParticles` / Instanced Mesh + Vertex Shader / 预烤数字图集 | 消除节点树与布局重算 |
| CPU 逐像素改 `Image` 做 RGB565/调色板/闪白/描边 | 索引/原图 + 调色板纹理，Fragment Shader 查表混合 | 小输入域（如 RGB565 65,536 值）可穷举验零差异 |
| 逐节点更新上千草/树/岩石/子弹 Transform | `MultiMesh` / `InstancedMesh` / `DrawMeshInstanced` / 动态合批 | 写入连续 buffer，避免逐节点同步 |
| CPU 每帧用三角函数/Noise 算水面与草浪顶点 | Shader 时间 `uniform` 驱动 | 统一暂停/慢放时间源 |
| 主线程 JS/GDScript 跑抠图、滤镜、切帧 | Web Worker（独立 `.wasm` 异步初始化）/ 原生层 / 离线烘焙 | 不阻塞主线程帧循环 |

## 2. 同步回读、跨边界碎调用与资源驻留

- **禁每帧回读（`GPU001`）**：底图、覆盖层与 mask 均留存 GPU 纹理，在 Shader 内用 `mix`/`step` 合成；验证做逐像素对比。
- **合并跨语言边界**：GDScript↔C++ / JS↔WASM 把“变换→剔除→排序→打包”合并为**一次调用**，只传扁平 packed 缓冲（`Float32Array` / `PackedByteArray`），原生层禁建脚本字典/对象。**批次数降到 1 ≠ CPU 下降**，仍需查中间容器变形耗时。
- **常驻与增量更新（`GPU003`）**：`ArrayMesh`/`BufferGeometry` 仅拓扑变化时重建；动态图集 `Texture2DArray` + `update_layer` 并淘汰无引用旧页；同尺寸复制走 `blit_rect`/`copySubImage`；`uniform` 先比较再设值；批内懒建必去重。

## 3. Shader 预热（消除首击/首飘瞬卡）

先确认管线/Shader 编译计数器在卡顿帧增长，再把首屏与高频战斗材质（飘字、闪白、技能、烟雾）在加载期做离屏 1×1 预绘制。区分首屏必载与后续关卡/音频异步流式加载；WebGL 注意控制 Shader 变体爆炸。

## 4. 像素/高清双模、多遍放大着色器与系统合成器缩放

- **双模 Viewport**：逻辑/碰撞坐标恒定；复古皮肤渲染至低分 `SubViewport`（如 `256×224`）再最近邻放大，高清皮肤夹紧 DPR（如移动端 `<= 2`）。静态地图分块缓存，禁全图 `notify_runtime_tile_data_update()`（`GPU002`）。
- **多遍 / 4 像素批处理放大滤镜**：xBRZ/MMPX/xBR/HQ4x/CRT/2xSaI 拆为多遍流水线、2x 单次批算 4 像素并复用邻域颜色比较（核显单帧 `4.06 → 1.51 ms`，全屏降 `60%～80%`），补 GPU 设备重置自动恢复，上线前做数亿像素零误差校验。
- **最终窗口缩放交给系统合成器**：画布直出增强原生分辨率，免掉多余全屏 blit（无 WebGL2 软绘路径 GPU `27% → 2%`、单核 CPU `84% → 46%`）；删掉从未读取结果的每帧 GPU 完成查询。

## 5. 60fps 战斗 HUD 合层、React/DOM 隔离与多开防护

- **每区单张不透明 Canvas**：多张*透明*小画布（摇杆+各按键）拿不到系统独立合成层，每次按键触发整窗重绘。合并为每席位 **1 张不透明 Canvas** 同拍绘制（`20 Hz`，`<=4` 硬件线程限 `12 Hz`），观众单核 CPU 可从 `~45%` 降至 `~2.5%`、样式重算归零。
- **合成层卫生与低配降级**：高频跳动数字独立成层免重建遮罩；震屏包装层**仅震动期挂载**（省 ~4% 空闲 CPU）；双席位特效与震动 `30 fps` 同步；删除叠层 `backdrop-blur`（`HUD001`）与战斗高亮列表 CSS 颜色过渡；`<=4` 线程默认静态特效与静态结算榜。
- **零整房重渲染与大厅滚动**：把帧号/延迟/连胜/聊天/观战进出隔离出根组件树；非紧急 UI **在游戏帧绘制刚结束时**调度；进房后暂停大厅动画、SSE 与空闲 `60 fps` `rAF`；滚动期延后 `~150 ms` 更新卡片（低配无独显滚动 `7.5 → 57.5 fps`）。
- **同页多开预览**：活跃 WebGL 上下文超额时按视口挂载、离屏冻结静态截图；`IntersectionObserver` + `visibilitychange` 暂停不可见实例的 `rAF`/音频/物理。

## 6. 离线回放 / WebGL2 转视频 GPU 导出管线

- **双层 HUD 状态缓存 + 分区哈希**：过滤非视觉遥测字段，按 `左/中/右` 横向分区哈希（`O(A×B) → O(A+B)`），480 帧 HUD 抓取可压降 `>95%`（`240 → 9`）。
- **GPU `YUV420P` + `3-PBO` 异步回读**：Fragment Shader 内直出 `BT.601 YUV420P` + `vflip`（免 CPU `swscale`，回读与管道带宽降 **`2.67×`**），配 3 槽位 `PIXEL_PACK_BUFFER` 异步回读环、裸 BGRA 管道与硬件编码器（`0.63× → 2.49×` 实时）。
