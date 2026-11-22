# posterward《谪仙》——2D 海报 SDF 路线的调研与反哺笔记

> 来源：3dworld-demos 新增 `examples/posterward.py`（复古未来主义动态海报，
> 全屏片元着色器 + 引擎能力拼装）。制作中暴露的能力缺口与实测教训整理于此。
> **状态更新（2026-11-22 同日）**：原"候选模块"中的 2D SDF kit 已随
> **0.7.4** 上提（`world3d/engine/sdf2d.py` + `sdf2d_glsl.py` +
> `tests/test_sdf2d.py`），演示 v2 已改为**直接消费**；同时修掉两处相机地雷
> （见 §2.9 / §2.10）。仍未落码的候选见 §3。

## 0. 时点事实（〔本机 @SIWPAN〕，换机/换版本后复测）

- 演示仓 `D:\projects\repos\3dworld-demos`，venv = PyPI `3dworld` + pyglet 2.1.16。
- `posterward.py --smoke / --shot / --flag hold,nograin,noimpasto` 全过
  （`verify_demos.py --only posterward` → ALL_DEMOS_OK，2026-11-22）。
- bench（720p，vsync 关）：**mean 42 / median 57.2 / p1 51.1 fps**，
  worst_frame 751ms 是首帧 shader 编译一次性开销，jank 0.9%。
  热前版本（梯度无条件全量求值）只有 36.5 fps → 条件求值收益 ~1.6×。

## 1. 路线结论：分层 2D SDF + 全屏片元 = "海报"形态的最短路径

零素材、零几何、单 draw call，能画出"读得出来的人物 + 版式 + 后期"。
适合引擎能力的证明场景（与 crystalward 光谱渲染同一方法论：先调研再动手，
把实测教训钉进 shader 注释）。

## 2. 实测教训（每条都在 posterward 里踩过并修掉，可直接复用）

1. **rim 光公式**：`pow(1−max(dot(n,L),0), k)` 当 rim 用是错的——背光面
   dot<0 全部命中，整条暗面被填满，绯橙主色被洗成奶油色。正确做法是
   **双条件**：`朝光 (pow(max(dot(n,L),0),3)) × 近剪影边缘带`。
2. **边缘带 smoothstep 方向**：`smoothstep(0.055, 0.006, d)` 想做"贴边的
   窄带"，但反转 smoothstep 对**一切 d < edge1 的内部点恒为 1**——rim 糊满
   整个形状内部。窄带要从**内侧**收紧：`smoothstep(-0.055, -0.006, d)`
   （SDF 内部为负时）。同族陷阱还有盒 SDF 边框漏 `abs()`——
   `abs(max(b.x,b.y))` 才是轮廓线，漏了 abs 整个内部命中、全画布被 mix 过冲。
3. **底光项**：强逆光造型必须保留与方向无关的底光（`col += base * 0.16`），
   否则剪影全黑——与 crystalward 折射材质的结论一致，第二次独立验证。
4. **GLSL 没有函数指针**：`sgrad(f, p)` 这类"传 SDF 函数求梯度"的写法编译
   必炸，只能逐层手写梯度函数（每层 4 次全量求值）。引擎若做 2D SDF 工具，
   值得提供 **代码生成或宏** 把"逐层梯度样板"消掉。
5. **性能模式**：分层造型的梯度/着色要挂 `if (min(各层 d) < 阈值)` 分支，
   只在造型近旁求值。实测 36.5 → 57 fps（720p）。
6. **阿基米德螺线带 SDF**（祥云/云纹的核心）：
   ```glsl
   float spiral(vec2 p, float b, float w) {
       float r = max(length(p), 1e-4);
       float a = atan(p.y, p.x);
       float k = floor((r / b - a) / 6.2831853 + 0.5);
       return abs(r - b * (a + 6.2831853 * k)) - w;
   }
   ```
   取最近圈的距离，比"珠链 smin"可靠——珠链法螺旋感出不来（实测）。
   来源：sylvain69780《Arithmetic spirals and Helix SDF》（2023-03-12）+
   iquilezles.org/distfunctions 域重复；精确螺旋 SDF 不存在，此为近似。
7. **厚涂（impasto）单 pass 化简**：fbm 驱动笔触角 → 旋转 UV → 各向异性
   格子（鬃毛脊线 `sin(r.y·高频)`，频率太低会读成木纹）→ 笔触间明度差 →
   亮度分档。灵感来自 tantaneity painterly（Unity URP，jettelly 转载）与
   Trapnest Monet impasto（henrywithu.com），实现为独立简版、未复制代码。
8. **飘带远端**：折线带宽 SDF 远端收细后读成"乱线"横穿画面，需要按
   `length(p)` 收紧淡出半径。
9. **`OrbitCamera.position` 是基类残留属性（已修）**：`Camera.__init__` 里
   `self.position = (0,2,8)`，OrbitCamera 的眼位由 yaw/pitch/dist 现算、从不
   回写 `position`。而 `Renderer` 有三处从 `camera.position` 取值——`uCamPos`
   （PBR 高光视点）、天空反投影、透明物排序——**全部静默算错**。0.7.4 改为
   `position` 属性委托 `eye`（保留 setter 仅为构造期兼容），`tests/test_engine
   ::test_cameras` 加了回归钉。发现路径：posterward 的金饰高光方向不对。
10. **yaw 约定**：`eye = target + dist·(cos(pitch)cos(yaw), sin(pitch),
    cos(pitch)sin(yaw))` —— **yaw=0 的相机在 +X 轴，不是 +Z**；正对海报平面
    要 yaw=90°，且默认 `pitch_range=(5,89)` 会把 pitch=0 拖走，需要显式放开。
    踩这条的代价是整个 3D 层转了 90°、与 2D 底图错位。

## 3. 引擎模块落点（0.7.4 已上提 + 仍未落码的候选）

| 候选 | 落点 | 状态 |
|---|---|---|
| 2D SDF 造型纯函数库 | `world3d/engine/sdf2d.py` + `sdf2d_glsl.py`（CPU 黄金参考 + 可注入 GLSL，沿 crystalward→spectrum.py 双件套） | ✅ 0.7.4 已上提，`tests/test_sdf2d.py` 6 项钉住 |
| 相机位置语义 | `OrbitCamera.position` 委托 `eye` | ✅ 0.7.4 已修（§2.9） |
| 海报版式元件 | `world3d/presentation/poster.py`（双线边框 / 角标 / 题签列 / 朱印 / 暗角 / 颗粒的公共后期链） | ⏳ 候选——目前只在 posterward 里，尚未抽出 |
| 分层 SDF 拟人骨架共享件 | 同上或 demos 仓共享模块 | ⏳ 候选——胶囊骨骼 + smin 关节 + "裙袖半径必须压过身体剪影"版型经验（裙子半径比身体大 0.08+，否则面料被皮肤盖住只剩描金边） |
| 2D 绳/带约束器（真飘带物理） | `physics` 模块 | ⏳ 候选——`physics` 目前无 2D 绳/带（当前飘带是正弦相位动画，非解算） |

## 4. 与引擎现状的关系

- `platform/app.py` 的 `make_fullscreen_quad` 已覆盖全屏 pass 骨架，够用。
- `engine/postfx.py` 存在，但海报式"程序化后期"（impasto/颗粒/暗角在**同一个
  片元着色器内**完成，无第二 pass）是另一条路，暂无复用点。
- 引擎 Mesh 管线无顶点色、无 2D 层合成——本路线完全绕开 Mesh，不构成缺口。

## 5. 上限与不足（诚实记账）

- SDF 胶囊拟人的上限是**风格化剪影**：达不到需求文本里的"超写实厚涂肌理、
  每根发丝清晰可见"。要接近插画级写实，需要的不是更好的 SDF，而是
  **贴图/图像层合成能力**（图像平面 + 笔触贴图）或离线生成资产进 glTF 管线
  （`gltfward` 的 `--glb` 通道已可吃外部资产）——这是真正的引擎缺口，
  建议单独立项评估。
- 动态海报的"动态"目前是裙摆/飘带/云的正弦相位动画 + 推镜呼吸，
  没有布料解算；如需真飘带物理，`physics` 模块缺 2D 绳/带约束器（候选）。
