# 更新日志

本项目采用 CalVer（`YYYY.MM.DD`），与既有 tag `v2026.10.09` 一脉相承。
格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)。

## [0.11.1] - 2026-12-02

> 主题：把三条「只有文档」的约束变成机器能发现的东西
> （跨仓口径见 `superengine/docs/quality/约束可执行口径.md`）。

### Fixed

- **`sweep_sphere` 换成保守推进**（Mirtich 1996，保证不漏首次接触），替掉子步采样。
  实测依据（本机，`r=0.2`、1 格宽窄脊）：

  | 位移/帧 | 旧（子步，封顶 512） | 新（保守推进） |
  |---|---|---|
  | 5 / 25 / 125 m | 命中，但**报晚**（t=0.3600 / 0.0720 / 0.0156） | 命中，更早（0.3434 / 0.0687 / 0.0137） |
  | **625 m** | **漏检（None）** —— 射线证明路径确实穿过窄脊 | 命中（t=0.0027） |
  | 切向飞掠 500 m/帧 | 512 次查询 / **38.3 ms** | **0 次查询 / 24 µs** |

  平地垂直落地另有一处准确性：旧实现报 t=1.0000（帧末，等于穿入一整帧的位移），
  新实现给出解析解 **0.9000**。
- **保守推进第一版的幽灵接触**（自己引入又自己修掉）：只用 `d/|v|` 步长时，
  近平行高速运动（球贴地飞、永不接触）会把迭代预算烧光，最后吐出一个**不存在的
  接触**。修法是加一层**几何剔除**——路径的 Y 区间与途经格子的表面高度区间不相交
  就整帧判无接触；这一步是可证明的保守剔除，且命中时**一次距离查询都不做**。
- **`HeightFieldShape` 的地形体约束从"文档"变成"硬检查"**：文档写着"必须静态、
  必须在单位变换上"，但违反的后果是**静默错位**（接触与包围盒都是世界坐标直读，
  不跟随刚体变换；表现为"人在地下走"）。三处拦：构造期（`TypeError`/`ValueError`）、
  装配期 `World.add`（防"先建后改"）、运行期 `RigidBody.aabb`（防事后改 `xf`）。
  报错直接给解法：平移写进 `HeightFieldCollider(origin=(x, z))`。

### Added

- **`softraster` 预算闸门**：`MAX_PIXELS=1920×1080` / `MAX_TRIANGLES=4096`，
  超出抛 `SoftRasterBudgetError`；`render_mesh(..., budget=False)` 需显式写出。
  阈值来自实测 **~0.7 ms/三角面**（与分辨率基本无关）：320×240/968 面 685 ms、
  4050 面 3067 ms、1280×720/968 面 1035 ms。
  这是「软光栅不是渲染后端」这条约束的可执行形态——不然它只是句口号。
- **`Hud.draw()` 的深度测试守卫**（`presentation/hud.py`）：`glIsEnabled(GL_DEPTH_TEST)`
  为真时抛错。残留：投影矩阵在 GL 3.3 core 无矩阵栈可读，仍由调用方负责
  （债务台账 D3 已收窄并写明）。

### Tests

- 全量回归：**70/70 模块，838 项用例**。
- `test_terrain_collision` 22 → **26 项**：解析 TOI 对照、625 m/帧窄脊不漏、
  切向飞掠无幽灵接触、几何剔除零查询。
- `test_softraster` 12 → **16 项**：三角面超限、帧缓冲超限、夹具规模放行、显式绕过。
- `test_overlay` 16 → **17 项**：深度测试开着画 HUD 必须抛错。
- `test_jolt_lite` 26 → **30 项**：非静态拒绝、非单位变换拒绝、构造后移动被拦、
  装配期拦下被翻成动态的体。

## [0.11.0] - 2026-12-02

> 从 HE3D-Cpp（同组织 XINGJI Studio、MIT、CPU 软件光栅化器）的三点可迁移物
> 中各推进了一步；随后把 P4-2a（地形碰撞）做掉。版本号等下次发版再动。

### Added

- **`logic/terrain_collision.py` —— 地形碰撞（P4-2a）**：`HeightFieldCollider`。
  硬约束是**碰撞面逐点等于可见面**，为此复刻了 `geometry.heightfield` 的三个约定：
  网格居中于原点、每格沿**反对角线**切分、高度用**分段平面**（不是双线性——
  双线性在格内最多差 `|h00+h11-h10-h01|/4`）。三条都有测试对照真实网格顶点。
  - `sphere_contact` 查球脚印覆盖的 2×2 格内**全部三角形**（只查中心高度会在崖边
    漏碰，那是「站在崖边悬空」的成因）；
  - `raycast` 走 2D DDA + Möller–Trumbore，跨格精确命中，不用调步长；
  - 两套法线：`face_normal_at`（与可见面一致，接触用）与 `normal_at`（双线性解析
    法线，更平滑，沿坡滑动用；面法线在格边会跳变，直接拿去滑动会「一格一抖」）。
- **`PhysicsWorld.attach_heightfield()`**：可选地形，默认 `None` —— 既有 demo 的
  落脚点不受影响。盒体按底面 3×3 采样推回地表之上，并消掉速度里扎进地表的法向
  分量（沿坡滑动）。`ground_height()` 现在同时考虑静态 AABB 与地形，取较高的面。
- **`physics/jolt_lite.py` 的 `HeightFieldShape`**：把地形接进 GJK/EPA 的 Shape 体系。
  - **它不进 GJK**：支撑函数只对凸体有定义，喂进去实际解的是"高度场的凸包"——
    看着像碰上、其实差很远。`local_support` 直接抛 `TypeError`，接触走专用分支。
  - `manifold()` 只返回**最深**的一个接触（旧签名不变）；新增 `manifolds()` 返回列表，
    `World.step` 改用它 —— 单点撑不住盒底，盒子会绕接触点转。
  - 接触点按**形状**给规范采样，而不是统一的 26 方向支撑采样：后者在平地上角/边中点/
    面心穿透深度相同，去重后可能留下偏心组合，实测让盒子 600 帧自旋 115°。
    现在是：球走 `sphere_contact`（精确，含崖面）、胶囊沿轴采样、盒取 **8 个角**、
    其他形状才退回支撑采样。
  - `RigidBody.aabb()` 对地形返回整块包围盒（含高度范围），供宽相剪枝。
- **`logic/softraster.py` —— CPU 软件光栅化夹具路径**（零 GL，纯 numpy）。
  四个正确性口径都有测试钉住：
  - **top-left 填充规则 + 1/16 子像素整数格**：两个三角形拼成的四边形**恰好**
    覆盖 100×100=10000 像素且交集为空；
  - **1/w 深度**：z=-10 处深度为 0.1；换绘制顺序结果逐字节一致；
  - **透视校正 UV**：地板竖条纹在远处必须更密（线性插值会等距，这是判据）；
  - **近平面裁剪**：跨相机平面的三角形仍可见且无 NaN。
  定位是**夹具/基线像素源**，不是渲染后端；边界与扩展条件见
  `docs/P4-1_软件渲染夹具路径_设计.md`。
- **FXAA**（`engine/shaders.py` 的 `FXAA_FRAG` + `postfx` 的 LDR 中间目标）。
  放在 tone-map 之后（比较感知亮度，HDR 上做会过度模糊）。默认**关闭**：
  默认画面一变，既有截图与像素基线会全线漂移。
  量化判据（`tests/test_postfx_fxaa.py`，128×128 对角硬边，本机实测）：
  相邻跳变 **231 → 143**、中间灰像素 **0 → 135**、4 邻域全同的 **15625 个
  平坦像素逐字节不变**——最后一条证明它不是「全局模糊」。
- **`docs/P4-2_凸包与凸分解_立项.md`**：凸包/凸分解的缺口证据、四个候选方案、
  五条验收判据、与接触求解器的耦合风险、四个触发条件。**立项不排期**（P4-2a 已落地）。

### Changed

- README 新增「两条渲染路径（2026-12-02）」章节：GPU 主路径 vs 软件夹具路径的
  分工、共用什么、不共用什么，以及「软件路径不许当第二渲染后端」的判据。
- `docs/P4-2` §7：P4-2a 标记为已落地；凸分解仍不排期。

### Tests

- 新增 `tests/test_terrain_collision.py`（22 项）：与可见网格逐点一致、面法线对照、
  线性斜坡双线性精确性、非方格、崖面接触、沉地推上、射线跨格、扫掠，以及与
  `PhysicsWorld` 的落地/`ground_height` 接缝。
- `tests/test_jolt_lite.py` 17 → 26 项：新增 `HeightFieldShape` 的支撑函数拒绝、
  包围盒范围、多接触（≥2）、球接触深度、块外无接触、球落地、盒落地不翻倒、
  带地形模拟的逐位确定性。
- 新增 `tests/test_softraster.py`（12 项，零 GL）与 `tests/test_postfx_fxaa.py`
  （3 项，无 GL 时 SKIP），均已接入 `scripts/run_all_tests.py`。
- 全量回归：**70/70 模块，825 项用例**。
- 端到端实测（本机）：9 个盒体从 8m 高落到起伏地形，全部 `on_ground`，底面与地表
  偏差 0.05~0.23 m（偏差来自「盒体不旋转、按最高采样点竖直推起」，坡度越大越明显，
  取舍已写在 `_resolve_heightfield` 的 docstring 里）。


## [0.10.0] - 2026-12-02

> 叠层/字幕收敛：把"三份 HUD、一份字幕"合并成「一个机制 + 一个纯逻辑核心」。
> 版本号暂不动（等本轮跨仓改动全部落地后统一发版）。

### Added

- **`logic/overlay.py`**（零 import、可 headless 断言）：
  - 槽位常量 `Z_BAR` / `Z_TEXT` / `Z_CARD_BG` / `Z_CARD_TEXT`——供 `engine/hud.py`
    与 `presentation/hud.py` 共用一套编号，不再各写魔数。
  - `Card`：限时叠层（起止时刻 + `fade_in`/`fade_out` + `order`），`alpha_at(t)`
    走 `smoothstep`，端点严格为 0；越界区间与负淡入直接 `ValueError`。
  - `OverlayTimeline`：`sorted_active(t)` 按 `(order, 加入序)` 排——绘制顺序不再
    依赖"谁先被 add 进 Batch"这种插入序副作用。
  - `acts_to_cards(acts, ...)`：幕表 `[(t, 标题[, 副标题])]` → 每幕一组卡片。

### Changed

- **`presentation/hud.py`** 的字幕曲线改由 `acts_to_cards` + `Card.alpha_at` 计算，
  删掉原先手写的三段分支（`since < FADE_IN / < FADE_IN+HOLD / ...`）与
  `_act_idx`/`_alpha` 之间的隐式状态。**行为变化**：曲线由线性改为 `smoothstep`
  （端点不变：0 起、1 满、末 0；中段更自然）。
- **HUD 单一定义**：`platform/app.py` 里内联的那份 `Hud` 删除，改为
  `from world3d.engine.hud import Hud`。两份副本此前各自演化——一份有
  `set_perf` 缺 CJK 字体解析，一份反之。`test_overlay.test_hud_has_single_definition`
  用 `is` 钉住，防止再复制一份。
- `engine/hud.py`：补 CJK 字体解析、`set_perf`、窄窗口标题让位，并用显式
  `Group(order=...)` 固定底条/文字/性能面板的层次（原实现靠"底条先入 Batch"
  保证文字在上，调个构造顺序就会被盖住且不报错）。新增 `set_opacity()`。

### Removed

- 未新增 `engine/overlay.py`：起草时写过一版通用 `SubtitleOverlay`，发现
  `presentation/hud.py` 已经在做同一件事（幕字幕淡入淡出），于是删掉新写的，
  改为让既有实现吃掉共享逻辑——避免造第四份叠层实现。

### Tests

- 新增 `tests/test_overlay.py`（16 项，已接入 `scripts/run_all_tests.py`）：
  卡片曲线端点/单调性、时间轴排序、幕表转换、HUD 单一定义、以及真开 GL 窗口
  画一帧的冒烟（无 GL 时打 SKIP）。
- 全量回归：**67/67 模块通过，779 项用例**。

## [0.9.13] - 2026-11-25

### Added

- `MONSTER_STATS` 补 `night_witch`（Night Witch 16/12/+3）：demo 复用怪物 GLB
  当玩家模型时需要该 id 的数值；不是可玩职业/角色系统，也不暴露新的公共 API。

### 未完成 / 不在本版（如实记账）

- **玩家可玩闭环冻结**：`riftward_play` 的 16 波 / Boss AOE / 仇恨前摇仍是
  demo 实验；自动测试 217s 在 W7 阵亡，**10 分钟竖切未达标**，未进入本版。
- **幸存者实验冻结**：俯视自动索敌 / XP 三选一 / 10:00 Boss 能跑，自动到
  600s Boss 出生、621s 阵亡；没有继续做内容量，未进入本版。
- **FFA 30 实例 + 高度场地形**：只在 demos 仓；本机 1280×720 约 21–23fps，
  没有实例化/LOD/地形分块优化；地形顶点色偏沙白，未做生物群系配色。
- **30-way headless 批量指标未做**：当前只有 3v3/1v6 的 `civil_war` 批量统计；
  30 路击杀分布/平均存活/胜率仍是待办。
- **地形碰撞只做贴地**：怪物按 `height_at` 取 y，没有坡度限制、滑落、寻路绕崖；
  属于“可看的地形”，不是完整地形移动系统。

### Notes

- 本版是收尾版本：只对齐引擎侧 `night_witch` 数值，避免 demo 因缺 id 无法加载；
  不把未完成的玩家/地形内容伪装成完成能力。

## [0.9.12] - 2026-11-25

### Added

- `Combatant.gain_skill_point/spend_skill`：power=+1 攻击、precision=+1 伤害；
  `make_boss()` 定版 160 HP / AC17 / +9 / 单次攻击；`attacks_per_turn` 支持多打。
- `world3d/logic/civil_war.py`：headless 3v3/1v6 模拟器（同 AI/攻击 CD/分离力），
  固定 seed 批量输出胜率/TTK/残血；`tests/test_civil_war.py` 4 项断言。
- 按 200/300 场数据调 A 队：legionary 26/AC14/+5、archer 22/AC13/+5、
  shaman 20/AC12/+4；裸装 A42.5/B57.5，A+1dmg 70.0%，B+2dmg 5.5%。
- Boss 1v6：300 场约 56.0% Boss / 43.0% 六怪，平均 28.7s。
- `tests/test_trpg_combat.py` 扩到 13 项；`run_all_tests` 66 模块 / 767 用例。

### Notes

- 技能点/Boss/内战平衡台均为 P5 战斗竖切的一部分；没有改玩家输入层。
- 1v6 与 3v3 使用同一套 `resolve_attack`，Boss 的强度来自 HP/AC/攻击，不来自特判。

## [0.9.11] - 2026-11-25

### Added

- `world3d/logic/trpg_combat.py`：从 `an-engine/allin_engine/trpg/dice.py`（MIT）
  移植 `roll_d20` / `roll_dice` / `roll_weapon_damage`，接 `core/loot_core`
  的权重/保底/词缀；`Combatant` / `resolve_attack` 做 d20+AC、自然 20 双骰。
- `tests/test_trpg_combat.py`：11 项零 GL 断言（武器骰 / 命中 / 未命中 / 暴击 /
  HP 钳制 / NdS / 怪物工厂 / 掉落确定性 / 词缀加成 / 嵌套词缀 / 波次缩放）；
  `run_all_tests` 注册数 64→65，用例 761。

### Notes

- 代码来源 an-engine（MIT，Copyright (c) 2026 全哥）；武器骰数值参照 SRD 5.1
  （CC-BY-4.0）。**未复制 Character/Service/法术位体系**，只取纯函数 + 一张
  常用武器子集，避免把 3dworld 绑到另一个引擎的 Context。
- 掉落没有重写抽取逻辑：`LootRoller` 直接实例化 `LootService(Context(), ...)`。

## [0.9.10] - 2026-11-25

### Added

- `world3d/engine/gltf_anim.py`：`GLTFAnimator` 把 clip 采样、bind 恢复、时间推进
  抽成纯逻辑播放器；每个实例使用自己的 `node_map`，多只同 GLB 怪物不会共享
  clip 状态/同步摆臂。零 GL，可 headless 单测。
- `tests/test_gltf_anim.py`：5 项断言（双实例独立 / bind 恢复 / 大小写切换 /
  循环速度 / 静态 GLB 安全）；`run_all_tests` 注册数 62→63。
- `world3d/logic/voxel_collision.py`：体素世界球体碰撞（复用
  `physics3d.sphere_aabb`）+ 分轴滑动 + 子步防穿透；供 3D 洞穴玩家/怪物移动。
- `tests/test_voxel_collision.py`：7 项断言（空世界 / 墙阻挡 / 沿墙滑动 /
  地面支撑 / 越界实心 / 子步防穿透 / 确定性）；`run_all_tests` 注册数 63→64。

### Notes

- 真实 GLB 验证：`orc_legionary.glb` 加载两次，分别 Idle t=0.2 / Attack t=0.5，
  13 个关节中 **7 个矩阵不同**，证明实例状态独立；未复制第三方代码。
- 下一步 P3 剩余：等距相机 + 体素碰撞；之后 P4 三条神经能力进 B demo。

## [0.9.9] - 2026-11-25

### Added

- `world3d/logic/dda.py`：3D 体素 DDA（Amanatides & Woo），从
  `examples/blockworld.py:477 _raycast` 的 3D DDA 抽成无 demo 依赖的 `logic` 层，
  提供 `iter_cells` / `line_of_sight3d` / `visible_through3d`。
- `world3d/logic/fov3d.py`：3D 体素 FOV，复用 DDA 做逐格射线，支持上下左右全方向；
  墙格本身可见、墙后不漏光；`Fov3DCache` 移动时刷新、每帧只查表。
- `tests/test_fov3d.py`：8 项零 GL 断言（空球全可见 / 整墙截断 / 门缝 / 垂直洞 /
  DDA LOS 一致 / opaque 目标可见 / 原点可见 / 缓存能力账）。
- `world3d/logic/pathing3d.py`：复用 `pathing_core` 的 A* 口径扩到 3D 26 邻接，
  3D 防斜穿墙角（面/边中间格检查），`astar3d` / `flood_fill3d` / `from_occupancy`。
- `tests/test_pathing3d.py`：8 项零 GL 断言（体对角 / 门洞 / 垂直 / 防夹缝 /
  洪水填充 / octile3d / occupancy 适配 / 确定性）。
- `run_all_tests` 注册数 60→62；README 测试表与能力清单同步。

### Notes

- 算法来源：Amanatides & Woo 1987 的体素遍历；实现复用本仓
  `blockworld._raycast` 的同一套 DDA，**未引入第三方 raycaster**。
- 本机基准（32×16×32 程序化洞穴，Python 3.13 CPU）：半径 8 精确模式 ≈14.2ms，
  半径 12 ≈86.7ms；FOV 只在移动时刷新，每帧查询 O(1)。

## [0.9.8] - 2026-11-25

### Added

- `world3d/engine/neural_sr.py`：程序化纹理神经超分能力。HR 来自 `engine/proctex`，
  LR 由合成退化生成，训练极小 CNN（ESPCN 思路，5,276 参数），`upscale()` 把结果回灌
  为 RGBA 字节。**不接外部图像/视频/摄像头**，引擎仍保持程序化。
- `pyproject.toml` optional extra `torch = ["torch>=2.14,<3"]`：torch 是弱依赖，
  核心 wheel 依赖不变，发版策略不受影响；CUDA 版按官方 index-url 自行覆盖。
- `scripts/train_neural_sr.py`：可复现训练入口，权重默认写 `WORLD3D_MODEL_CACHE`，不入库。
- `tests/test_neural_sr.py`：无 torch 环境也全绿的惰性导入 / 退化确定性 / 能力账单测。
- `world3d/core/_weak_torch.py`：抽出共享弱依赖层（探测 / `require_torch` / 缓存目录 /
  能力账底座），`neural_sr` 已改为复用——这就是“重依赖可复用范式”的落点。
- `world3d/engine/neural_denoise.py`：程序化纹理神经降噪。干净图来自 `proctex`，
  噪声由 `add_noise` 合成；残差小 CNN（DnCNN 思路，11,011 参数）只学逆退化，
  alpha 不动。**不接外部图像**。复用共享弱依赖层。
- `scripts/train_neural_denoise.py` + `tests/test_neural_denoise.py`：可复现训练入口
  与无 torch 全绿单测；`run_all_tests.py` 注册数 58→59。

### Notes

- 来源记账见 `docs/借鉴记账.md`：仅借 ESPCN/FSRCNN 的思路，算法自研，未复制代码或权重。
- 本机 CPU 实测（默认配置：96×96 marble，种子 7，5000 步 / lr 0.003）：
  PSNR 双三次 29.7577 → 模型 30.6984 dB（+0.9407 dB），训练约 26–36s，
  推理约 26ms/张；固定 `torch.manual_seed(seed)` 后**两次运行逐位一致**。
  作为闭环证据而非画质承诺。
- 降噪本机 CPU 实测（默认配置：96×96 marble，sigma=25，种子 7，1500 步 / lr 0.002）：
  PSNR 含噪 20.5148 → 去噪 30.1387 dB（**+9.6239 dB**），11,011 参数，训练约 22–24s；
  在独立 venv（`E:/venvs/3dworld-neural`，torch 2.14.0+cpu 由本机镜像安装）与借用系统
  site-packages 两种环境下**结果逐位一致**；不接外部图像。

### 神经阴影降噪 + 候选否决记录

#### Added

- `world3d/engine/neural_shadow.py`：程序化地形射线步进生成“单射线硬阴影 →
  多射线软阴影”训练对，单通道残差 CNN（复用 `neural_denoise.TinyDnCNN`，
  5,665 参数）做阴影降噪。留出验证集（20 训练 / 4 验证，48×48）本机 CPU：
  PSNR 19.8707 → 21.7831 dB（**+1.9124 dB**），IoU 0.8233 → 0.8246；
  训练约 59s。**不读外部阴影图**。
- `scripts/train_neural_shadow.py` + `tests/test_neural_shadow.py`；`run_all_tests`
  注册数 59→60。

#### Rejected

- **神经寻路启发式**（`logic/neural_path.py`，未入库）：程序化地牢 + 精确
  Dijkstra 距离场训练膨胀卷积，1200 步 / 128 图后，留出基准上 MAE 4.403
  vs octile 4.334（更差），A* 扩展数 38.75 vs 40.00（仅 -3%），路径代价相同。
  扩展数下界（用精确距离场当 oracle）显示有 54% 空间，但当前网络学不出来。
  **判定：不纳入引擎**，避免为了“有 CNN”而收一个不如解析启发式的模块。
- **地形 LOD 预测**：`terrain_lod.select` 只看节点到相机距离，高度数据不参与，
  CNN 没有可学习信号，直接否决（未写代码）。

## [0.9.7] - 2026-11-25

### Added

- `world3d/anim/contact_ik.py`：接触约束双足 IK —— 程序化步态 `gait_targets` /
  世界锚定 `contact_lock` / 两连杆腿 IK `two_bone_ik` / 整帧位姿 `solve_pose`。
  纯 `math` 元组、零 GL、headless 可断言；支撑脚锚在世界坐标，不再随骨盆滑移。
- `tests/test_contact_ik.py`：13 项零 GL 单测（确定性 / 世界锚定 / 两段骨长守恒 /
  RAW 滑移存在 / LOCK 滑移归零 / 正常步态不钳制 / 越界钳制后仍守恒 / 周期连续性）。
- demos 仓 `contactward` 由自包含能力快照退为薄壳，消费本模块。

### Notes

- 问题定义参考 FlowHMR/third_party 的接触规划术语；算法自研，**未复制任何第三方
  代码、权重或模型文件**，不引入新的运行时依赖。

## [未发版] — 顺序无关透明（W2 第三项，**代码接通、验证失败**）

### Added

- `Renderer.use_oit`（默认 True）：透明物走 **WBOIT** 累积，不再按深度排序做普通混合。
- `_draw_list(..., force_program=)`：可强制用某个 program（透明物走 `wboit`）。
- `wboit` 分支**跳过环境/灯光 uniform**：`wboit` 是纯合成着色器，没有 `uIrradiance`
  等 uniform（首版没排除，直接抛 "uIrradiance was not found"）。
- OIT 合成到**独立 target**（`_oit_out`），再用它当 `scene_color` ——
  合成回 `scene_target` 会 sampling 与 render 同一纹理（反馈循环）。

### Blocked：透明路径把颜色洗白了（已定位，非 OIT 问题）

**决定性实验**（320×240，同一块红板，只改 alpha）：

| 模式 | 中心像素 | 判定 |
|---|---|---|
| `alpha=1.0, OPAQUE` | **[134, 37, 36]** | 红色 ✅ |
| `alpha=0.5, BLEND` | **[167, 167, 166]** | **灰白** ❌ |

**不透明正确、透明变灰白** —— 问题不在 OIT，在**透明路径本身**。

三条已排除：
1. `glBlendFunc` 是标准的 `SRC_ALPHA, ONE_MINUS_SRC_ALPHA`（renderer 178 行）
2. `pbr` 的 `outColor = vec4(color, alpha)` 正常（shaders 529 行）
3. 不是"没画"：`frame_stat` 显示 `oit_on` 的 unique=158、std=12.5（有变化，只是颜色不对）

**下一步要查的两个地方**：
- `wboit_composite` 的**权重函数**：WBOIT 的权重归一化天然趋向白色（多层叠加时尤甚），
  单块板不该变白 —— 所以更像**权重函数写错**或**色彩空间错配**（线性 vs sRGB）；
- `oit_out`（合成目标）与后续 `composite`（tonemap）之间的**色彩空间是否一致**。

**这不是"未查明"，是"已定位到透明路径的颜色处理"** —— 范围从"整个 OIT"缩到了
"合成时的权重/色彩空间"，下一轮能直接进去。

### 我在这项上花的时间

约 50 分钟：接线 30 分钟（含 4 次替换未命中的返工）+ 验证 20 分钟（4 次机位失败）。
**接线本身不难，难的是"确认它对了"。**

## [未发版] — 阴影贴图（W2 第四项，**map 生成成功、pbr 采样未生效**）

### Added

- `engine/shadow.py`：`ShadowMap`（1024² 深度纹理 + 单级正交光源矩阵）。
  `compute_vp()` 借 `csm_matrices(n=1)` 算正交盒 —— 用视锥 8 角点投到光源空间取 AABB，
  比手算 ortho 可靠（手算最容易把 near/far 卡掉一半阴影）。
- `shaders.py`：`SHADOW_VERT/FRAG` + pbr 里的 3×3 PCF 采样 + 4 个 uniform。
- `Renderer.use_shadow`（默认 **False**，见 Known issue）。

### 修掉的三个坑（都记下来，省得下次重踩）

1. **`Mesh.draw()` 里用的是 `self.program`** —— 每个 Mesh 在构建时绑死了 pbr，
   外面 `prog.use()` 完全无效。必须**临时换 `d.program`**（首版以为 use() 能覆盖，
   结果画的全是 pbr，深度图永远空）。
2. **`skip_material=True` 是必需的**：否则 `draw()` 会调 `Material.apply()` 去设
   `uBaseColor` 等，而 shadow program 没有 → 抛异常。首版用 `except: pass` 吞掉，
   结果**一个 drawable 都没画进去**，全屏被判阴影 → 画面全黑。
3. **`normal_mat`**：`_bind_model()` 无条件设它，shadow vert 不声明就抛
   "uniform not found"；声明了不用又会被优化掉，照样抛。解法：声明 + 乘 0 让它真被用到。

### 已验证 & 未验证

**已验证**（直接读 FBO 深度）：
```
shadow map: min=0.0006 max=1.0000 mean=0.7534  非1.0=37.88%
```
**37.88% 的像素有几何** —— map 是好的，内容正确。

**未验证**：pbr 采样后画面**没有变化**（开关前后一模一样）。
已修 `ndc.z` 的量纲（[-1,1] → [0,1]），但仍无效。

**排查记录（每一条都是排除项，不是猜测）**：

| # | 疑点 | 结论 |
|---|---|---|
| 1 | `uShadowEnabled` 没传到 | **排除**：`PROGRAM_NAME` 全是 `pbr`、`uShadowEnabled` 在 uniform 列表里 |
| 2 | 采样代码没执行 | **排除**：把 `shadow_factor` 硬编码 0.3 → 画面明显变暗（mean 47→81、unique 20→745） |
| 3 | **`ShadowMap.end()` 不恢复视口** | **真 bug，已修**：`begin()` 把视口改成 1024² 却不还原，后续所有渲染都在错视口里画。**这会影响所有调用 ShadowMap 的代码** |
| 4 | `suv` 采样坐标 | **未验完**：把 shadow map 当颜色输出，看到的是"上亮下暗的渐变"而不是建筑剪影 —— 说明采到的不是期望的深度结构 |
| 5 | `uLightVP` 行列序 | **排除**：把 `suv` 当颜色输出（R=u, G=v），看到的是**渐变**——矩阵算出的坐标随位置连续变化，说明矩阵是好的 |
| 6 | 绑定的纹理单元被占 | **排除**：从 8 换到 4（材质 0~3 之后的第一空闲单元），画面无变化 |
| 7 | `bind_texture` 传错类型 | **排除**：它要 `.target/.id` 的对象，`RenderTarget.depth` 正是（会抛错但没抛） |

**卡在哪**：第 4 条 —— 把 shadow map 当颜色输出时看到**渐变而非剪影**，
但 `suv` 本身是**正确的渐变**（矩阵好）。也就是说：
**坐标算对了，采样到的内容不对**。而直接读 FBO 时内容又是对的（37.88% 有几何）。

**这是矛盾点**：同一个纹理，FBO 读出来有内容，着色器采样出来是渐变。

剩下的可能已经**超出 Python 层调试的范围**：
- 纹理格式/采样方式（`GL_DEPTH_COMPONENT24` + `NEAREST`，但 pyglet 绑定时
  `target` 是否真的是 `GL_TEXTURE_2D`）；
- 或者 `glReadPixels` 那条路读的 FBO 与着色器采样的不是同一个（比如 `begin/end`
  之间被别的代码重新绑定过）。

**下一步（换工具，不是换猜测）**：
1. **RenderDoc 抓帧** —— 看 shadow map 在采样那一刻的实际绑定与内容；
2. 或者用 `glGetTexImage` 读**采样后**的纹理（而不是 FBO 直读），两条路对比。

**判断**：这项需要 GL 调试器。**在 Python 里再猜下去性价比已经为零。**

**教训**：这一项花了 2 小时，**1 小时在"以为是 program 问题"上**。
下次应该**先 dump 中间产物**（shadow map 深度值），再猜 shader —— 那一步只用了 3 分钟
就定位到"map 好、采样坏"，早做能省一半时间。

## [0.9.6] — 2026-11-23 · 修 dof 的参数量级（0.9.3 的 Known issue 闭环）

### Fixed

0.9.3 接上景深后"整片都虚、没有中间清晰的层次"。根因是**参数的量级错了**：

`_coc(z) = aperture × focal × (z-focus) / (z × (focus-focal)) × coc_scale`

代入旧默认值（`aperture=2.0, focal=50, focus=40, z=55, coc_scale=120`）：
`2×50×15 / (55×(-10)) = -2.73`，再乘 120 = **-327** → 一路 clamp 到上限 18。
**55 米处 CoC 就爆表，全画面都是最大虚化。**

`aperture` 的单位是**世界单位（米）** —— `2.0` 等于"直径 2 米的光圈"，
物理上等于没有景深。改成 `0.2`（20cm）后，30~100m 机位下 |CoC| 落在 0~3.7；
`coc_scale` 同步从 120 降到 2.2（焦点外 22m ≈ 8px）。

| 参数 | 旧 | 新 |
|---|---|---|
| `dof_aperture` | 2.0 | **0.2** |
| `dof_coc_scale` | 120.0 | **2.2** |
| `dof_focus` | 40.0 | **52.0** |

**效果**（r03 城邦，640×360，35m 机位）：关 dof 时建筑全锐；开 dof 后**前景方块
边缘干净、中景过渡、远景明显虚化** —— 终于有"层次"而不是"一层糊"。

### Lesson

**物理单位写错时，靠调参是救不回来的**。我先后试过改 `focus`、改 `coc_scale`、
换机位，全无效；直到把 `aperture` 从"2 米"改回"20 厘米"，一切归位。

## [0.9.5] — 2026-11-23 · 修透明路径的 uniform 名（**引擎真 bug**）

### Fixed

**`wboit` 着色器的材质 uniform 叫 `uColor`，而材质系统（`Material.apply`）只认
`uBaseColor`。** 结果透明物走 wboit 路径时，`uColor` 永远是默认值 ——
同一块红板：不透明 `[134,37,36]`、透明 `[167,167,166]`（灰白）。

改名后：

| 模式 | 中心像素 | |
|---|---|---|
| `alpha=1.0` OPAQUE | [134, 37, 36] | 红 |
| `alpha=0.5` **普通混合** | **[173, 133, 132]** | **淡红** ✅ |
| `alpha=0.5` WBOIT | [167, 167, 166] | 仍灰白 ❌ |

**这一条修的是最常见路径**（普通 alpha 混合），影响所有半透明材质。

同时把 `outReveal` 从 `vec4(a,1,1,1)` 改成 `vec4(a)`：合成只读 `.r`，
但写 `1.0` 会让 G/B/A 被 `(1-src)` 乘成 0，属于"今天没用、明天会炸"的隐患。

### Changed

- `Renderer.use_oit` **默认改为 False**。OIT 仍有独立问题（见下），
  默认走已修好的普通混合更安全。

### Known issue（OIT 仍未闭环）

OIT 分支合成后仍是灰白。已排除 uniform 名（本次修的就是它，普通混合已恢复）。
剩下的怀疑点：
1. `gl_FragCoord.z` 是非线性深度，而 `wboit_w` 的公式按"米"设计
   （`pow(z/200,4) + pow(z/10,2)`）—— 传非线性值进去，权重全落在 clamp 边界；
2. OIT 的 `oit_out`（线性 HDR）与后续 tonemap 的色彩空间是否一致。

## [0.9.4] — 2026-11-23 · 运动模糊接入管线（W2 第二项，**部分验证**）

### Added

- **`PostChain.render_motionblur(scene, lin_depth, inv_vp_cur, vp_prev, cam_pos)`**：
  用 `mb_glsl()` 生成的逐像素重投影做累积。与 dof **共用同一张线性距离图**
  （`motionblur.py` 的注释明确要求"与雾/景深同一张"）。
- `PostSettings` 加 4 个字段：`mblur_enabled / mblur_shutter / mblur_samples /
  mblur_max_len`。
- `Renderer._vp_prev`：存上一帧 view-projection；首帧无历史则跳过并记录。

### Known issue（必须如实说）

**七次尝试，最后一次（借助 worldwright 的自动找机位工具）拿到了部分证据**：

| 尝试 | 机位 | 结果 |
|---|---|---|
| 1 | r03 密城 x=0→26 | 相机移出场景，空白 |
| 2 | r03 密城 x=2→32 | 贴到建筑上，满屏棕色 |
| 3 | 自建空旷验证场景（15 根柱） | 全灰（机位或场景配置有问题） |
| 4 | 复用 r03 shot 的 t=40 机位 + 微移 | 仍空白 |
| 5 | 照抄 preview.py（`far=800` + `ShotPlayer.apply`） | **场景可见了**，但拖影不明显 |
| 6 | 上一步 + dx=60 加大位移 | 又移出场景 |
| **7** | **用 `find_camera` 的 inside 机位（std 最高）** | **场景可见 + 右侧边缘明显模糊** |

代码链路是完整的（`render_motionblur` 存在、被调用、lint 过、682 项测试绿），
但**没有一张能证明它工作的图**。按"能力必须可验证"的标准，这不算完成。

**收获（唯一确定的）**：第 5 次找到了正确的机位方法 ——
`FlyCamera(far=800)` + `ShotPlayer.apply(t)`（连 rotation 一起设），
**不能只 `cam.look_at()`**。这解释了前四次为什么全是空白：
far=400 裁掉了远处、look_at 没设 rotation。

**已验证到哪一步**：`out/mbi_compare.png` 里左侧建筑边缘锐利、右侧明显模糊。
但**"方向性拖影"仍不明确** —— 看起来更像整体软化，不是沿运动矢量的拉伸。
可能是：
1. `u_mb_vp_prev` 与 `u_mb_inv_vp_cur` 的传入时机不对（当前帧的 inv_vp 用的是
   移动后的相机，而 `_vp_prev` 是移动前的 —— 这是对的）；
2. 或者 `mb_glsl` 内部的 `mb_apply` 有额外的 uniform 没设全。

**结论：发 0.9.4，但如实标注「部分验证」** —— 有模糊证据、无方向性证据。
代码链路完整（lint / 682 项 / 15 门禁全绿），不会误导使用者，
但"运动模糊做得对不对"这件事还没闭环。

**教训（两条）**：
1. **下手前先读已验证的调用代码**（`preview.py` 就在那里，我第 5 次才看）；
2. **验证机位是独立问题**，不该和"能力接入"混在一轮里做 ——
   应该有一个"自动找机位"的小工具（给定场景，扫描 AABB 内部/上方，
   输出几张候选机位图），否则每次都要手调。

## [0.9.3] — 2026-11-23 · 景深接入管线（W2 第一项）

### Added

- **`PostChain.render_linear_depth(depth_tex, near, far)`**：把非线性深度缓冲转成
  **线性距离图**（`dof.py` 的注释明确要求"景深与体积雾共用同一张距离图"）。
- **`PostChain.render_dof(scene_tex, linear_depth_tex)`**：用 `dof_glsl()` 生成的
  散景 gather 做虚化，返回独立纹理。
- `PostSettings` 加 6 个字段：`dof_enabled / dof_focus / dof_aperture /
  dof_focal / dof_max_coc / dof_coc_scale / dof_samples`。
- `Renderer.render`：dof 开启时先线性化、再虚化，结果替代 scene color 继续走
  bloom/composite（顺序不能反，否则 bloom 是在未虚化的画面上算的）。
- 复用**既有**的 `tests/test_dof.py`（12 项）：CoC / 超焦距 / 景深端点恒等式 / 散景面积均匀。
  （我一开始误以为没有这个测试、用 6 项版本覆盖了它，被 readme-test-counts 门禁抓住。
  教训：**加测试前先 ls tests/ 看有没有**。）

### Changed

- **`scene_target` 的深度改用 texture**（原 renderbuffer 不可采样）。
  这是景深与体积光的前提；渲染目标默认值变了，但外部 API 不变。

### Known issue

**focus 标定未收敛**：当前参数下"整片建筑都虚"，没有"中间清晰"的层次。
管线是通的（开关对比肉眼可见），但 `focus / aperture / coc_scale` 三者与
镜头 near/far 的对应关系还需要按实际镜头调。留给 W2 后续与使用方调。

### Why

`docs/W2-STATUS.md` 摸底：csm/dof/motionblur/oit/volumetrics/soft_shadow
**6 个能力全部零接入** —— 只有"数学 + GLSL 片段生成器"，没有可调用的 pass。
dof 是其中最轻的（只需一个后处理 pass），所以先做它，验证"pass 接入"这条路。

## [0.9.2] — 2026-11-23 · scene JSON 点光源 + 物理衰减

### Added

- **`scene JSON` 顶层 `"lights"`**：`[{"pos":[x,y,z], "color":[r,g,b], "radius":12}]`，
  最多 4 盏（shader 里是具名 uniform）。此前引擎**有** 4 盏点光的 shader 通道
  （`uPointPos0..3`），但 `scene_build` 不解析、`Scene` 没有字段 ——
  用 scene JSON 的项目（worldwright / film）一律用不上。
- `Renderer.set_point_lights()` 接受 `(pos, col, radius)` 三元组（二元组仍兼容）；
  新增 `DEFAULT_POINT_RADIUS = 30.0`。
- `tests/test_lights.py`（5 项）：Scene 字段 / 4 盏截断 / 二元三元组 / 默认半径。

### Changed

- **点光衰减改成物理正确 + 平滑截断**（Filament / Frostbite 口径，2026-11-23 调研）：
  `(1-(d/r)^4)^2 / max(d^2, 1e-4)`。旧实现是纯 `1/(d^2+1e-4)` —— 光会泄漏到
  很远（洞窟里一支火把能照亮整条走廊），且没有影响半径的概念。

### Why

worldwright 做 r06 洞窟时发现"洞里全黑、加火把也不亮"。查下来：
引擎有能力、没入口。**这正是推进项目的意义**——用应用暴露引擎缺口，修完反哺。

### Notes

- 颜色是**辐射度**（HDR，可 >1）。10 米外 `1/d² = 0.01`，颜色若只有 1.0
  等于没有光；室内光源给 50~200 量级。
- 调试时踩了两次坑：① `.pyc` 缓存过期（源码改完同秒运行，Python 不重编）；
  ② **`world3d` 是复制安装而非 editable** —— 本地改完不重装，应用侧用的还是旧包。

## [0.9.1] — 2026-11-23 · 体积光柱（billboard）

### Added

- **`engine/volumetric.py`**：`render: "volumetric"` 的专用节点。一片始终面向
  相机的四边形，片元用"水平向中心收、垂直向上淡 + 慢速闪烁"的解析渐变，
  加法混合叠在场景上（配合 Bloom 即为光柱）。
- 诚实边界：**不是真体积光**（没有射线步进、没有遮挡关系），只在"光柱从上方
  往下打"这个构图下成立。

### Notes

- `GL_QUADS` 在 3.3 core profile 已移除 —— 必须用两个三角形（首版直接崩）。
- 专用节点的**模块必须在渲染前发布到安装环境**：本地新增 `volumetric.py` 后
  没发版就启动渲染，`ensure_kind` 返回 False、光柱静默不画。幸好
  `prepare_special` 的 RuntimeWarning 在日志里留了痕，才在两分钟后发现。

## [0.9.0] — 2026-11-23 · 专用渲染节点（scene JSON 可驱动专用 shader）

### Added

- **`engine/special.py`**：`Special` 声明 + 注册表（`register` / `register_prepare`）
  + `draw_special` / `prepare_special` / `ensure_kind`。
- `scene_build`：节点写 `{"render": "water", "params": {...}}` 即不走 pbr，
  解析成 `Special` 收进 `scene.specials`（不进剔除队列）。
- `Renderer.render()`：新增 `time=` 参数；在 `target.bind()` **之前** prepare、
  在场景之后 dispatch。
- `engine/water.py`：注册为 `water` kind（`_prepare_water_special` /
  `_draw_water_special`）。
- `tests/test_special.py`（5 项）：注册/未注册/惰性 import/params 副本。

### Why

demo 的关键效果全在**专用 shader**（Gerstner 水、SDF 晶体、体积光），而
`scene_build` 的 builder 只产出几何、一律走 `pbr` —— 这是"骨架级"的根因：
**表达得出来 ≠ 渲染得出来**。本版提供插槽，让 scene JSON 能声明"这块走专用管线"。

### Notes（两个新踩的坑，都是静默失败）

1. **VAO 不能在 FBO 绑定期间创建**：首次在 `render()` 里惰性建 `WaterPlane`，
   `glBindVertexArray` 直接抛 `GL_INVALID_OPERATION (0x1282)`。拆成
   `prepare`（bind 前）/ `draw`（bind 后）两段。
2. **注册发生在模块 import 时**：`prepare_special` 没 import `water.py` 就查表，
   返回 False 但调用方没检查 —— "以为准备了、其实注册表是空的"。
   加 `ensure_kind()`（约定 kind 名 = 模块名）惰性 import，并让 Renderer 对
   prepare 失败**打 RuntimeWarning**，不再静默。

## [0.8.2] — 2026-11-23 · `arm_ik` 公开化（带 base 参数）

### Added

- **`logic.choreography.arm_ik(target_world, base=None)`** —— 原私有 `_arm_ik`
  公开并加 `base`。缺省仍是 `ARM_BASE`（choreoward 的固定底座），行为不变；
  传其它底座即可复用到"多条臂、位置各异"的场景（《造界》第 IV 幕的环形神殿
  有四条臂，各自底座在 45°/135°/225°/315°）。旧名 `_arm_ik` 保留为别名。

### Notes

- 逐帧驱动关节的一个坑（实测）：`Node.world_matrix` 只是**缓存**，要
  `update_world()` 才刷新，而 `Renderer` 全程不调它（它假定场景静态）。
  骨骼/IK 场景必须在 render 前自己调 `scene.root.update_world()`，
  否则 IK 算得完全正确、四元数也写进去了，画面上**一动不动**。
  这是"写了但没生效"的第五例（前四例：target 通道 / set_uniforms /
  vec4 数组格式 / emissive 乘黑）。

## [0.8.1] — 2026-11-23 · 修"纯色自发光根本无效"

### Fixed

- **`Material.emissive_tex=None` 时绑的是 1×1 黑色**，而 PBR 片元算的是
  `uEmissive * texture(uEmissiveTex)` —— 乘黑恒为 0，**纯色 `emissive` 完全不生效**。
  按 glTF 语义，`emissiveFactor` 与 `emissiveTexture` 是相乘关系，缺贴图时应为
  1×1 **白色**。已改为 `white`。
- 无回归：未设 `emissive` 的材质 `uEmissive` 默认 `(0,0,0)`，乘白仍为 0，
  67 demo 外观逐像素不变（全量冒烟验证）。

### Notes

- 这个坑的复现路径值得记：做一个"发光反应堆"→ 设 `emissive=[2.4,1.15,0.32]`
  → 画面里它只是暗金色金属，**不亮**。查着色器才发现是 `乘黑`。
  同类"写了但没生效"已出现第四次（target 通道、set_uniforms、数组 uniform 格式、
  emissive 贴图），共同特征是**调用处返回成功、渲染结果无声地不对**。

## [0.8.0] — 2026-11-23 · Gerstner 水面上提为引擎能力

### Added

- **`engine/water.py`**（自 `examples/water_waves.py` 上提）：`WaterPlane` 封装
  Gerstner 顶点位移 + 菲涅尔天空反射 + 太阳碎金 + 白沫，波浪参数来自
  `logic/waves`。另有 `pack_waves()` 与 `build_grid()` 两个纯函数（零 GL、可单测）。
- `tests/test_water.py`（5 项）：12 槽位打包（空 / 不足 / 超出）、`kd` 数学
  （`2π/λ`、`√(gk)`）、网格顶点/索引/uv 自洽。

### Notes

- **为什么独立 program、不进 `SHADERS`**：水面不是"PBR 材质的一个参数"——它要 12 组
  波的方向/波数/角频率（数组 uniform）+ 离岸淡出。硬塞进 `pbr` 会让那个 shader
  承载两种光照模型。它与 `particles` 同类：自己一套 program，由调用方选趟。
- **数组 uniform 的三个坑**（源码注释里逐条写死了）：
  1. 别用 12 个独立 uniform 展开累加 —— 驱动会把末尾几项优化掉，`prog['u_p11']`
     直接抛 "Uniform not found"（实测只剩 u_p0..u_p10）；
  2. 数组 uniform 在 pyglet 里键名**不带下标**（`_introspect_uniforms` 会
     `strip('[0]')`），写 `prog['u_kd[0]']` 会 KeyError；
  3. 顶点着色器固定循环 12 次、**不 break** —— 否则"振幅恒为 0 的槽位"也会被优化掉，
     多算几次 sin/cos 可忽略。
- **第 4 个坑（本轮新踩）**：`vec4[12]` 的 uniform 必须按 **12 个 4 元组**喂，
  不能展开成 48 个 float —— pyglet 会抛
  `AssertionError: Size of data (48) does not match size of the uniform: 12`。
  单元测试当时按"扁平 48"写的，所以**测试全绿但真实 GL 一跑就炸**；这也说明
  纯函数测试证明不了 uniform 格式，必须有一次真实上下文的调用。
- `set_waves()` 里先 `program.use()` 再写 uniform：这是 `ParticleSystem`
  踩过的同一个坑（0.7.7 记过），不重复。模块 53 → 54。

## [0.7.9] — 2026-11-23 · 高度雾（默认关闭，仅 Renderer 路径）

### Added

- **PBR 片元着色器内置高度雾**：密度随高度指数衰减、沿视线**解析积分**
  （不是射线步进）。`LightEnvironment` 新增 `fog_density` / `fog_falloff` /
  `fog_color` / `fog_base`，`Renderer` 每帧写入 uniform。
- **默认 `fog_density = 0` ⇒ 着色器整段跳过**，未启用雾的场景外观逐像素不变。

### Notes

- **作用域仅限 `Renderer` 路径**：`EngineApp`（engine/app.py:198）有独立的
  `render()`，不经过 `Renderer`，因此 6 个 EngineApp 宿主 demo
  （engine_showcase / gltfward / gpu_cull_field / pointcloud_edl /
  skinned_creature / wboit_demo）**不受影响**。这是本仓第三处"两套骨架各自
  维护渲染/截图逻辑"，已在本文件与相关 docstring 点名，后续要么统一、要么
  每次改动都记住两处。
- 为什么用解析积分而不是 `volumetrics.volumetric_glsl()`：后者是射线步进 +
  阴影采样的重量级方案，服务"光轴穿过柱廊"那种体积光；"远山淡入"只需要沿
  视线的高度密度积分 —— 20 行、零额外 pass、零深度纹理依赖。
- 雾放在 `uDebugMode` 分支**之后**：调试图不该被大气污染。

## [0.7.8] — 2026-11-23 · `FlyCamera.look_at`：Shot 的 target 通道终于真的能动相机

### Fixed

- **`FlyCamera` 的 `target` 是只读镜像，基类 `look_at` / `set_target` 对它无效**。
  view 矩阵只由 `yaw/pitch` 现算，`target` 只在 `update()` 里被写成 `position + forward`。
  于是 `ShotPlayer` 的 `target` 通道虽然回报"已应用"（通道计数 5/5），相机却纹丝不动 ——
  实测相机到位 `(1, 8, 2)` 仍 `yaw=-90, pitch=0`，整幕画面里没有它该看的东西。
  新增 `FlyCamera.look_at(target)`：反解 `yaw = atan2(dz, dx)`、`pitch = asin(dy/|d|)`，
  并同步 `target` 镜像。
- `ShotPlayer._apply_camera` 的 `target` 分支改为优先走 `look_at`；`OrbitCamera`
  没有该方法，仍落回"设 target"，行为不变（有测试钉住）。

### Notes

- 这类 bug 的特征是**计数是绿的**：`apply()` 返回 1 只表示"写进去了"，不表示"生效了"。
  所以 `tests/test_camera_look_at.py` 测的是**端到端**（apply 之后 `forward()`
  必须真的指向 target），而不是只测反解公式。
- 依赖方（演示仓《造界》）此前用项目层 `_aim()` 绕过；0.7.8 起那层可以删掉，
  否则就是"临时兜底"变成"长期第二套实现"。
- `tests/run_all_tests` 模块 52 → 53。

## [0.7.7] — 2026-11-22 · 截图落点收口 + 场景内自定义绘制钩子

### Added

- **`Renderer.render(..., pre_post=None)`** —— 在场景画完、`scene_target` 解绑之前
  调用的零参回调。GPU 粒子 / 贴花 / 体积光柱这类**不走 `Mesh` + 材质队列**的东西，
  必须画进 target 且在后处理之前，否则加性光点不会被 Bloom 照亮（画在 composite
  之后只是贴上去的死点，没有起搏感）。此前 `render()` 没有插入点，调用方要么
  复制整段管线（含 SSAO/Bloom/composite）才能插一脚，要么放弃后处理。
  默认 `None`，既有行为完全不变。

### Fixed

- **`world3d/platform/app.py`（`DemoApp`）：`DOCS_DIR` 只定义、从不被消费** ——
  模块注释写着「`WORLD3D_DOCS_DIR` 可单独指定截图落点」，实际 `_capture_due()`
  与 `run()` 的事后校验都直接按 `PROJECT_ROOT` 拼路径，环境变量形同虚设。
  新增 `shot_path(rel)`：`SHOTS` 的 `docs/` 前缀在设了该变量时改指其值，
  绝对路径原样返回；`_capture_due()` 与 `run()` 的 missing 校验统一走它。
- **`world3d/engine/app.py`（`EngineApp`）：截图落点按 `os.getcwd()`，与 `DemoApp` 语义不一致** ——
  从别的目录跑 demo 会写到"当前目录/docs"，且 `capture()` 会静默建出该目录。
  现统一为「`WORLD3D_PROJECT_ROOT` 优先、否则 cwd」，并同样走 `shot_path()`
  （`docs/` 前缀可被 `WORLD3D_DOCS_DIR` 重定向）。

### Notes

- **两套骨架各自维护截图逻辑，是本次最容易漏的地方**：先只改了 `DemoApp`，
  六个 `EngineApp` 宿主 demo（engine_showcase / gltfward / gpu_cull_field /
  pointcloud_edl / skinned_creature / wboit_demo）的冒烟照样改写 `docs/*.png`。
  两处 `shot_path` 的 docstring 已互相点名，提醒后续必须同步。
- 触发场景：演示仓 `verify_demos.py --smoke-only` 号称"只跑冒烟"，却因
  `_capture_due()` 在**任何模式**下都抓帧（这是有意的历史行为——便于人工跑一遍
  就留下关键帧），把仓内 `docs/*.png` 覆盖成"只到 1.5s 的半截基线"：
  一套截图混进两个引擎版本，比整批旧图更难排查。
- 修复后批量验收只需把 `WORLD3D_DOCS_DIR` 指向临时目录即可零副作用冒烟，
  同时保留"冒烟也留图"的可观测性（那些图反而能当渲染基线证据）。
  演示仓已实测：`docs/` 零改动，6 张图落到 `.baseline/smoke/`。

## [0.7.6] — 2026-11-22 · 声明式成片剪辑 film.html（反哺 OpenFilm 协议思路）

### Added

- **`world3d/presentation/film.py`** —— 纯数据、零 GL 的成片编排层：
  - `Clip` / `Film`：轨道内剪辑按 `at` 排序，重叠与重复 id 响亮报错；
  - `film_from_plan(plan, stage=...)`：把 `record_all.py` 风格的
    `[(名字, 文件, 时长)]` 计划变成累计 `at` 的顺序轨道，中文名稳定退化为编号 id；
  - `Film.to_html(overrides)`：输出逐字节确定的 `film.html`（无时间戳、无绝对路径）；
  - `load_overrides` / `write_film`：人工修改写在 `overrides.json`，按 `id` 套回，
    悬空 id 报错——agent 重写剪辑不覆盖人的微调；
  - `world3d.presentation` 公共面导出上述五个符号。
- **`tests/test_film.py`**（8 项，零 GL）—— 累计 `at`、逐字节确定性、overrides
  定向套用/HTML 转义、悬空 id、重叠/重复 id、非法 kind、格式校验、写文件往返。
  `scripts/run_all_tests.py` 的 `MODULES` **50 → 51**。

### Notes

- 借鉴 OpenFilm Protocol 0.1 的两条约定（剪辑写在 `film.html`、人工修改写在
  `overrides`），未复制其代码；帧与音频仍由本引擎的确定性录制产生。
- 演示仓 `3dworld-demos` 本次只需同步引擎版本引用，不改演示代码。

## [0.7.5] — 2026-11-22 · 贴图管线补强 / texward 落地

### Added

- **`world3d/engine/texture.py`** —— 外部贴图的"正确落地"与跨引擎口径：
  - 颜色空间：`role_is_srgb()`（base/emissive → `GL_SRGB8_ALPHA8`，
    normal/MR/occlusion → `GL_RGBA8`）、`srgb_to_linear/linear_to_srgb`
    （精确分段式，非 2.2 近似）；
  - 通道打包：`unpack_packed` / `convert_packed` 三种排布互转
    （glTF MR / UE ORM / Unity Mask Map）；`PACK_LAYOUTS` 可查；
  - 法线约定：`flip_green`（DX↔GL，翻两次=原图）、
    `renormalize_normal(scale)`（先缩放 XY 再归一化，glTF normalTexture.scale 语义）、
    `reconstruct_normal_z`（BC5 双通道的 CPU 等价）；
  - 账务：`mip_levels` / `mip_chain_factor`（4/3）/ `bc_bytes`（BC1·BC4=8 B，
    BC3·BC5·BC6H·BC7=16 B）/ `astc_bytes`（恒 16 B/块）/ `estimate_bytes` /
    `texel_density` / `padding_px`（2×ceil(Res/256)）/ `stretch_ratio`；
  - GL 上传：`upload` / `from_pixels` / `from_image_file` / `from_image_bytes` /
    `from_gltf_texture` / `material_from_gltf`——按 role 选内部格式、mip 链、
    wrap、各向异性（可选），并保存/恢复激活纹理单元（沿用 proctex 的实测坑）。
- **`GLTF.texture_source` / `image_mime` / `image_bytes`**（纯 Python，不碰 GL）——
  `textures[]/images[]/samplers[]` 解析：bufferView 内嵌图（GLB）/ data URI /
  外部文件三路；保持"加载器纯数据"的不变量。
- **`Material.normal_scale` / `occlusion_strength`** —— glTF 的两个规范标量，
  进 `uNormalScale` / `uOcclusionStrength`；`clone()` 改为关键字传参
  （位置写法在参数表增长后会静默错位）。
- **`tests/test_texture.py`**（6 项，零 GL）—— sRGB 精确式与往返、颜色空间分槽、
  ORM↔MaskMap 往返无损、翻 G 两次回原 + scale 顺序 + Z 重建、BCn/ASTC/mip 账务、
  纹素密度/padding/拉伸比。`scripts/run_all_tests.py` 的 `MODULES` **49 → 50**。

### Changed

- **PBR AO 分级**：`ambient = (kD·diffuse + specular) * ao` 改为
  `kD·diffuse*ao + specular*mix(1,ao,0.4)`——AO 只衰减间接光，镜面按
  Filament/Lagarde 简化口径弱化，避免缝隙高光死黑。
- **法线采样**：`t.xy *= uNormalScale` 后再 `normalize`（规范顺序）。

### Fixed

- 无贴图资产在 `material_from_gltf` 路径下 metallicFactor=1 会渲染成白镜面的
  隐患——演示侧恢复"无贴图则钳金属度、抬粗糙度"的旧口径（引擎不擅自改资产值）。

### Notes

- 手册对照、已落地/明确不做/残余风险三张清单见 `docs/贴图管线_手册对照与落地.md`。
  已知残余：TBN 无切线手性 w（镜像 UV 岛凹凸会反）；`from_gltf_texture` 缓存键
  用 id(gltf)（长期应改文件路径+下标）；proctex 贴图**保持非 sRGB 上传**
  （程序纹理按线性调过，改 sRGB 会让现有 12 套图案整体变暗）。
- 演示：`examples/texward.py`（三球三条落地路径 + AO 分级 + 账务 HUD）、
  `gltfward.py` 升级为带贴图材质（Khronos Fox 的 baseColorTexture 首次真正显示）。

## [0.7.4] — 2026-11-22 · 2D SDF 造型/光照 kit 上提 / posterward 反哺

### Added

- **`world3d/engine/sdf2d.py`** —— 把《谪仙 / Posterward》演示里三版迭代
  收敛的「分层 2D SDF 造型 + 海报光照」上提为引擎能力（纯标准库，零 GL）：
  2D 胶囊 SDF、多项式 smooth-min、**阿基米德螺线带**（`|r − b·(θ+2πk)|`
  取最近圈——珠链 smin 近似出不了螺旋感，实测）、贴剪影边缘带
  （从内侧收紧，`lo/hi` 为负），以及分层着色黄金参考
  `shade_layer`（主光 + **逆光"朝光 × 近剪影"双条件** + 底光项）。
- **`world3d/engine/sdf2d_glsl.py`** —— 与 CPU 版**同式同常数**的可注入
  GLSL 片段；`sdf2d_glsl(prefix)` 命名空间化，沿用 `spectral_glsl(prefix)`
  套路。⚠️ 工厂函数**不进包公共面**（与子模块同名会遮蔽模块，
  test_spectrum 实测踩过的坑，本次预防性遵守）。
- **`tests/test_sdf2d.py`**（6 项，零 GL）—— 钉住胶囊退化段、smin 深度
  `-k/4`、螺线带最近圈语义与 `d(r)/dθ=b` 增长率、边缘带方向（反转形式
  会对一切内部点恒为 1——posterward 第五版"绯橙洗成铜色"真凶）、
  逆光双条件 + 底光项、CPU↔GLSL 常数一致 + 前缀改名干净。
  `scripts/run_all_tests.py` 的 `MODULES` **48 → 49**。

### Fixed

- **`OrbitCamera.position` 恒为基类默认 `(0, 2, 8)`** —— 眼位由 yaw/pitch/dist
  现算但从不回写 `position`，而 `Renderer` 有三处从 `camera.position` 取值：
  `uCamPos`（PBR 高光视点）、天空反投影、透明物排序，**全部静默算错**。
  改为属性委托 `eye`（保留 setter 仅为兼容基类 `__init__` 的构造期赋值）；
  `tests/test_engine::test_cameras` 加回归钉。发现路径：posterward 的金饰
  PBR 高光方向不对，追到相机。⚠️ 兼容性：对 OrbitCamera 赋值 `.position`
  不再生效（眼位只由 yaw/pitch/dist 决定）——仓内无此用法，外部使用者需注意。

### Notes

- 动机与上限诚实记账见演示仓新增的
  `docs/posterward_2D海报SDF调研与反哺笔记.md`：SDF 拟人的上限是**风格化
  剪影**，"超写实厚涂"需图像层合成 / glTF 外部资产通道，另行立项。
- 调研来源：sylvain69780《Arithmetic spirals and Helix SDF》(2023-03-12)、
  iquilezles.org/distfunctions、tantaneity painterly（Unity URP）与
  Trapnest Monet impasto（厚涂灵感，独立简版实现、未复制代码）。

## [0.7.3] — 2026-11-14 · 光谱渲染能力上提 / crystalward 反哺

### Added

- **`world3d/engine/spectrum.py`** —— 把《晶极 / Crystalward》演示里的
  「按波长积分的光谱渲染 + 晶体致色」上提为引擎能力（纯标准库，零 GL）：
  CIE 1931 CMF 的 Wyman 分段高斯拟合 → XYZ→linear sRGB、Beer-Lambert 体色、
  薄膜干涉 `Δ=2nd·cosθ_t`（含 π 相移方向）、欧泊 Bragg–Snell 变彩峰、
  Cauchy 正常色散 / Schlick Fresnel / 临界角，以及 8 类矿物致色吸收谱。
- **`world3d/engine/spectral_glsl.py`** —— 与 CPU 版**同式同常数**的可注入 GLSL
  片段；`spectral_glsl(prefix)` 给函数加命名空间，沿用 `volumetrics.noise3_glsl(fn)`
  的既有套路。常量进了 `world3d.engine.__all__` 公共面。
  - ⚠️ 工厂函数**刻意不进公共面**：它与子模块同名，一旦绑进
    `engine/__init__.py` 就会把包属性 `world3d.engine.spectral_glsl` 从模块
    遮蔽成函数，令 `from world3d.engine import spectral_glsl` 拿到函数。
    这个缺陷是**全量回归抓到的**（单跑 `test_spectrum` 时导出还没加，11/11 假绿）；
    现已移除同名导出，测试也改成 `import_module('world3d.engine.spectral_glsl')`
    显式按模块名取，杜绝复发。
- **`tests/test_spectrum.py`**（11 项，零 GL）—— 钉住 D65 白点矩阵、分段高斯
  非对称、干涉相长条件与相移方向、倾斜/掠射的**蓝移方向**、Cauchy 在 589nm
  归一与钻石临界角 24.4°、8 条吸收谱可分、CPU↔GLSL 常数一致。
  `scripts/run_all_tests.py` 的 `MODULES` **47 → 48**。

### Notes

- 演示本体仍在 `3dworld-demos/examples/crystalward.py`，按该仓惯例保持
  「剥离时自包含快照」；**能力本体收在本仓**，公式漂移由 `test_spectrum` 报警。
- **版本双轨**：库 SemVer `0.7.2 → 0.7.3`（patch：纯新增能力、无破坏性变更）；
  发行版 CalVer `2026.10.29.2 → 2026.11.14`（tag `v2026.11.14`）。
- wheel 只多两个纯标准库模块（`engine/spectrum.py`、`engine/spectral_glsl.py`），
  **不引入新运行依赖**（`numpy` 自 0.7.0 起已是硬依赖）。
- 发版验收：`python -m build` → `twine check` 双 PASSED → 干净 venv 装 wheel
  后逐子包 import + `world3d-info` 全绿 → PyPI 双端点与 CDN 直链复核。
- 演示仓 `3dworld-demos` 的依赖上限于本次发版后抬到 `<0.8`（`>=0.7.3`），
  与既有「引擎发版跟随」惯例一致。

## [0.7.2] — 2026-10-29 · 噪声向量化收编 / 去符盘 / 洞穴贪心网格

### Added

- **`logic/noise_vec.py` 收进仓库**（此前一直躺在工作区、**没提交**，而
  `probes/gobi_scene.py` 已经在 import 它 —— 别人 clone 下来跑 probes 必炸）。
  它是 worldbuilder 侧噪声的 numpy 向量化**复制**（三仓「复制优于共享」：
  3dworld 不再 import worldbuilder，只以 worldspec v1 文件契约为集成点）；
  probes 里四处 `sys.path.insert(..., 'worldbuilder')` 随之删除。
  - 顺带修掉复制品的一个真缺陷：`fbm` 用 `np.zeros_like(x)` 定累加器形状，
    `x=(H,1)`、`y=(1,W)` 的网格写法会报 non-broadcastable；三个入口改为先
    `np.broadcast_arrays`（同形输入数值逐位不变）。
  - 新增 `test_noise_vec_matches_scalar_bitwise`：与标量版
    **逐位一致（差 0.0）**。复制品的最大风险就是只改一边，而那会让 2.5D 世界生成
    与 probes 离线烘焙悄悄分叉。`test_noise` 13 → 14 项。
- **`logic/voxel.py::cave_mesh_greedy`** —— 洞穴世界接上贪心合并
  （`engine/voxel_mesh.greedy_mesh_3d`，三轴合并 + 逐顶点 AO）。
  实测 32×16×32 世界：逐面剔除 **6186 面 → 2276 quad（降 63%）**；
  3³ 实心块的解析判据是 **6 quad**（每面并成 1 个，对照组 54 面）。
  `build_cave_mesh`（零依赖、`array('f')` 直出）保留为对照组 —— 没有 numpy 的环境
  仍然能出洞穴网格。`test_cave3d` 6 → 7 项。
  > 层间依赖说明：`logic/` 早有 `animation` / `camera` / `audio` import `engine/`，
  > 而 numpy 自 0.7.0 起是硬依赖，所以"逻辑层纯标准库"只对**不碰大数组**的模块继续成立。

### Changed

- **铁律 5 去符盘一次清完**：12 个文件 / 29 处 → **0**。
  - 口径：绝对路径 → `<PATH>`（README 已声明），保留有意义的尾段；
    凭据目录另设 `<凭据目录>` 并在分发指南里说明它也是占位符。
  - 代码里的默认值不止换字符串：`scripts/source2_survey.py` 的 `DEFAULT_VPK`
    原本写死 `D:/SteamLibrary/...`，改成 `SOURCE2_VPK` 环境变量 + 主目录相对回退。
  - ⚠ 教训：`git ls-files` **默认转义中文文件名**，第一遍扫漏了 6 个中文名文档，
    差点报"清完了"。全仓扫描必须用 `git ls-files -z`。

## [0.7.1] — 2026-10-29 · 同日补丁：`detect()` 不再抛异常 + CI 首次全绿

> 0.7.0 的 wheel 是先构建后提交的，所以发布物里**不含**下面那条 `gpu_cull` 修复；
> 0.7.1 把它带上，二进制内容与源一致。同日第二个发行版，CalVer 加序号
> （`2026.10.29.1`）以便区分。

### Fixed

- **`engine/gpu_cull.py::GpuCullSupport.detect()` 在"机器上压根没有 GL/EGL 库"时抛
  `ImportError: Library "EGL" not found.`**，而它的契约是"探测不到就报 `reason`、
  让调用方回退 CPU"。根因是 `import pyglet.gl` 写在 `try` 之外 —— 已移入。
  症状是能力探测这一步直接把调用方带崩，而不是安静地降级。

### CI（GitHub 两个 job 首次全绿，此前 3 次运行全红）

三处都是"环境看起来像回归"，逐个查清：

- **Windows `契约自检` 永远红**：runner 控制台是 cp1252，而那是 CI 里唯一一条
  没有 `_force_utf8_stdout()` 兜底的 `python -c "…print(中文)…"` ⇒
  `UnicodeEncodeError` 退出 1。修法：两个 job 加 job 级 `PYTHONIOENCODING: utf-8`。
- **Windows 上 `test_p2_render`(3/7)、`test_gpu_cull`(7/7) 全红**：runner 没有 GPU，
  GDI 给的是 OpenGL **1.1** 上下文 —— `Window()` 建得出、`gl_info` 读得到，但
  **`glCreateShader` 没导出**，于是所有编译 GLSL 的用例报"着色器创建失败"。
  新增 `tests/_glctx.py`：判据 = 建窗口 **+ 真编一个最小 `#version 330 core` 着色器**；
  不可用抛 `NoGL`，各模块 `main` 里 catch 成 **SKIP（打印原因、不计失败）**。
- **Linux 上 `test_csm` 的 GL 用例报 `Size of data (4) does not match size of the
  uniform: 3`**：Mesa 把 `u_csm_split[4]` 尾部未被引用的元素优化掉了，只报 3 项。
  改为按 `prog.uniforms[k]['size'] * ['length']` 的实际值上传并打印 note
  （顺带纠正：pyglet 2.1.16 的 `uniforms[k]` 是 **dict**，不是对象属性）。
- `run_all_tests.py` 失败时给 GitHub 发 `::error` 注解 —— 动机很实际：
  `/actions/jobs/{id}/logs` **匿名访问 403**，而注解就在 run 页面最上面。

## [0.7.0] — 2026-10-29 · 3D 噪声 / 体积雾密度 / 实体纹理 / 洞穴世界

### Fixed（依赖缺失：numpy 从未被声明，也从未被安装）

- **`numpy` 补进 `[project] dependencies`**。它不是"测试时才用"：**9 个随 wheel 分发的
  模块在顶层就 `import numpy`** —— `asset/gltf_lite`（glTF 2.0 真实 loader）、
  `engine/terrain_lod`、`engine/terrain_clipmap`、`engine/voxel_mesh`、
  `physics/jolt_lite`、`physics/box2d_lite`、`anim/ozz_lite`、`bridge`、`logic/noise_vec`。
  此前 `pip install 3dworld` 之后这些功能一 import 就 `ModuleNotFoundError`。
- 症状之所以长期没被当回事：本机 `.venv` 里**也没有** numpy（`include-system-site-packages
  = false`，看不到系统 Python 的 numpy），于是 `run_all_tests` 10 个模块、`check_imports`
  9 个模块一直在红，却被当成"环境问题"绕过去。补上后：**check_imports 163/163**、
  **run_all_tests 47/47 模块 / 615 项**。
- `requirements-dev.txt` 与 pyproject 的 `dev` extra 同步列入；
  `requirements.txt` **不另列**（它转发 `-e .`，另列就是第二份清单）；
  CI 两个 job 各加一步**依赖自检**（`import numpy` 断言），而不是重复 `pip install numpy` ——
  谁把 requirements.txt 从 `-e .` 改掉，那一步会立刻红。

### Added（3D 噪声与体积雾密度调制 · 2026-10-29）

- **`logic/noise.py` — `perlin3` / `fbm3`（3D 梯度噪声，纯标准库）**：Perlin 2002 的
  12 梯度集（立方体 12 条棱的中点）+ 五次 fade `6t⁵−15t⁴+10t³`（一阶/二阶导在两端为 0，
  消掉三次 fade 在格界上的折角）+ 8 角点三线性；整数哈希（int64 回绕，与 `_hash2` 同族，
  **不用** `fract(sin(x)*43758.5)`——跨平台精度不一致）；`period > 0` 时格点索引环绕，
  立方体内**无缝可铺贴**。归一化常数 `1.0` 是穷举实测的理论最大幅度（不是拍的）。
  `tests/test_noise.py` **8 → 12 项**：格点零交叉（**恒 0.5**，梯度噪声的定义性质，
  值噪声永远给不出）、5 组 golden、`period` 五向平移逐位相等、值域两端恰好触到 0.0/1.0、
  跨格界连续、`fbm3` 体采样均值 0.5086。
- **`engine/volumetrics.py` — 体积雾密度噪声**：新增 `noise3_glsl()`（可独立复用的
  Perlin 2002 片段：uint 哈希 + 12 梯度 + 3 层 fBm），`volumetric_glsl()` 自动拼入；
  新增两个 uniform —— `u_fog_noise`（强度，**0 = 关闭，默认不付 ALU**）与
  `u_fog_noise_scale`（频率，世界单位⁻¹）。调制因子 `1 + (nz−0.5)·2·strength`
  的**均值为 1**：开关它不整体改变雾的浓度，只把"一层均匀灰"打散成团块。
  两个 uniform 默认 0 ⇒ **老调用方不设也安全**（只是没有团块）。
  `tests/test_volumetrics.py` **12 → 13 项**（噪声分支守卫：门内默认关闭 / 均值 1 调制 /
  CPU 与 GPU 两侧归一化常数同源），真窗口编译用例 16 个 uniform 全在位。
  ⚠ 已写进模块 docstring：开噪声后**浓度对步数有温和依赖**（噪声按段中点采样），
  原"改步数不改变浓度"只对纯高度雾成立 —— 这是所有 3D 噪声 raymarch 的共同性质。

### Changed

- README 的 `test_noise` 一行原先把说明放在全角括号里，导致 `readme-test-counts`
  门禁的正则（`[^\n（]*（(\d+) 项`）**匹配不到它**、这一行的数字一直没人校验；
  顺手改写措辞把它纳入门禁（现覆盖 39 个模块）。

### Added（② 实体纹理 · 2026-10-29）

- **`logic/solidtex.py` — 实体纹理（solid texture，按世界坐标求材质）**：
  `sample(x, y, z, kind)` → `(r, g, b, roughness, metallic)`；五种材质
  `marble` / `rust` / `rock` / `wood` / `moss`；`vertex_colors()` 批量烘焙顶点色；
  `material_preview()` 出切片（只给肉眼）。**为什么不在 `engine/proctex.py`**：
  那边是 UV 空间 + GL 上传，而实体纹理是纯函数、消费者是顶点色，且 engine 不得
  反向依赖 logic。**为什么值得有**：没有 UV 就没有接缝/拉伸/图集（贴图法的接缝是
  参数化的产物，不是材质的产物）。成本约 **40 µs/采样**（3~4 层 `perlin3`），
  逐顶点烘焙按"顶点数 × 40µs"估算。
  `tests/test_solidtex.py` **6 项**：确定性+值域、五种材质不是别名、**跨整数坐标
  连续**（贴图法在 u=1→0 处是 1.0 级跳变）、大理石真有脉（数极值，防"一片灰"）、
  批量==单点、坏参数被拒。
  ⚠ 实测踩坑：脉纹方向只取 z 时，`z=常数` 的切片里退化成同心云团（像雾不像石头）——
  已改斜向 `z + 0.45x`，并在注释里写明"切片方向是任意的"。

### Added（③ 体素洞穴 · 2026-10-29）

- **`logic/voxel.py` — 三维密度场世界（洞穴 / 悬垂）**，与既有 2.5D 那套**并存**，
  `W`/`MAXH`/`build_heights`/`build_mesh` 一行没动：
  `cave_occupancy()`（密度 = 地表 − y + 抖动；**两片等值面相交**挖隧道）→ `bytearray` 占用位图；
  `open_air_mask()`（从天空洪水填充，分开"通天"与"封闭"）；
  `cave_stats()`（悬垂 / 封闭洞穴 / 夹层列）；`build_cave_mesh()`（六向剔除 +
  实体纹理顶点色，`color_fn` 可注入）。`tests/test_cave3d.py` **6 项**：
  - **判据带对照**：同一个 `cave_stats` 去量一个合成的 2.5D 世界，三项必须全 0 ——
    否则判据本身是空的（只断言"这里 >0"永远绿）；
  - **面剔除是解析值**：3³ 实心块剔除后 54 面、不剔除 162 面；
  - 颜色逐位等于 `solidtex.sample × 面亮度`（②→③ 的接线证据）。
  ⚠ 实测踩坑（三次，都写进了注释）：
  ① 抖动沿 y 变化太慢（0.13 格⁻¹）时压不过密度里 `−y` 那一项的斜率 1，
  **一个悬垂也长不出来**，而画面只是"地表有点毛"；② 把抖动调到 2.6×1.2 又反过来变成
  **碎石汤**（剖面全是孤立方块）。判据是 `2·overhang·vscale·1.5 > 1`，默认取
  0.7×1.2 得"地表连贯 + 偶有拱"；③ 隧道若只用**一片**等值面，剖面里是孤立小孔 ——
  像多孔岩石不像洞；必须是**两片等值面相交**（曲面相交才退化成曲线 = 隧道）。

### Added（四份噪声的契约测试 · 2026-10-29）

- **`tests/test_noise.py` 再 +1（12 → 13）：`test_four_noise_impls_agree_on_contract`**。
  回答"`terrain` / `blocks` / `proctex` / `noise` 四份噪声能否整合"：**契约能统一，
  实现不该合并**。四者的**坐标语义**不同（前两者是世界坐标+scale、无周期诉求；
  `proctex` 是 `(u,v)`+cells 计数、周期是语义的一部分），统一哈希等于把所有既有世界
  重排一遍。所以只钉四条本应一致的：值域、确定性、`octaves=1` 精确退化、层数生效；
  并**故意断言四者数值不同** —— 那条红了意味着有人统一了哈希，提醒去重录 demo
  而不是删断言。

### 记账

- `docs/借鉴记账.md` §二点十三：Perlin《Improving Noise》(SIGGRAPH 2002)，
  借用范围「**仅 12 梯度方向与五次 fade 多项式（论文公开的数学定义），零代码**」；
  同时记下四条诚实边界（GPU/CPU 数值不跨端比对、GLSL 侧无周期性、不是 Perlin-Worley、
  无 3D 纹理通道故层数限 3）。

## [0.6.0] — 2026-10-27

### Added（roguelike 视野投射 · 2026-10-27）

- **`logic/fov.py` — recursive shadowcasting 视野投射 + 光照衰减**（纯标准库）：
  `compute_fov(opaque, origin, radius)` 八象限递归扫描（回调式遮挡语义，
  返回可见格→平方距离映射）；`visible_through` 单点射线判定（AI 视线查询）；
  `light_level` 火把衰减曲线。算法思想来自 RogueBasin 经典（公共领域方法论），
  实现为本仓风格。tests/test_fov.py 8/8：遮挡不变量、门缝透光、拐角不泄露、
  对称性、确定性。首个消费者：演示仓 `examples/brogueward.py`《渊境》。

## [0.5.0] — 2026-10-27

### Added（GPU 计算调度核心 · 2026-10-27）

- **`engine/compute.py` — compute shader / SSBO / barrier 通用调度层**：把
  `gpu_cull` 首创的 compute 支持实践抽成可复用模块（gpu_cull 专用路径不动）。
  `detect()` 三道检查（版本串 + GL 入口 + **试编译最小 compute**——真实窗口
  上下文报 3.3 而驱动实际支持 430 是常态，规范不保证只能试）；`ComputeBuffer`
  零拷贝 SSBO（numpy/bytes/ctypes 直传，upload/download，**同一块 buffer 可
  compute 写、顶点属性读**——GPU 模拟 + GPU 绘制零回读的关键）；`ComputeShader`
  统一转译 pyglet 的 `ShaderException`（继承 `BaseException` 的坑）+ 按类型
  分派 uniform + `local_size` 源码解析 + `groups_for(n)` 线程组换算。
  `tests/test_compute.py` 黄金判据：GPU 逐元素运算与 CPU 参照逐位一致、
  `gl_GlobalInvocationID` 映射 0..n-1、SSBO 往返逐位一致。

### Added（据《开源游戏引擎源码架构调研》落地四项 · 2026-10-23）

> 依据远端新增的调研报告（`docs/开源引擎源码架构调研.md`）第 10.2「必须一开始
> 就做对的事」，逐条核对本仓现状后落地。四项均为纯数据 / 纯数学，**零 GL、
> headless 可断言**；详细来源登记与边界见 `docs/借鉴记账.md` §二点十二。

- **`engine/rid.py` — RID 不透明句柄表**（Godot `RID` 思路，MIT）：句柄
  （index + generation + owner）+ 句柄表 + 代际失效 + free list 槽位复用；
  资源释放后代际自增，旧句柄必然失效 —— 悬垂引用从"未定义行为"变成一次可
  断言的失败。跨表句柄被拒绝，句柄可打包成单个 int 作字典键。
- **`engine/framegraph.py` — 帧图自动屏障**（UE RDG / Godot RDG / WebGPU
  「期望状态 + submit 补齐」思路）：编译期沿执行序对每块**物理存储**（= 别名组）
  追踪上次访问，推导 RAW / WAR / WAW 屏障计划。**关键**：按物理存储而非资源名
  追踪，因此能自动抓到「别名复用」产生的 WAR —— 这类冒险手写 barrier 最容易漏
  （标准 3D 计划实测抓到 2 条）。只输出计划数据（含建议 GL 位），**不发射 GL**，
  兑现 P3-b「编译期算出来的信息必须能交给执行端」。
- **`physics/jolt_lite.py` — 宽相 + 岛管理 + 确定性**（Jolt / Box2D v3 算法）：
  **sweep-and-prune** 取代原先的 O(n²) 全对比较（扫掠轴取跨度最大者，AABB 每帧
  只算一次）；接触关系用并查集分岛，**静态体不入岛**（只当锚，否则共用地面会让
  两摞不相干的球被并成一岛）；岛序与岛内接触序都按 **body id** 定 —— 打乱
  `world.bodies` 容器顺序，60 帧结果仍逐位相同。`last_stats` 暴露宽相候选数 /
  接触数 / 岛数。
- **`engine/reflect.py` — 反射注册表（一物多用）**（Godot `ClassDB` / O3DE
  `ReflectContext` 思路）：一份属性元数据同时派生**序列化** / **编辑器检视** /
  **脚本绑定** / **范围与枚举校验**四类用途，并沿继承链展开（基类在前，子类覆盖）。
  加一个字段只改一处，四边同时生效；反序列化时未注册的键**报出来而不静默丢弃**。

### Fixed（《四境》纪录片压测反哺 · 2026-10-21）

> 压测入口：影片项目 `tests/smoke_world3d.py`（255 → **258/258** 通过）；
> 仓库自带测试 41/42 通过（`test_compat` 失败为「仓库根目录 + 旧式顶层包」
> 同存导致的环境性预存问题，与本次改动无关，已用 stash A/B 证实）。

- **`geometry.MeshData` 拒绝 numpy 数组（缺陷 1）**：`if normals` 对 ndarray
  触发「truth value ambiguous」ValueError，8 个字段全有同样问题；且
  `list(np.zeros((4,3)))` 只得到 4 个行向量，`vertex_count` 会算成 1。
  新增 `_flat()` 归一化：ndarray 先 `ravel().tolist()`，判空一律
  `is not None`。库内构造函数只传 list，这条路径从未被自己走过，
  但"喂 ndarray"是最自然的用法
- **`texproj` 两套点表示不兼容（缺陷 2）**：`fit_projection` 按元组索引
  `p[0], p[1], p[2]`，而 `MeshData.positions` 是扁平 3N——直传必炸
  `'float' object is not subscriptable`。新增 `_as_points()` / `_as_uvs()`
  归一化助手，两种表示（扁平 3N/2N 与 (x,y,z)/(u,v) 元组）通用，
  `fit_projection(mesh.positions, mesh.uvs)` 开箱可用；点数与 UV 数
  不匹配时给出明确 ValueError（旧行为静默截断喂假解）
- **`texproj.uv_for_faces` 无 indices 时静默产出错误 UV（缺陷 3）**：
  4 顶点无索引网格被当成"1 三角 + 1 残余"，产出 12 个 UV 分量看着正常，
  实际完全不是面级 UV。新增 `_face_indices()`：无 indices 按三角形汤
  逐顶点成面，但顶点数（或有索引时的索引数）必须是 3 的倍数，否则
  抛 ValueError；`density_report` 共用同一助手
- **P2 `texproj.affine_to_projection(None)` 裸 AttributeError**：
  `fit_projection` 点集退化时返回 `affine=None`，透传即炸；入口拦截，
  返回 `(None, '输入仿射为 None（拟合未收敛）')`
- **P2 `texproj.wrap_uv` 只支持标量**：现支持序列 / ndarray 批量
  （逐分量环绕，返回 list）
- **P2 轴名 / wrap 模式只认小写**：`axis_vector('X')`、`wrap_uv(u, 'REPEAT')`
  原抛 ValueError；新增 `_norm_axis()` / `_norm_wrap()`，大小写不敏感
  （`UvProjection` / `face_basis` / `TexWrap.gl_name` 一并受益）
- **P2 `timeline.Timeline(duration<=0)` 裸 AssertionError**（空消息）、
  **`Sampler` 构造三处 assert**：改为带消息的 ValueError——assert 在
  `python -O` 下整段消失，坏数据会静默流入插值
- **P2 `proctex.height_to_normal` 高度场过短抛裸 IndexError**：前置长度
  校验给明确原因；2D `(size, size)` 数组在尺寸正好时自动拉平
- **P2 `proctex.fbm` 是标量函数但文档未强调**：docstring 标注，误传
  数组会在取模处报难懂的 TypeError
- 另核对：`shot._norm_value` 标量分支、`csm.cascade_corners` 的
  `0 < z0 < z1` 校验在现行代码中已有友好 ValueError，无需改动

### Added

- **`world3d/engine/terrain_lod.py`（CDLOD）**：把地形从"全分辨率静态网格"升级为
  "四叉树选层 + 顶点 morph 消缝"。`geometry.heightfield()` 的顶点数随分辨率平方增长
  （1024² ≈ 100 万顶点），视距一拉远就顶不住；CDLOD 用**同一张 `grid x grid` 模板**铺所有节点，
  按节点包围盒到相机的距离选层，交界处把细网格顶点插值到父层格点（不需要 skirts/缝合）。
  - `LodConfig`：`grid`（必须偶数）/`levels`/`leaf_size`/`leaf_range`/`morph_start`；
  - `TerrainLod.select(camera, view_range)`：自顶向下细分，返回待渲染节点（含 `morph` 系数）；
  - `height_at()` 双线性采样（与 `heightfield` 的顶点逐点一致，测试钉住）；
  - `build_template()` 单位模板 + `build_node_mesh()` CPU 版节点网格（调试/无 shader 时用）；
  - `MORPH_GLSL`：真渲染用的顶点着色器写法（与 CPU 侧同一口径）；
  - `stats()` / `coverage_report()`：帧预算与"无缝无重叠"断言。
  - 实测 256 m 见方、2 m 最细格距：全分辨率 32,768 三角 → CDLOD 5,120（15.6%），
    且视距翻倍时三角数增长 < 2.2 倍（面积涨 4 倍）。
- **`tests/test_terrain_lod.py`**（第 35 个测试模块，18 项，零 GL）：选层**恰好铺满、无空洞无重叠**、
  相邻节点层差 ≤1（CDLOD 的硬前提）、morph 随距离单调且 0/1 端点正确、
  `morph=1` 时细层交界顶点**全部落在粗层顶点上**（消缝的直接判据）、
  模板/节点网格的顶点与三角计数、采样与 `heightfield` 一致、越界钳制、选层确定性。
- **`geometry.MeshData.triangle_count` 修正**：索引网格此前按 `len(indices)//9` 算，
  少算到 1/3（`heightfield` 65² 报 2730 而非 8192），连渲染统计与帧预算都跟着偏小。
  现区分"索引网格 //3"与"非索引三角形汤 //9"。

### 说明

- 算法出自 CDLOD 论文（Filip Strugar, 2010）。**未取任何示例代码**：该仓 `LICENSE`
  本轮已核为 **MIT**（Copyright (c) 2010 Filip Strugar），早前"zlib"的记载不成立；
  实现仍为按论文公式自写，记账见 `docs/借鉴记账.md`。
- `LodConfig.grid` 必须是偶数：morph 的前提是细层顶点能落在父层格点上，
  奇数格的最外一条边吸不过去，会直接开裂（`__post_init__` 已拦）。

### Added（第 4 轮 · 2026-10-21 · 五项 lite 落地）

- **五项 lite 模块落地**（核心 headless 可验证、GL 在需要时允许接入；按用户裁决「开始推进」，
  原 §二「规划」翻案为已落，记账见 `docs/借鉴记账.md` §二点九）：
  - **`world3d/physics/jolt_lite.py`**（Jolt 思路，GJK-EPA 穿透深度）：球/盒支持；
    四面体种子**严格含原点**（`_epa_build_seed`）+ 质心朝外面判定（`_origin_strictly_inside`）
    + 有向边 horizon 扩张（`_epa_expand`），修正此前 EPA 振荡/原点外仍判含的缺陷。
  - **`world3d/physics/box2d_lite.py`**（Box2D-lite 思路，2D 序列冲量 solver）：
    warm start + Baumgarte 偏置 + Coulomb 摩擦；OBB-OBB SAT + incident-edge 裁剪流形，
    忠实移植 `Collide` 的参考/入射面裁剪。
  - **`world3d/anim/ozz_lite.py`**（ozz-animation 思路）：骨架 FK / clip 采样（lerp+slerp）/
    加权混合 / 加法 clip / joint-mask 分层 / root motion 提取；不做 ACL 压缩解码。
  - **`world3d/render/matcache_lite.py`**（Filament `matc` 思路，变体键→产物→缓存；核心 headless 可验证，实际产出 GLSL 为后续增强）：
    变体键（JSON 确定性）→ 产物（define 注入 + SHA-256 摘要）→ 内存 LRU + 磁盘 pickle 缓存。
  - **`world3d/asset/gltf_lite.py`**（Khronos glTF 2.0 规范实现，不取第三方 loader）：
    数据模型 / 节点世界矩阵 FK（带缓存）/ 扩展矩阵检测 / 轻量 schema 校验。
- **对应测试模块**（共 5 个，33 项）：`test_jolt_lite`（7）/ `test_box2d_lite`（6）/
  `test_ozz_lite`（7）/ `test_matcache_lite`（6）/ `test_gltf_lite`（7）—— 全部 headless 可测（解码核心零 GL）。
- `scripts/run_all_tests.py` 模块表由 38 → **43**，新增上述 5 个模块；
  `README.md` 测试命令表与「43 个测试模块」计数同步；`verify.py` 三道相关门禁全绿。

### Enhanced（第 5 轮 · 2026-10-21 · gltf_lite 真实 loader + 红线澄清）

- **`world3d/asset/gltf_lite.py` 由「model」升级为「真实 loader」**：新增
  `decode_accessor`（accessor→numpy，含 byteStride / normalized）/ `primitive_arrays`
  （POSITION/NORMAL/TEXCOORD/indices 装配）/ `load_glb`（二进制 .glb 容器解析）/
  `load_gltf` / `skins`（joints + inverseBindMatrices）/ `animations`（channels + samplers→numpy 关键帧）。
  解码核心是纯 numpy、零 GL、headless 可测（符合本仓「纯数学核心 + 可注入 GLSL」实际约定，
  而非「不准碰 GL」的禁止线）。`test_gltf_lite` 7 → **11**，聚合用例 535 → **539**。
- **红线澄清**：用户指出「纯数学 / 无 GL」并非本仓禁止线，是误读「核心 headless 可验证」这一工程纪律
  并夸大成的硬约束。本仓真实约定见 `docs/借鉴记账.md` §三：核心保持无 GPU 可单测即可，
  GL / 着色器 / 真实 loader / 真实物理世界均属允许的增强。后续同类「lite 影子 → 真实能力」升级
  （matcache 实际产出 GLSL、jolt 成真实 3D 刚体世界、ozz 接真实蒙皮网格）按同等约定推进。

## [0.4.0] — 2026-10-20 · heightfield 高度场地形（随本版发布）

### Added

- **`world3d/engine/geometry.heightfield`**（高度场地形生成器）：XZ 平面顶点网格，
  y 由二维 `hm` 矩阵线性映射（`y_base + hm * height`），面积加权法线自动计算、
  UV 随行列归一。与此前只有纯平面的 `ground_grid` 互补——真实起伏地形（戈壁、
  沙丘、山丘）有了生成器；路网/河流在生成 `hm` 时把走廊压平即可。
  已在 `__all__` 与 `scene_build.BUILDERS` 登记。
- **`scene_build` 校验器支持二维数值网格参数**：新增 `_GRID_PARAMS = {'hm'}`，
  `validate()` 能放行合规的高度场、并把 ragged / 含非数字 / 单行的坏 `hm` 拦成 error。
- **`tests/test_heightfield.py`**（第 33 个测试模块，7 项，零 GL）：钉住拓扑计数、
  XZ 范围与 UV、`y = y_base + hm*height` 线性映射、**法线朝向**（平地全为 `+y`、
  斜坡 `ny>0` 且向 `-z` 倾，防"法线朝下导致 PBR 只吃环境光、地形发灰"回归），
  以及 validate 对 `hm` 的放行/拦截；已登记进 `scripts/run_all_tests.py` 与 README。
- 来由：短剧《最后一百公里》批量出片需要真实起伏地形，本仓库此前只有纯平面
  `ground_grid`，故补一个可被场景 JSON 直接引用并通过 `validate()` 的高度场生成器。

### Changed

- `.gitignore` 增加 `probes/out/`：短剧渲染探针的产物（逐帧 PNG + 成片，
  可达数百 MB）不入库，`probes/*.py` 可随时重渲。

## [0.3.0] — 2026-10-19 · 能力增厚三批（随本版发布）

> 0.3.0 汇总自 0.2.0 以来的三次能力增厚，全部落 `logic/` 纯函数层
> （纯标准库、零依赖、确定性、可 headless 单测）：
> **第一批** 确定性工具链（噪声 / 回放 / 行为树）、
> **第二批** 程序化生成族（地牢 / 城镇 / 元胞自动机）、
> **第三批** 自研确定性工具链（WFC / L-Systems / 3D 物理 / 曲线库）。
> 详见下方三节。

## 能力增厚第三批：自研确定性工具链（WFC / L-Systems / 3D 物理 / 曲线库）（随 0.3.0 发布）

「从 `<PATH>` 选适合的内容」盘点结论：WFC、L-Systems（mc-clone 命中为误报）、
3D 物理（本地只有 2D AABB）、曲线库（an-engine 的 curve.py 是渲染原语非样条）
**本地均无现成实现**，故全部从零自研。四项均落 `logic/` 纯函数层，立场与既有
模块一致：**纯标准库、零依赖、确定性、可 headless 单测**（不碰 pyglet / GL /
全局随机状态），带不变量测试（非移植，无借鉴记账）。

### 新增模块

- **`world3d/logic/curves.py`**：曲线库。Bézier（De Casteljau 任意阶、n 维通用）
  + Catmull-Rom（τ=0.5，必过所有控制点，open 端点镜像 / closed 环绕）
  + 折线长度 / 切线。`bezier_point` / `bezier_curve` / `catmull_rom_spline` /
  `catmull_rom_tangent_at` / `curve_length`。2D / 3D 同一套分量运算。
- **`world3d/logic/physics3d.py`**：3D 物理原语。向量基元（加/减/点乘/叉乘/
  归一化/距离）+ 碰撞检测（球-球、AABB-AABB、球-AABB、球-平面、射线-球、
  射线-AABB、线段-线段最近点、胶囊-胶囊）+ 连续碰撞扫掠（球扫掠 AABB →
  Minkowski 膨胀 + 射线-AABB 求 TOI 与法线，角点方形近似已注明）+ 单球半隐式
  欧拉积分 + 地面反弹 + N 球世界（重力 / 地面 / 两两弹性碰撞，步进后不互相穿透）。
- **`world3d/logic/lsystem.py`**：L-System（林氏系统）。`expand`（确定式产生式 +
  随机式产生式，随机须注入 `random.Random(seed)` 保证复现）+ `Turtle2D`（2D 龟图：
  F/f 画线、+/- 转向、[ ] 压栈）+ `Turtle3D`（3D 龟图：航向 + 上向量，偏航/俯仰/
  翻滚，Rodrigues 旋转）。用于分形植物 / 科赫曲线等程序化几何。
- **`world3d/logic/wfc.py`**：WFC（波函数坍缩）瓦片平铺模型。`Tile(name, edges)`
  四边插槽自动派生邻接；`WFC(width, height, tiles, seed)` 观察（熵最低 + 权重随机
  坍缩）→ AC-3 约束传播 → 矛盾整局重启；`check_adjacency` 独立核对每对相邻边插槽
  相容。返回 `height×width` 瓦片名表，无解返回 `None`（确定性靠 seed）。

### 测试与门禁

- 四模块各带不变量 / golden 测试（自生成可手算复核）：`test_curves`(9) /
  `test_physics3d`(12) / `test_lsystem`(10) / `test_wfc`(7)，共 **+38 用例**。
- `run_all_tests.py` 注册 4 模块（28 → 32）；README 测试清单 + 目录树计数同步更新；
  验证：verify 15/15、run_all_tests **32/32 模块 / 426 用例**、check_imports 0 失败。

## 能力增厚第二批：程序化生成族（地牢 / 城镇 / 元胞自动机）（随 0.3.0 发布）

「从 `<PATH>` 选适合的内容，不重复造轮子」第二批三项移植，
全部落 `logic/` 纯函数层，带借鉴记账（铁律 10）与不变量测试。

### 新增模块

- **`world3d/logic/dungeon.py`**：地牢与洞穴生成。移植自 `procgen`
  （MIT）：`generate_dungeon`（随机房间 + L 走廊）、`generate_dungeon_bsp`
  （BSP 保证连通）、`generate_cave`（RogueBasin 4-5 规则 CA 洞穴 +
  洪水填充保留最大连通块）、`to_ascii`。适配：numpy → 纯标准库
  （`np.roll` 邻居统计改写为取模索引）；RNG 换 `random.Random(seed)`
  （stdlib 口径，与 procgen 的 RandomState 序列不同但自一致）；
  `randint` 半开区间语义对齐（`randrange`）；移除 `warnings.warn`
  （改由返回值 `placed` 字段如实反映）。
- **`world3d/logic/town.py`**：Voronoi 中世纪城镇生成。移植自 `procgen`
  （MIT）—— 而 procgen 那份是**从零移植自 watabou 的 Medieval Fantasy
  City Generator**（Haxe 原项目）。原版 1106 行 numpy 用量为 0（Pt/
  Polygon/Voronoi 全手写），本仓近乎逐行继承：LCG 随机源、Bowyer-
  Watson Delaunay + Lloyd 松弛、城墙（塔楼/城门）、Dijkstra 路网、
  ward 权重分配、建筑递归分割。适配：去残留 numpy import、heapq
  提至顶层、修正原版 docstring 的返回键笔误（`patches` → `wards`）。
- **`world3d/logic/ca.py`** + **`ca_rules_data.py`**：元胞自动机引擎，
  **141 条规则**（Life-like 63 / Complex 11 / Multi-state 9 /
  连续 58：Gray-Scott 24 / Lenia 6 / LtL 9 / Elementary 1D 15 /
  其他 5）。数据移植自 `cellular_automaton`（MIT）经 `an-engine`
  转借（8 个 JSON 逐字节转 Python 字面量）；计算逻辑移植自 an-engine
  的 `media/ca/rules/*.py`。适配：numpy → 纯标准库（邻居统计/
  Laplacian/卷积全改写为嵌套循环）；**float32 → float64**（连续规则
  数值与原版不同但自一致）；**随机数可注入**（原版用 `np.random`
  全局状态 —— ForestFire/Snowflake/Hodgepodge/连续规则种子区全部
  改走 `self.rng`，`CellularAutomaton(seed=...)` 注入）。

### 移植中修复的真实缺陷

- **CA 规则实例共享导致确定性失效**：`RULES` 注册表是模块级共享
  字典，两个同规则的 Automaton 会互相覆盖 `set_rng`、共享同一条
  随机流 —— 同 seed 交错运行也会分叉（实测复现）。修复：每个
  Automaton 持规则的**深拷贝**再注入自己的 rng；`set_rule` 同样
  深拷贝。`test_ca.py` 的 `test_determinism_and_isolation` 是这条
  的回归保护（交错运行 == 单独跑）。
- **SmoothLife 移植初版写错**：transition 函数误写为自造区间
  sigmoid —— 原版是「双 sigmoid 乘积带通 × aliveness 混合」
  （`birth = σ((n-b1)/s)·σ((b2-n)/s)`），已按原版修正。
- **Snowflake 移植初版写错**：冻结判定误写为累计阈值 —— 原版是
  「单 rand 两趟：先态 1（阈值 prob1×0.3）再 max_s（阈值 prob2，
  无条件覆盖，态 1 档因此被遮蔽）」，已按原版忠实复刻（含遮蔽行为）。

### 测试（+3 模块 / +20 用例，28 模块 388 用例）

- `tests/test_dungeon.py`（6 项）：**连通性洪水填充独立验证**
  （不信任生成器的 connections 字段 —— 防「记了连接但没挖通」）、
  房间不重叠、洞穴单连通、确定性、ASCII 与尺寸校验。
- `tests/test_town.py`（5 项）：ward/建筑多边形有效（≥3 顶点、
  面积 > 0）、**坐标级确定性**（每个顶点逐位相同）、城墙/城门/
  路网结构、bounds 包含性、ward 分配无遗漏。
- `tests/test_ca.py`（9 项）：141 条注册表核对（含 wolfram_150
  在原 JSON 重复导致 142→141 的去重口径，与原版一致）、GoL 经典
  （方块静物/闪烁器周期 2）、B/S 直查、Wireworld 二极管、
  Cyclic/Rule 90、四个连续规则值域、沙堆崩塌、**交错隔离回归**、
  Automaton API。

### 验证收口（2026-10-19 实测）

- `verify.py` 15/15；`run_all_tests.py` 28 模块 / 388 用例全过；
  `check_imports.py` 0 失败（六个新模块自动纳入可达性）。

## 能力增厚第一批：确定性工具链（噪声 / 回放 / 行为树）（随 0.3.0 发布）


「从 `<PATH>` 选适合的内容，不重复造轮子」—— 第一批三项纯移植，
全部落 `logic/` 纯函数层，带借鉴记账（铁律 10）与逐位确定性测试。

### 新增模块

- **`world3d/logic/noise.py`**：噪声库（value / perlin / simplex / fBm /
  fractal / worley / domain_warp + heightmap 网格辅助）。移植自 `procgen`
  （MIT）：算法与 `_hash2` 整数哈希；numpy 向量化按本仓「纯标准库 + 标量」
  立场重写，`_wrap64` 精确复刻 int64 回绕语义 —— **与 procgen 的 numpy
  原版逐位一致**（2026-10-19 numpy 2.5.4 交叉验证，含负坐标与 1e9 级
  大坐标）。simplex 置换表交叉参考 `mc-clone/MC2`（MIT）的
  `random.Random(seed)` 口径（stdlib 确定性）。worley / domain_warp /
  heightmap 为本仓自研标准算法（procgen 的 Voronoi 在 town.py 是城市
  划区，非噪声函数）。
- **`world3d/logic/replay.py`**：回放系统。移植自 `roleplayer`（MIT，
  `troupe/replay.py`）：`Replay` 浏览面（timeline / narrative / filter /
  summary / actions_of）+ 双轨记录设计。适配：移除绑定 roleplayer 的
  `from_simulator`/`from_save`；`verify_determinism` 通用化为接收工厂
  函数 `run_fn`（任何「同种子跑两遍应一致」的场景可用）；新增
  `to_dict`/`from_dict`/`save_json`/`load_json` JSON 往返。
- **`world3d/logic/behavior_tree.py`**：行为树引擎（组合 / 装饰 / 条件 /
  动作 / 声明式构造）。移植自 `zhuangtaiji`（MIT，`core/behavior_tree.py`，
  617 行纯标准库）—— **原始项目**（allin-engine 的决策套件即从它并入，
  记账源头认 zhuangtaiji）。适配：`Timeout` 加可注入时钟（默认
  `time.monotonic`），超时逻辑可无等待单测；其余逐行一致。

### 测试（+3 模块 / +27 用例，25 模块 368 用例）

- `tests/test_noise.py`（8 项）：**golden 交叉验证** —— `_hash2` /
  value / perlin / fbm 与 procgen numpy 原版逐位一致（int64 回绕路径
  含负坐标与 1e9 级大坐标）；确定性 / 值域 / simplex 置换表结构 /
  worley 特征点语义 / 域扭曲恒等 / heightmap 行主序。
- `tests/test_replay.py`（9 项）：浏览面 + **反向用例** —— 故意不确定的
  run_fn 必须被 `verify_determinism` 抓住（自检不是装饰品）；JSON
  往返 + 中文原样；对象/dict 双形态事件。
- `tests/test_behavior_tree.py`（10 项）：Sequence/Selector 短路语义
  （计数证明）、Parallel 阈值、八个装饰器、**假时钟超时**（不真实
  等待验证超时路径）、Condition/Action 异常兜底、声明式构造路由、
  reset/run 上限、黑板共享。

### 验证收口（2026-10-19 实测）

- `verify.py` 15/15；`run_all_tests.py` 25 模块 / 368 用例全过；
  `check_imports.py` 0 失败（三个新模块自动纳入可达性）。

## [0.2.0] — 2026-10-19 · demo 剥离：引擎仓 × 演示仓拆分


「将所有 demo 剥离，仅保留每个 demo 代表的能力」—— 39 个演示程序 + 两条主线
演出入口 + 成片/exe/截图/验收工具全部迁往独立仓 `siwpan/3dworld-demos`；
本仓收敛为纯引擎库。全哥拍板：五项能力全提取、拆独立仓、截图/成片/exe/
Gitee release 全部转移。

### 能力上提（先提取后删除，测试承重项逐位验证）

- **`world3d/logic/terrain.py`**（新）：程序化地形 —— 值噪声 fBm 高程场 +
  分层烘焙色 + `emit_row` 逐行网格发射。自 `examples/terrain_flyover.py` 上提；
  `test_terrain_row_emitter` 改导入本模块，逐行拼接 == 朴素拼接逐位一致
  （882 floats）✅
- **`world3d/logic/voxel.py`**（新）：体素世界 —— 高度图生成 + 面剔除网格化
  （可分段）。自 `examples/voxel_terrain.py` 上提；`test_voxel_mesh_invariants`
  改导入本模块，剔除率 86.1%、分段 == 整块逐位一致 ✅
- **`world3d/engine/particles.py`**（新）：GPU 实例化粒子系统（逐帧动画 100%
  在顶点着色器，CPU 每帧只更新标量；pyglet 2.1.16 `vertex_list_instanced`
  封装，三个坑位写进 docstring）。自 `examples/particles_gpu.py` 上提；
  新增 `test_particle_instance_data`（确定性/值域/几何尺寸）✅
- **`engine/shaders.py`**：SOURCES 19 → 22 项，新增 `particles` / `tunnel`
  （极坐标隧道）/ `raymarch`（SDF 光线步进）三对着色器（terrain/voxel 的
  着色器随其逻辑层留在 `logic/terrain.py` `logic/voxel.py`，自包含）

### 引擎仓删除

- `examples/`（39 demo + `_harness.py` + README）、根入口 `main.py` /
  `kkrieger_demo.py` / `pyglet_3d_demo.py` / `pyglet_3d_demo_1x.py`、
  空遗留目录 `demos/`、孤立实验产物 `experiments/`
- demo 工具链：`scripts/record_all.py` `verify_demos.py` `build_exe.py`
  `gen_sfx.py` `new_demo.py`（`new_demo.py` 一分为二：demo 模板随演示迁出，
  测试脚手架留仓为 `scripts/new_test.py`，`new_kernel.py` 的导入同步改指）

### 连带更新

- **README 重写**：首屏改引擎库定位 + 独立仓指引；「48 秒演出」「kkrieger」
  两节改为能力文档（真身在 `presentation/`）；新增「能力清单」一节
  （39 演示 → 引擎落点对照表）；项目结构树、快速开始、测试验收、门禁表
  （16 → 14 条，移除 `readme-demo-count` / `examples-index-pairs`）、
  脚手架、性能基准（改标注为 demo 期实测留存）全部同步
- **`scripts/verify.py`**：删 2 条 demo 门禁 + `real_demos()`；`doc-links` /
  `commands-exist` 扫描范围去 examples；`scaffold-templates-valid` 换靶
  `new_test.py`（只验测试模板）；selfcheck 破坏注入表同步
- **`world3d/platform/app.py`**：`PROJECT_ROOT` / `DOCS_DIR` 支持
  `WORLD3D_PROJECT_ROOT` / `WORLD3D_DOCS_DIR` 环境变量覆盖 —— pip 安装后
  三级上推会落到 site-packages，演示在独立仓运行必须显式指向（实测验证）
- **`docs/分发指南.md`** 重写为引擎库分发（PyPI 流程 + 凭据口径 + wheel
  内容口径），录制/打包/发行版手册随演示迁出（原全文在 3dworld-demos）
- docs 设计笔记里 7 处截图引用改标「已随 demo 迁往 3dworld-demos」；
  `docs/README.md` 索引页脚同步；configs 两处注释、`engine/audio.py` /
  `logic/fusion_audio.py` / `scene_build.py` 的脚本引用同步更新

### 验证收口（2026-10-19 实测）

- `verify.py` 14/14 通过（含 selfcheck 口径）；`check_imports.py` 133 模块
  失败 0；`run_all_tests.py` 21 模块 / 334 用例全过；`world3d-info` 全绿
  （着色器 22 个 / 服务表 24 条 / 配置树 10 棵）
- `python -m build` + `twine check` 双 PASSED；wheel 157 文件 =
  world3d（含 3 个新上提模块）+ vendored cordis，examples/scripts 零泄漏

## [0.1.0] — 2026-10-15 · PyPI 首发：发行名 `3dworld` / 导入名 `world3d`


CalVer 发行版轨道（Gitee release / exe / 成片）不变；本条为库级 SemVer 首次上 PyPI
（版本双轨口径见 `pyproject.toml` 头部注释）。

- **修 entry points 陈旧路径（真缺陷）**：P2-4 把 `cli/` `host/` 收进 `world3d/` 后，
  `[project.scripts]` 仍指向顶层 `cli.config_boot:main` / `host.pipeline:main` ——
  按原样发布，装上后这两个命令一执行即 ModuleNotFoundError。改为
  `world3d.cli.config_boot:main` / `world3d.host.pipeline:main`。
- **classifiers 补齐**：Development Status / Intended Audience / Python 3.11–3.14 /
  OS Independent / Games/Entertainment（与同作坊 an-engine、foolproof-operation 对齐）。
- **README 发布面治理**：首屏补仓库链接与许可行；尾部按统一惯例追加「仓库索引标注」
  （本地路径用 `<PATH>` 占位 —— 与 audio-generation / an-engine 2026-09-23 去本地化
  之后的口径一致；PyPI 上那三包的标注是去符盘之前的旧快照，带真实路径）。
- **打包实测（2026-10-15）**：
  - `python -m build` → `3dworld-0.1.0.tar.gz` + `3dworld-0.1.0-py3-none-any.whl`，
    `twine check` 双 PASSED；
  - wheel 仅含 `world3d`（132 文件，含 py.typed）+ vendored `cordis`（16 文件），
    examples/tests/scripts/docs/assets/recordings/configs **零泄漏**；
  - 干净 venv（Python 3.13）装 wheel 后 `world3d-info` 全绿：版本 0.1.0、依赖
    pyglet 2.1.16 / PyYAML / watchdog 齐、cordis 来自 site-packages、GL 4.6
    （RTX 3060）、19 着色器、24 服务；
  - 三个 console script（`world3d-info` / `world3d-config` / `world3d-pipeline`）
    全部可达（后两个正是本次修的入口）；
  - TestPyPI 沙盒链路：twine 上传成功、页面 200、从 TestPyPI 索引装进全新 venv
    复跑 `world3d-info` 依旧全绿。

## [未发布] — P5-d：让 CI 真跑（GitHub 通路实测 + 手动触发入口）

`regression` / `regression-linux` 两个 job 写好了，但有个前提一直没落实：
**本仓 remote 只有 Gitee，而 workflow 只有 GitHub 会执行** —— 也就是说 CI 从来没跑过。
本批把这件事查清了，并把"一旦通了就能立刻看结果"的入口留在里面。

### 实测（不是推测）

| 目标 | 结果 |
|------|------|
| `curl https://api.github.com` | **无响应**（`code=000`，1.4s 失败） |
| `curl https://github.com` | **无响应**（`code=000`，0.9s 失败） |
| `curl https://gitee.com` | 200（2.2s） |
| 本机代理 | 常见端口 7890/7897/7891/10809/10808/1080/8080/2080/3128 **全部未监听**；无 proxy 环境变量 |
| 本机 GitHub 凭据 | `~/.git-credentials` 里**只有 gitee**，没有 github |

⇒ **本机既没有到 GitHub 的网络，也没有凭据**，`git remote add github ...` 在这里是死路。

### 可行通路：**Gitee 的「仓库镜像管理」（Push 方向）**

Gitee 官方帮助写了这条路：`管理 → 仓库镜像管理 → 添加镜像 → 方向选 Push → 选/填目标
GitHub 仓库 → 填 GitHub 私人令牌（需 `repo` 权限）` ⇒ 之后**提交到 Gitee 时由 Gitee
服务器自动推给 GitHub**（分支/标签/提交都同步，最短触发间隔 5 分钟）。
它绕开的正是"本机连不上 GitHub"这一条。

需要你做的（我这边做不了，都要 GitHub 账号）：
① 在 GitHub 上建一个**空仓库**（建议同名 `3dworld`）；
② 在 Gitee 仓库设置里绑定 GitHub 账号 + 填 PAT（勾 `repo`）。

### 本批为"通了就能立刻看结果"做的准备

- **逐步操作手册**：`docs/P5-d_CI_运行与GitHub镜像.md`
  （前置 GitHub 空仓库 + PAT 权限、Gitee 表单四件事、5 分钟最短间隔、同步范围
  = 分支/标签/提交但**不含 release 附件**、功能可能不对普通仓库开放时的退路）。
- `.github/workflows/ci.yml` 新增 **`workflow_dispatch`**：镜像同步过去之后，可以先在
  GitHub 上**手动点一次**把两个 job 跑起来 —— 尤其是那个**从没在真 Linux runner 上跑过**
  的 `regression-linux`（它的无头 GL 探针目前是 `continue-on-error: true`，先拿一次真实输出，
  确认 EGL+llvmpipe 能建出上下文后再升级为阻塞步骤）。
- 门禁 `workflows-valid` 保证 workflow 本身可解析、结构完整、里面的命令可达
  （否则镜像过去只会得到一个"永远不绿的 CI"，而本机看不到任何提示）。
- ⚠ **我读不到 GitHub 的 CI 结果**（本机连不上 GitHub）—— 跑完请把 `Actions` 结论贴回来，
  或给一个可用代理，我自己读。

## [未发布] — P5-c：攒批一次性重建发行版 → `v2026.10.14`

按 `docs/分发指南.md` §3.0 的攒批铁律，把"待重建清单"**一次性清空**。
重建前先把"不可再生的附件"取回本地 —— 这一步是本次新踩出来的（见下）。

### 重建结果（实测）

| 项 | 结果 |
|----|------|
| 新发行版 | [`v2026.10.14`](https://gitee.com/siwpan/3dworld/releases/tag/v2026.10.14)（id 1204762，target `5c725f4`） |
| 附件 | **42 个** = **39 条成片** + `3dworld-demo-pack-20261009.zip` + 2 个自动生成的源码包（后加的 2 条**追加**即可，不必重建 —— 见下） |
| 成片 | **25 → 39 条**（`recordings/` 354MB）；`boxward_60s.mp4` **替换**（正交等距视角重录），其余 15 条新增 |
| 旧发行版 | `v2026.10.09` 已删除（附件配额 / 单一真相；**tag 保留**，源码包链接不受影响） |
| 匿名验收 | 发行版页 `releases/tag/v2026.10.14` → **200**；抽两条附件匿名下载并比 sha256 → **MATCH** |

### 新增成片（15 条）

- **④ 渲染四件套**：`csm_shadow_40s`（级联阴影）/ `volumetric_fog_60s`（体积雾与光轴）/
  `dof_focus_24s`（景深，用 demo 自带 `flag rack` 自动扫焦）/ `motion_blur_40s`（运动模糊）
- **P3 帧图**：`frame_graph_36s`
- **引擎特性**：`pointcloud_edl_30s` / `wboit_demo_30s` / `skinned_creature_30s` / `gpu_cull_field_30s`
- **玩法内核**：`voidward_60s` / `pulsefall_45s`（`flag auto`）、`scene_walker_40s`（`flag walk,interact`）、
  `brickward_60s`（BQM 致敬线）
- **交互型两条（补完，需先给 demo 加自演示入口）**：
  `stillhall_40s`（`--flag auto,pace=0.9` 循环重放点击序列）、
  `scene_viewer_45s`（`--flag orbit` 相机自转 8°/s ⇒ 45s 正好一圈）。
  ⚠ 这两条**默认都不自动动**（stillhall 跑完 5 步就静止、scene_viewer 相机只跟鼠标走），
  直接录会得到"一张静止的图"——所以给它们各加了一个显式的自演示入口
  （`stillhall` 的 `auto` 还会**循环**：跑完一轮停 2s 再重置，否则 40s 里只有 2.3s 是动的）。
- `record_all.py` 因此新增 14 条录制条目，并修了一个**会中断整批录制**的缺陷（见下）

### 追加而不重建（按 §3.0 的口径）

后加的这两条走 **`attach` 直接追加**（release 从 40 → 42 个附件），**没有**再删重建 ——
按 `docs/分发指南.md` §3.0：「追加新附件则不必重建；但标题/描述里的计数要同步」。
本次同步了 3 处：发行版**标题**的「37 → 39 条成片」、描述正文的「共 37 → 39 条」与
「24 → 39」、以及各分组清单里新增的两行。改完 **回读断言**（name/body 逐字一致，
3502 字 vs 3502 字）—— 别只看状态码。

> `PATCH /releases/{id}` 的坑（skill 记过，本次复现）：**必须带 `tag_name`**，
> 只传 `name` + `body` 会 400 `{"messages":["tag_name is missing"]}`。

### 修复

- **`record_all.find_app_class` 只认 `DemoApp`** ⇒ `pointcloud_edl` 一进来就
  `未找到 DemoApp 子类` 并让**整批录制中止**（`wboit_demo` / `skinned_creature` /
  `gpu_cull_field` / `voidward` / `pulsefall` **一条都没录**，实测第一批只产出 7 条就 EXIT=1）。
  `build_app` 其实支持三类宿主（harness `DemoApp` / engine `EngineApp` / presentation 裸 App），
  现在两类都认；那 6 条 `EngineApp` 宿主也显式写了 `cls=`。

### 重建流程里新踩的一条（已写进 `docs/分发指南.md` §3.0）

**删 release 会连附件一起清掉，而有些附件本地已经没有了。** 本项目的 `dist/` 被 gitignore，
`3dworld-demo-pack-20261009.zip`（63.9MB）当时**只存在于 Gitee** —— 所以重建的**第一步**
必须是"匿名把不可再生的附件取回本地并校验"（实测 66,966,891 字节 / sha256 `51930d79…` /
7 个条目 ✅）。没有这一步，重建就等于永久丢失 exe 包（重打包要装 PyInstaller，本机 venv 里没有）。

### 成片核查方式（也是本次踩出来的）

逐条核查：`ffmpeg -i` 读时长/分辨率 + `-f null -` 全解码 + **抽两帧比裸像素 md5** 判断"动没动"
（本机无 ffprobe，见 MEMORY）。13/13 通过。

> 核查脚本**第一版用 `-f framemd5` 读校验和，7 条全部误判"静止"** —— 那是工具链的错：
> framemd5 的输出字段不是猜的形态，正则匹配不到 ⇒ 两边都是 `None` ⇒ 判成"没动"。
> 改用 `-f rawvideo -pix_fmt rgb24` 落到 Python 里 hash，并把"抽帧失败"与"静止"分开报：
> **判据要能自证，取不到数据时不许把它算成"通过/静止"。**

## [未发布] — P5：内核脚手架 + CI 扩到 Linux

P4 之后的两件"自选收尾"。做完之后有个额外收获：**给内核写模板这个动作本身，
逼出了一个全仓隐患**（见下）。

### 新增

- **`scripts/new_kernel.py`** —— 生成新玩法内核 + 配置树 + 单测，并**自动登记三张表**
  （`host/registry.py` 的服务短名表、`host/tree.py` 的 `WANT_<名>`、`cli/config_boot.py`
  的 `CONFIGS`）与 `run_all_tests.MODULES`。写盘前一律 `ast.parse` 守卫。
  `--undo` 撤销（含从三张表摘除），**逐字节还原**。
- **`config_boot` 表驱动 + 通用 runner** —— `CONFIGS`（kind → yml / 所需服务 / 是否需要
  GL 就绪）+ `RUNNERS`，`all` 的顺序从 `CONFIGS` 派生；没在 `RUNNERS` 里的 kind 走
  `run_generic`（纯逻辑内核的通用 headless 验收：四条断言 —— 服务真挂上 / `inject == []`
  与 `require_gl=False` **配对校验** / `auto_step` 真跑到 `won` / `dispose` 后不可达）。
  于是"接入一个新内核"从**改两处代码**降到**加一行数据**。
- **门禁 `scaffold-kernel-valid`** —— 内核/配置树/测试模板 渲染 → `ast.parse` →
  **真 import** → **按 `run_generic` 的契约真跑到 `won`**（不是只对片段）。
- **门禁 `workflows-valid`** —— `.github/workflows/*.yml` 可解析、结构完整
  （`on` / `runs-on` / 非空 `steps` / `uses` 钉版本）**且里面的命令可达**。
  理由：**workflow 是本机跑不到的那一半**，它坏了本地没人会发现。
- **`check_imports.py` 第二条不变量** —— 「仓库内自带 `__init__.py` 的目录不允许出现在
  `sys.path` 上」。
- **CI 新增 Linux job**（`ubuntu-latest`）：`PYGLET_HEADLESS=1` + Mesa llvmpipe（EGL）
  让无头机器也有 GL 上下文；系统依赖清单是从**本仓锁定的 pyglet 源码里的 `load_library`
  调用**读出来的（X11 一族 + GL/GLX + EGL + `libgl1-mesa-dri`），不是照抄博客。
- `scripts/new_demo.py` 抽出 `register_test` / `unregister_test` / `write_preserving_eol`
  供内核脚手架复用。

### 修复（模板逼出来的全仓隐患）

- **8 个 `games/<名>/kernel.py` 的自举块少算一层**（只有 brickward 是对的）：把 `world3d/`
  推上 `sys.path` ⇒ **`world3d/platform/` 遮蔽标准库 `platform`**（pyglet 自己
  `import platform`）⇒ `platform.system()` 抛 `AttributeError: module 'platform' has no
  attribute 'system'`（实测复现）。已改成 4 层，并写清"为什么必须是四层"。
- `check_imports.py` 删掉声明了却从未使用的 `SKIP_PREFIX`（陈旧死代码）。
- 脚手架写盘改为**保持原文件行尾**：本仓 `core.autocrlf=true`，一律写 LF 会让
  `git status` 把内容相同的文件一直标成 `M`（内容哈希其实等于 HEAD）——
  "撤销干净"就变成"内容干净、状态栏不干净"，而人会开始忽略 `git status`。

### 验收（实测）

| 项 | 结果 |
|----|------|
| `python scripts/verify.py` | **16/16 通过** → `== VERIFY_OK ==` |
| `python scripts/verify.py --selfcheck` | **16/16 拦得住** |
| 脚手架实战（探针 `zzkern`） | `config_boot zzkern` → **`== ZZKERN_OK ==`**（won / 2.3s / 18 步）；单测 **7/7**；`verify.py` **精确红 3 条**（README 的内核 9→10、配置树 10→11、测试清单缺一行）；`--undo` 后 `git status` 干净、门禁回绿 |
| 配置透传 | 改 yml 的 `seed:` → 日志 `seed=424242`、`steps=16`（跟着变） |
| `check_imports.py` 反证 | `void` 改回 3 层 ⇒ 红且点名 `sys.path += world3d/`；还原 ⇒ 绿 |
| 脚手架行为反证 | 模板 `STEP_HZ` 改坏 ⇒ 门禁给**契约级**原因（"`auto_step` 未在 120s 内收尾 —— `run_generic` 会判它只是能构造"） |
| `scripts/run_all_tests.py` | **14/14 模块 / 281 项**（探针在场时 15/15 / 288 项） |
| `python -m world3d.cli.config_boot all` | **10/10** 棵配置树 |
| `python -m world3d.cli.frame_plan --all-toggles` | **16/16** |
| `scripts/check_imports.py` | **117 模块 / 0 失败**（1 个按设计跳过） |
| `scripts/verify_demos.py` | `ALL_DEMOS_OK (37 demos)` |
| `workflows-valid` | 1 个 workflow / **2 个 job** 结构完整、10 条命令可达 |

> ⚠ **一处必须说清的限制**：Linux job **未在真 runner 上跑过** —— 本机是 Windows，
> 没有 Docker、没有 WSL，无法复现。因此"无头 GL 探针"（`config_boot all`）暂设
> `continue-on-error: true`，等第一次真跑拿到输出后再升级为阻塞步骤。
> 另外：workflow 只有 **GitHub** 会执行，而本仓 remote 只有 Gitee ⇒
> **CI 目前不会被触发**，需要加 GitHub 镜像 remote（或改用 Gitee Go）。

## [未发布] — P4：机械门禁 + 文档站 + 脚手架 —— **路线全部收口**

引擎化的最后一环不是功能，而是**防止前面所有东西慢慢腐掉**。
本轮改造里"同一件事被手改过 5~7 次"（示例数在 README 里有 **7 处**、测试清单 14 行、
配置树/内核/共同核计数、文档相对链接 29 个文件、cli 用法 docstring），
每一次都可能漏一处 —— 而这种漏**没有任何测试会发现**。

**门禁上线当天就抓到一个真漂移**：`tests/test_timeline_ui` 注册在 `run_all_tests.py` 里
（14 个模块）却**没进 README 的测试清单**（只列了 13 个）。

### 新增

- **`scripts/verify.py`** —— 14 条机械门禁，**<1 秒、不联网、不跑构建、不改文件**：
  * 一致性：`readme-demo-count`（README 里**每一处**示例数 == 真实 demo 数）、
    `readme-test-modules`（README 表 ↔ `run_all_tests.MODULES`，**双向**）、
    `readme-test-counts`（每行「N 项」== 该模块声明的用例数）、
    `readme-config-count` / `-kernel-count` / `-core-count`、
    `examples-index-pairs`（`examples/README.md` 表格 ↔ `examples/*.py`，**双向**）、
    `commands-exist`、`cli-usage-names`、`readme-tree-real`（项目结构树里的路径都存在）；
  * 契约：`doc-links`（30 个文件的相对链接全部有效）、
    `pyrefs-exist`（文档与 CI 里每一处一行式 `python -c "import <模块>"` 的模块都真实存在）、
    `scaffold-templates-valid`（脚手架模板渲染 → `ast.parse` → **真 import** → 关键片段齐全）；
  * 新鲜度：`docs-index-fresh`（`docs/README.md` == 重新生成的结果）。
  * `--list / --only / --json / --verbose / --fix / --selfcheck`，退出码 0/1/2。
- **`scripts/verify.py --selfcheck`** —— 沙箱里给**每条**门禁注入一个针对性破坏，
  断言它变红：**14/14 全拦得住**。"永远为绿的门禁等于装饰品"，所以这一步不能省。
  沙箱只拷文本（跳过 assets/剧照/vendor），50MB 仓库缩到 ~2MB。
- **`scripts/docs_index.py` + `docs/README.md`** —— 文档站的第一块：**索引是生成物**
  （26 → 27 篇，按 `P0-`…`P4-` / `4-` / `BQM` / 专题分组，含标题与首段摘要）。
  三条自我约束：不含时间戳/解释器版本、不含行数（否则天天"过期"，人会无视这条门禁）、
  纯标准库且确定性。
- **`.githooks/pre-commit`**（已启用 `git config core.hooksPath .githooks`）——
  只跑 `verify.py`；**找不到 Python 就跳过而不是拦下**；失败时给下一步动作
  （`--fix` / `--verbose` / `--no-verify`）。两条路径用**真实 PortableGit 的 sh** 实测过。
- **`scripts/new_demo.py`** —— 脚手架：生成**开箱能跑**的新 demo / 新测试模块
  （`--register` 自动登记进 `run_all_tests.MODULES`）。
  模板里带着那些用血换来的行：`sys.path` 显式引导块（少它会让**所有** demo 一起
  `ModuleNotFoundError`）、`TITLE/HELP/SHOTS` 与 `setup/update/render` 钩子、
  测试模块的 runner + `ALL_*_TESTS_PASSED` 标记。实测用探针名 `zzprobe` 各生成一次：
  demo 模板 `--smoke 3 → EXIT_OK`、测试模板 **2/2 通过**（验证完即删，不入库）。
  两条实现坑：模板用 `string.Template`（GLSL 花括号会让 `str.format` KeyError）、
  `_register_test` 写盘**前先 `ast.parse`**（不留半个坏文件）。
- **门禁挂进 CI**（`.github/workflows/ci.yml` 新增 `verify.py` + `check_imports.py` 两步）——
  pre-commit 只在装了钩子的那台机器上跑，CI 才是"无论如何都会跑"的那份。
- README 新增「机械门禁」与「脚手架」两节；`docs/分发指南.md` 的发布前检查补上 `verify.py`。

### 门禁抓到的五处（这是它值钱的地方）

| # | 抓到什么 | 性质 |
|---|---------|------|
| 36 | `tests/test_timeline_ui` 没进 README 测试清单 | **真漂移** —— 典型"改了 A 忘了 B"，此前没人会注意到 |
| 37 | 用例数门禁只认 `tests = [...]` 一种形态 ⇒ 5 个用 `def test_*` 计数的旧模块全被记成 SKIP | **判据假设太窄**（"先 grep 真实措辞再写正则"）。修时顺手加了更强的检查：**两种形态同时存在时必须相等** ⇒ 能抓"定义了测试函数却没注册进 runner"（定义了但永远不跑） |
| 38 | `commands-exist` 把 `python -m venv`、`python -m PyInstaller`、`python x.py`（文档里的**模板占位符**）当死命令 | **假阳性**：工具模块要白名单；占位符写成 `python <文件>.py`（`<` 不在路径字符集里，天然被排除） |
| 39 | `.github/workflows/ci.yml` 里 `import _cordis_locate` —— P2-4 改名后**早就坏了** | **真 bug**：迁移脚本只改**行首** `import`，改不到**命令行字符串里**的；CI 只在 GitHub 上跑，本机验收看不见 ⇒ 新写了 `pyrefs-exist` 才暴露 |
| 40 | `docs/P0-1_核心抽离_design_note.md` 里 `from core import contracts` 也已经失效 | 同一个门禁抓到的**第二处** —— 证明这类失效**从来不是孤例** |

> 第 38 条最值得记：**门禁会抓它自己的文档** —— 这不是缺点，说明它真的在扫全仓文本。
> 连**"引用这个模式"的散文**它都抓（写 design note 时原样引用了一次，当场 6 处变红），
> 于是定下全仓文档约定：**引用模式时写占位符**（`python -c "import <模块>"`、
> `python <文件>.py`）。**能被机械校验的字面必须是"真命令"；只想说明形状就用占位符。**
> 第 39/40 条是另一个方向的价值：**门禁不只防"未来会漂"，还会揭"现在就已经错了"** ——
> 它上线时抓到的第一类漂移是意料之中的（README 手改漏行），这两条则是"我根本不知道它坏了"。

### `--selfcheck` 抓过我两次"假绿"（连自检本身都会假绿）

| # | 我的假绿 | 根因 |
|---|---------|------|
| 1 | `scaffold-templates-valid` 的片段断言写成 `'def render'` ⇒ 破坏用例把函数名改成 `render_broken`，**仍然匹配** | 断言太松：**"出现过" ≠ "存在"**。改成带括号的 `'def render(self):'` |
| 2 | 修完之后**破坏用例还是 PASS** | 加载 `new_demo.py` 用 `import`，而 **`sys.modules` 会缓存第一次导入** ⇒ 沙箱里改过的副本**永远不会被重新加载**。改按**路径 + 唯一模块名**（`SourceFileLoader`） |

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python scripts/verify.py` | **14/14 通过** → `== VERIFY_OK ==`（每条都带数字证据，如"7 处断言 == 37 个 demo"） |
| `python scripts/verify.py --selfcheck` | **14/14 拦得住** |
| `python scripts/docs_index.py --check` | 索引最新（27 篇登记） |
| pre-commit（真实 git sh） | 通过 `rc=0` / 失败 `rc=1` + 拦截指引 |
| 脚手架（新 demo / 新测试模块各生成一次） | `--smoke 3 → EXIT_OK`；测试 **2/2** |
| `scripts/run_all_tests.py` | **14/14 模块 / 281 项** |
| `python -m world3d.cli.config_boot all` | **10/10** 棵配置树 |
| `python -m world3d.cli.frame_plan --all-toggles` | **16/16** |
| `scripts/check_imports.py` | world3d/ 下 **117 模块、失败 0**（1 个按设计跳过） |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK (37 demos)` |

> **路线到此全部收口**：`P0 试点转正 ✅ → P1 库化 ✅ → P2 分层归位 ✅ → P3 帧图管线 ✅ →
> P4 收尾 ✅`；并行的 ④ 渲染扩展（CSM / 体积雾 / 景深 / 运动模糊）与 BQM 致敬线（B1~B4）
> 也都已交付。**剩余可做**：新内核 / 新配置树的脚手架模板（要同步的地方更多，等下次真新增时补）、
> 以及发布节点的**待重建清单**（`boxward_60s.mp4` 替换 + `brickward_60s.mp4` 新增
> + 6 个新 demo 的成片）。

## [未发布] — P2-4：命名空间收口（`world3d.*`）—— P2 收尾

引擎化的最后一块地基：**7 个顶层包收进 `world3d`**。
改完之后，"这个仓库是一个引擎项目"在**导入路径层面**才成立 —— 之前它只是"一堆并列的包"。

```text
改前                                 改后
core/ logic/ engine/ presentation/   world3d/
games/ host/ cli/ _cordis_locate.py    ├── core/ logic/ engine/ presentation/
examples/ tests/ scripts/ configs/     ├── games/ host/ cli/ platform/
                                       ├── _cordis_locate.py
                                       └── compat.py   ← 旧路径过渡层
```

### 新增

- **`scripts/migrate_p2_4.py`** —— 迁移工具（保留以便复查"到底改了什么"）。它覆盖**三类载体**：
  * **import 语句**的三种形态（`from core.x import Y` / **`from core import x as y`** / `import core.x`）；
  * **字符串里的模块路径**（`'games.foo.kernel:Bar'`）—— 正则改 import **永远碰不到这类**，
    而 `host/registry.py` 的 `SERVICES` 表、`core/contracts.py` 的契约清单、
    `world3d/_info.py` 的公共面清单全靠它，漏一处就是"配置树挂不起来"；
  * 包内**仓库根推导**补一层 `dirname`（包深了一层）—— 规划点名的迁移坑，P0-3 / P2-1 各踩过一次。
- **`scripts/check_imports.py`** —— **全仓可达性门禁**：把 `world3d/` 下**每个** `.py` 都 import 一遍。
  这是本批唯一能抓"改漏"的东西：**单测只覆盖被它引用到的模块**，
  没被任何测试 import 的模块改坏了单测不会红。实测 **117 个模块 0 失败**。
- **`world3d/compat.py` + `tests/test_compat.py`（6 项）** —— 旧路径过渡层，
  用**元路径别名**而不是桩文件：`install_legacy_aliases()` 之后
  `import engine.csm` 与 `import world3d.engine.csm` 拿到**同一个模块对象**
  （`is` 成立 ⇒ 模块级单例/缓存/`isinstance` 全部一致，桩文件做不到）。
- **`pyproject.toml` 简化**：`packages.find.include` 从 9 个模式缩到 `["world3d*", "cordis*"]`；
  **`py-modules = ["_cordis_locate"]` 整行删掉** —— 那个顶层模块也搬进了 `world3d/`，
  于是 P1 阶段那个"顶层模块必须单独声明"的打包陷阱**从根上消失**。
- README 的目录树按新结构整段重写；`configs/*.yml` 注释、`.github/workflows/ci.yml`、
  各 `cli/*.py` 的用法 docstring 一并同步。

### 两处**有据的偏离**（规划原文 vs 实际做法，理由见 `docs/P2-4_命名空间收口_design_note.md` §2）

| # | 规划原文 | 实际做法 | 理由 |
|---|---------|---------|------|
| 1 | "一次性切 `src/` 并…" | **只收进 `world3d/`，不切 `src/`** | 本项目全部验收命令都是"从仓库根直接跑"：`python -m world3d.cli.config_boot all`、`python examples/xxx.py`、`python -m tests.xxx`。切 `src/` 之后这三条在**干净 clone 下必须先 `pip install`**（或设 PYTHONPATH）才成立 —— 那会断掉"新拉下来就能验"这条前提，而 `src/` 的好处（防误 import 工作树）在这里几乎为零。**收益 < 代价。** |
| 2 | "旧路径留兼容再导出层一版" | **`world3d.compat` 元路径别名** | 桩文件方案要给每个子模块各写一个 `xxx.py`（`from world3d.core.xxx import *`）—— 那是**第二份公共面真相源**，新增/删除模块都要同步，`import core.x.y` 深路径还要逐层铺。别名 finder 40 行、零维护，且**同一性**成立。过渡件，外界迁完整体删除。 |

### 修复（本批三个）

| # | 症状 | 根因 |
|---|------|------|
| 33 | **顶层包别名成功、子模块却是两个模块对象** | 别名 finder 挂在 `sys.meta_path` **末尾** ⇒ `PathFinder` 顺着父包 `__path__` 把 `world3d/host/tree.py` **又加载了一遍**（`host.tree is world3d.host.tree` 为 False；模块级单例/缓存各存一份）。⇒ 改挂**最前**。**只测顶层包的话这个 bug 完全看不出来**，所以判据必须覆盖 3 层深子模块 |
| 34 | 迁移后 `configs/*.yml`、CI、`cli/*.py` 的 docstring 仍写旧命令 | 迁移脚本只覆盖 `.py` 的 import 与 `.md` 的散文，**`.yml` / CI / docstring 用法行是三类独立载体** ⇒ 最后加一道"全仓陈旧引用扫描"，结果为 **0** 才算完 |
| 35 | heredoc 又吃反斜杠（本会话第 4 次） | `<<'PY'` 里写 `'\\'` 会被吞掉 ⇒ `SyntaxError`。⇒ **含反斜杠/嵌套引号的脚本一律落文件再跑**（本批的迁移脚本与门禁脚本都是这么来的） |

> 第 33 条的教训值得单列：**"别名"这种机制的判据必须是"同一性"，不是"能导入"。**
> 能导入只要求名字能解析；同一性才保证"两份状态不会分叉"。

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python scripts/check_imports.py` | **117 个模块 0 失败**（全仓可达） |
| `python -m tests.test_compat` | **6/6** |
| `scripts/run_all_tests.py` | **14/14 模块 / 281 项** / `ALL_TESTS_PASSED` |
| `python -m world3d.cli.config_boot all` | **10/10** 棵配置树（这条专门走 `registry` 的**字符串模块路径**） |
| `python -m world3d.cli.frame_plan --all-toggles` | **16/16** 组合 |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK (37 demos)` |
| `main.py` / `kkrieger_demo.py` / `pyglet_3d_demo.py --smoke` | 三个顶层入口 `EXIT_OK` |
| 全仓陈旧引用扫描 | **0 处**（排除解释性文本） |

> **P2 到此全部收口**（P2-1 platform 抽出 · P2-2 core 越界清出 · P2-3 demos→examples ·
> P2-4 命名空间收口）⇒ 下一步是 **P4**（文档站 / 门禁 / 脚手架）。

## [未发布] — P3-b：帧图驱动渲染（帧图拿到了自己的 consumer）

P3-a 做出了帧图内核（声明 → 编译期校验 → 剔除 → 排序 → 别名），但它当时**没有 consumer** ——
只有门禁与测试在读 `plan.order`。本批补上真正用它渲染的 demo，证明那套东西不是纸面工作。

### 新增

- **`examples/frame_graph.py`**（第 37 个示例）：渲染循环就是
  `for name in self.plan.order: getattr(self, '_pass_' + name)()`。
  * **离屏目标按资源声明创建**（`'screen'` / `(1024, 1024)` / `r32f` / `rgba16f` 都真的被用到）；
  * **每个 pass 绑哪张纹理来自 `plan.reads_of(名字)`** —— 所以关掉一个效果时，
    下游**自动**改读直通后的资源（关景深 ⇒ 运动模糊直接读雾的输出），渲染端一行都不用改；
  * 按 `1`~`4` 现场开关四个效果会**重编译**，HUD 显示 pass 数 / 被剔除的 pass / 别名组数；
  * 四个效果的 GLSL（`csm_glsl(1)` + `volumetric_glsl(fn, 'csm_shadow')` + `dof_glsl` + `mb_glsl`）
    **拼在同一个片段里**运行。
- **`FramePlan.resolved` / `reads_of()` / `writes_of()`** —— 计划现在给出**重定向之后**
  每个 pass 真正读写的资源。这是写这个 demo 时才发现的**必需 API**：少了它，
  `disable()` 的"直通"在渲染端落不了地（渲染器会去绑一张已被剔除的中间纹理 ⇒ 黑屏）。
  **编译期算出来的信息，必须能交给执行端。**
- `tests/test_framegraph.py` 增至 **17 项**（新增 `resolved` 读写随直通更新的守卫）；
  README / examples/README 计数 36 → 37。

### 修复（本轮两个，都是"位置很远的报错"）

| # | 症状 | 根因 |
|---|------|------|
| 31 | `--flag off=fog,dof,motionblur` **只有第一个生效** | 平台层的 `--flag` **按逗号切分**（`--flag a,b` ≡ `--flag a --flag b`）⇒ 到手是 `{'off=fog','dof','motionblur'}` 三个 token，而我只取最后一个 `off=`。现在两种写法都认（`off=fog` 与裸 `fog`），并支持重复写 |
| 32 | 同一个 flag 触发 `AttributeError: 'FrameGraphApp' object has no attribute 'targets'` | `setup()` 解析 flag 时会调 `_free_extra_targets()`，而那时离屏目标还没建 ⇒ 异常**打断了 setup 的循环**、后面的 flag 全被跳过。**报错信息与真实原因（flag 解析）离得很远**。已加守卫 |

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_framegraph` | **17/17** → `ALL_FRAMEGRAPH_TESTS_PASSED` |
| `python -m world3d.cli.frame_plan --all-toggles` | **16 种组合**全部合法 → `== FRAME_PLAN_OK ==` |
| `scripts/run_all_tests.py` | **13/13 模块 / 275 项** / `ALL_TESTS_PASSED` |
| `python examples/frame_graph.py --smoke 5` | `EXIT_OK`（`[framegraph] 重编译 → 8 pass，别名组 3`） |
| `... --flag off=fog,dof,motionblur` | 逐次重编译 **8 → 7 → 6 → 5** pass，剔除列表与别名组数同步变化 |
| `... --shot` | `[shot] OK 2 files`（HUD 上直接读到 `帧图 8 pass [depth→shadow→scene→fog→dof→motionblur→tonemap→present] 别名组 3`） |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（零回归） |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK (37 demos)` |

> **P3 到此收口**（P3-a 内核 + 门禁，P3-b 图驱动渲染）。
> 从"注释里的顺序约定"到"编译期校验 + 门禁会红 + 渲染循环按计划走"，
> 这条链现在**每一步都有证据**：`tests/test_framegraph.py` 17 项管编译期行为、
> `cli/frame_plan` 管 16 种组合的顺序、`examples/frame_graph.py` 管"计划真的驱动了帧"。

## [未发布] — P3-a：帧图（Frame Graph）—— 把"这一帧跑哪些 pass"变成可编译的数据

④ 轨道那四个效果**互相共用资源**（三个都用同一张距离图、阴影图又给雾查），
于是"谁先谁后"不再是可以随手写的：顺序错了会**静默出错**（画面"有点不对"，但不报错、不崩）。
本批把这些约束从注释搬进**数据结构 + 编译期校验**。

### 新增

- **`engine/framegraph.py`**（纯逻辑，不 import GL）：
  * `FrameGraph` / `Pass` / `Resource` —— 声明式描述；
  * `compile()` —— **校验**（读不到生产者 / 有环 / 计划为空）→ **死 pass 剔除**
    （从输出反向遍历）→ **拓扑排序**（同层按声明顺序，保证确定性）→
    **瞬时资源别名**（生命周期不重叠的可共用内存）；
  * `disable()/enable()` —— **运行期开关**：把被关 pass 的输出**直通到它的第一个输入**，
    于是中间纹理不再需要（被别名回收）。重定向链**解析到不动点**；
  * `standard_3d_plan()` —— 标准 3D 帧：`depth → shadow → scene → fog → dof → motionblur →
    tonemap → present`；顺序常量 `SEQUENCE_OF_DEPTH_EFFECTS`。
- **`cli/frame_plan.py`** —— 帧图门禁（与 `cli/config_boot` 同风格）：
  `python -m world3d.cli.frame_plan --all-toggles` 把**16 种效果组合**跑一遍，
  断言每种组合的计划都合法且"雾 → 景深 → 运动模糊"顺序正确，最后打 `== FRAME_PLAN_OK ==`。
  **顺序一旦被改错，验收脚本会红** —— 而不是等画面看起来"有点不对"。
- **`tests/test_framegraph.py`（16 项）**：物理顺序、死 pass 剔除、present 的 side_effect
  （含**反例**）、读不到生产者、外部资源免生产者、环检测、输出必填、四类声明错误、
  直通需要输入、**三连关的不动点解析**（回归守卫）、开关的 pass 数阶梯、enable 恢复、
  别名（含"共活不许别名"的边界）、确定性、plan API。
- `scripts/run_all_tests.py` 注册第 13 个模块；README 补测试与门禁命令。

### 修复 / 实踩

| # | 症状 | 根因 |
|---|------|------|
| 29 | 三个效果**一起**关时报"资源 hdr_fog 没有生产者"；关单个却没事 | 直通重定向只映射了**一层**。链是 `hdr_mb → hdr_dof → hdr_fog → hdr` ⇒ 必须**解析到不动点**。这类"单点可用、组合才炸"的 bug 只有把组合也跑一遍才抓得到（门禁的 `--all-toggles` 正是为此） |
| 30 | 门禁 `--off dof` 报"没有名为 dof_pass 的 pass" | 我把两种关法混用了（建成期不声明 + 又运行期 `disable`）。**纯生产者 pass 只能建图时决定**（它没有上游可直通，内核拒绝是对的），**消费者 pass 才走运行期 disable** |

> 另有四处**测试判据自己写错**（本轮再次出现，值得记）：
> ① 用 `endswith('_pass')` 筛 pass —— `depth_prepass` 结尾是 `_prepass`，直接漏掉；
> ② 把"读 A 写 B"当成"A 与 B 生命周期不重叠"（那个 pass 里两者**共活**，前提不成立）；
> ③ 断言"t3 不出现在任何别名组"，而 t3 **可以**和别的不重叠资源配对（只该否掉 t2↔t3）；
> ④ 输出指向外部资源 ⇒ 计划合法地变空，而我在测试里当成了 bug。
> ⇒ 内核因此补了一条**响亮的报错**："编译后的计划是空的：没有任何 pass 喂到你声明的输出"
> （把"合法但无用"变成"编译期就喊出来"）。

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_framegraph` | **16/16** → `ALL_FRAMEGRAPH_TESTS_PASSED` |
| `python -m world3d.cli.frame_plan --all-toggles` | **16 种组合**全部合法、顺序正确 → `== FRAME_PLAN_OK ==` |
| `scripts/run_all_tests.py` | **13/13 模块 / 274 项** / `ALL_TESTS_PASSED`（上一批 258 项） |
| 全开时的计划 | 8 pass；别名组 3 组（`distance⊕ldr` · `shadow⊕hdr_dof` · `hdr⊕hdr_mb`） |
| 关效果阶梯 | 关 0/1/2/3 个 ⇒ pass 数 **8 / 7 / 6 / 5**，别名组 3 / 2 / 2 / 1 |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（零回归） |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK (36 demos)` |

> **本批是 P3-a**（内核 + 门禁 + 测试）。**P3-b = 图驱动渲染的 demo**
> （按 `plan.order` 逐 pass 派发、开关效果时现场重编译、把剔除与别名显示在 HUD 上）
> 留下一步 —— 见 `docs/P3-a_帧图_design_note.md` §5。

## [未发布] — ④-4：运动模糊 —— 相机重投影（④ 轨道收口）

屏幕空间的"整屏方向模糊"（拿一个全局向量去采样）看起来像蒙了层纱：**它让所有像素糊得
一样多**。真实的运动模糊里**近处的东西扫过的像素多得多** —— 所以要每像素从自己的深度
反推世界坐标、再用**上一帧**的 view-projection 投回去。这样运动矢量天然带深度，
而且免费得到三条只有带深度才成立的律：

| 相机状态 | 运动矢量应当 | 本批实测 |
|---------|-------------|---------|
| **不动** | **恒为 0**（不需要额外的"静止检测"） | 9 位置 × 5 深度，最大 **2e-15** |
| **纯平移** | ``\|mv\| ∝ 1/z``（近处扫得远、远处几乎不动） | ``\|mv\|·z`` 恒为 **0.301571**（5 个深度相对差 < 1e-6） |
| **纯旋转** | **与深度无关**（远处的山也糊） | 5m~1e7m 的运动矢量**逐位相同**（< 1e-9） |

### 新增

- **`engine/motionblur.py`**（纯数学 + 可注入 GLSL，全部可 headless 断言）：
  * `reconstruct_world` —— 屏幕 uv + 线性距离 → 世界坐标（与体积雾的 `_world` 同式，
    一张距离图三处共用：雾 / 景深 / 运动模糊）；
  * `reproject` / `motion_vector` —— 投到上一帧、取运动矢量（含越界标记）；
  * `shutter_weights` —— 快门时间内的采样权重（`box` 等权 / `tent` 中心更重）；
  * `mb_glsl` —— 沿**每像素自己的**运动矢量加权累积、长度上限夹取、
    并按深度剔除"前景拖影污染"。
- **`examples/motion_blur.py`**（第 36 个示例）：`1` 平移 / `2` 原地转 / `3` 推近 /
  `4` 静止 四种相机运动可直接对比（**平移只有近处糊、原地转整幅一起糊、静止时模糊自动消失**）；
  `` ` `` 快门比例 · `N` 采样数 · `V` 直接看运动矢量图。地面加了棋盘
  （拖影在细纹理上最显眼）。
- **`tests/test_motionblur.py`（9 项）**：三条物理律 + 重建往返一致
  （`|重建点−相机|` 恰为 dist、投回去恰为同一 uv，误差 < 2e-15）+ 越界标记 +
  快门权重 + GLSL 结构 + **三模块共存编译**。
- `scripts/run_all_tests.py` 注册第 12 个模块；README / examples/README 计数 35 → 36。

### 修复（本轮两个）

| # | 症状 | 根因 |
|---|------|------|
| 27 | **静止相机竟有运动矢量、平移反而算出 0** | 反投出来的是**世界空间近平面点**，射线方向必须 `normalize(该点 − 相机位置)`；我第一版直接对它归一化（等于把相机当成原点）。这条由"静止相机运动矢量恒为 0"这条不变量抓出来 —— 换任何别的判据都不一定看得见 |
| 28 | "长度上限"形同虚设 | 像素长度写成 `length(mv)/height*1000`，**量纲就是错的**。正解 `length(mv * 分辨率)`。（这个错不会报错、也不会明显崩，只是夹取永远不生效） |

> 另有一处**测试自己配错**：构造"纯平移"时我让两台相机共用一个固定 target，
> 那其实是**平移 + 微转动**，于是"运动矢量与深度无关"被误判为不成立。
> 正确做法是 `target = position + 固定前向`。**构造判据的场景本身也要满足前提** ——
> 这是本会话第三次栽在"判据的前提"上。

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_motionblur` | **9/9** → `ALL_MOTIONBLUR_TESTS_PASSED` |
| `scripts/run_all_tests.py` | **12/12 模块 / 258 项** / `ALL_TESTS_PASSED`（上一批 249 项） |
| `python examples/motion_blur.py --smoke 4` | `EXIT_OK` |
| `python examples/motion_blur.py --shot` | `[shot] OK 2 files`（两张 md5 不同） |
| 模糊的客观证据（画面水平梯度均值） | 平移中 **0.409** vs 静止 **0.473**（拖影确实压平了边缘） |
| 三模块共存 | `mb_glsl + csm_glsl + dof_glsl` 拼在一个片段里**编译通过**，21 个 uniform 全在位 |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（零回归） |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK (36 demos)` |

> **④ 轨道到此四项全部交付**（CSM / 体积雾 / 景深 / 运动模糊）。
> 四批的共同做法是：**先把数学抽成纯函数并写成"能被打穿"的判据，再写渲染** ——
> 于是 `engine/` 里躺着 4 个可 headless 断言的模块（20+12+12+9 = 53 项），
> 而 demo 只负责"把矩阵与纹理传下去"。
> 三者共用同一张**线性距离**图，也已在测试里验证能**拼进同一个片段**
> （CSM + 景深 + 运动模糊 = 21 个 uniform）—— 这正是 **P3 帧图管线**要收拢的东西。

## [未发布] — ④-3：景深（DoF）—— 弥散圆 / 超焦距 / 散景

景深不是「把背景高斯模糊一下」。真实相机是**每一点按弥散圆大小摊成一个圆盘**，
而弥散圆的大小由**光圈、焦距、对焦距离**决定 —— 于是"前景糊得快、背景糊得慢"这种
不对称是**算出来的**，不是调出来的。这一批把整条光学链做进了引擎层，
好处是它全是 19 世纪的公式：**可以用摄影常识当判据，而且容差能收到 1e-9**。

### 新增

- **`engine/dof.py`**（纯数学 + 可注入 GLSL，全部可 headless 断言）：
  * `circle_of_confusion` —— 带符号的弥散圆（前负后正、合焦面恰为 0）；
  * `coc_pixels` —— 折成像素（工程上"超过 1 像素才看得出虚化"）；
  * `hyperfocal` / `dof_limits` —— 超焦距与景深范围（`H = f²/(N·c)+f`）；
  * `bokeh_disk` —— 散景采样盘（黄金角螺旋、**面积均匀**、可切正多边形叶片）；
  * `dof_glsl` —— gather 式虚化：采样盘**烘进着色器常量**（不用随机数 ⇒ 静止画面
    不"沙沙响"、剧照可复现），并按"采样点自己的圆盘能否够到当前像素"剔除
    （否则前景会糊到背景上，边缘留一圈晕）。
- **`examples/dof_focus.py`**（第 35 个示例）：三趟渲染（深度 → 场景 → 合成）。
  `[` `]` 对焦距离 · `,` `.` 光圈 · `B` 散景叶片（圆/5/6/8）· `V` 直接看弥散圆 ·
  `A` 自动扫焦（24s 循环，3m ⇄ 90m，适合出成片）。HUD 实时报 6 个距离上的 CoC（像素）。
- **`tests/test_dof.py`（12 项）**，头号两条是**光学恒等式**：
  ① `focus = H` ⇒ `near` **恰为** `H/2`、`far` 为 ∞；
  ② 在 `near` / `far` 处算出的 CoC **恰好等于**容限 `c`（容差 1e-9）。
  另含：CoC 渐近线（`z→∞` 时趋于 `A·f/(z_f−f)`，且偏差严格遵从 `z_f/z` 的 1/z 律）、
  CoC 与光圈线性、散景盘平均半径 2/3（面积均匀，不是均匀取极角的 1/2）、
  多边形夹取，以及**真驱动编译 + 与 CSM 组合**。
- `scripts/run_all_tests.py` 注册第 11 个模块；README / examples/README 计数 34 → 35。

### 修复（本轮踩到五个，全在"数学对、判据错"这一类）

| # | 症状 | 根因 |
|---|------|------|
| 22 | 测试把 `z=2` 判成"背景" | 我随手写了 `focus=10mm + focal=50mm` —— **合焦面在镜头内部**这种物理上不存在的配置。公式照样算出一个数、符号却是反的 ⇒ 内核补了显式守卫 `focus <= focal → ValueError`（**数值不报错不等于配置合法**） |
| 23 | `focus=H` 时 `near` 比 `H/2` 差 0.08%，端点 CoC 恒等式只到 0.17% | `dof_limits` 的分母漏了 `2f`（写成 `H + (s−f)`，标准式是 `H + s − 2f`）。改成标准式后**两边都精确成立**，测试容差随即从"差不多"收紧到 1e-9 并立刻暴露出来 |
| 24 | 散景 3 叶片被判"超出内切圆 0.5" | **测试**在算多边形法线时多加了一个 `π/blades` 的偏移，于是两套多边形差半个扇区 —— 测试把**对的实现**判成了错。法线角度必须与实现逐字一致 |
| 25 | 一条没带消息的断言失败 | `coc_pixels` 与 `circle_of_confusion` 一样**保留符号**（前景为负），而测试拿带符号的值去比正数。现在断言里显式带 `abs()`，并额外断言"符号不能被悄悄丢掉" |
| 26 | 渐近线相对差 3.0e-6 超过我定的 1e-6 | 那不是 bug，是**真实的 1/z 收敛律**（`z_f/z = 3000/1e9`）。把 z 提到 1e12 并把阈值收到 1e-8，同时**断言偏差严格遵从 `z_f/z`** —— 比写死阈值更能排除"凑巧接近" |

> 这一批的五个坑有四个是**判据本身写错**（而不是实现错）。教训：
> **判据里的每一个数字都要有物理/数学出处**（单位自洽、方向、符号、量级），
> 否则"测试红了"和"实现错了"会被混为一谈 —— 本轮就出现了两次"测试把对的实现判错"。

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_dof` | **12/12** → `ALL_DOF_TESTS_PASSED`（含真驱动编译 + CSM 组合） |
| `scripts/run_all_tests.py` | **11/11 模块 / 249 项** / `ALL_TESTS_PASSED`（上一批 237 项） |
| `python examples/dof_focus.py --smoke 4` | `EXIT_OK` |
| `python examples/dof_focus.py --shot` | `[shot] OK 2 files`（两张 md5 不同） |
| CoC 实测（对焦 8m / f2.8 / 85mm） | 1m **−85.6px** · 3m −20.4 · 8m **+0.0** · 20m +7.3 · 60m +10.6 · 200m **+11.7**（远侧**饱和**，近侧继续涨 ⇒ 摄影上的不对称） |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（零回归） |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK (35 demos)` |

## [未发布] — ④-2：体积雾与光轴（god rays）

「雾」最容易写成"沿射线采几步、每步乘 exp(-ρ·dt）" —— 能跑，但有两个硬问题：
**高度雾的密度随高度指数衰减时，逐步矩形求和会出层状条纹、而且改步数会让整幅雾变浓变淡**；
以及**各向同性散射看不见光柱**（雾的强前向散射才是"太阳在柱子后面出现光柱"的成因）。
这一批把这两件事都做对，并且把"对"做成了**可以在屏幕上并排看出来的对照**。

### 新增

- **`engine/volumetrics.py`**（纯数学 + 可注入 GLSL，全部可 headless 断言）：
  * `height_fog_segment` —— 高度雾**闭式积分**（`∫ρ·e^(−k(y−base))dt`），与步长无关；
  * `height_fog_column`  —— **数值参考实现**，只用来给闭式当对照（测试里两者差 < 1e-9）；
  * `henyey_greenstein`  —— HG 相函数（已除 4π 归一化，球面积分 = 1）；
  * `step_weights` / `dither_offset` —— 步长分布（linear/exp）与交错梯度噪声抖动；
  * `volumetric_glsl`    —— 沿射线推进 + 每步查阴影图求单次散射 + 同一个闭式积分；
    **`u_fog_analytic` 开关**让"闭式 vs 逐步矩形"可以并排对照。
- **`examples/volumetric_fog.py`**（第 34 个示例）：柱廊场景，四趟渲染
  （深度 → 阴影 → 场景 → 合成）。`F` 雾开关 · `S` 光轴开关 · `A` 闭式⇄逐步矩形 ·
  `↑/↓` 密度 · `G` 相函数 · `PGUP/PGDN` 步数。**阴影走 `engine/csm` 的单级**，
  于是"光轴"= 每步问一次"这点被柱子挡住没" —— 两个模块被证明可以拼在一个片段里。
- **`tests/test_volumetrics.py`（12 项）**，其中 4 项是硬不变量 / 回归守卫：
  ① 闭式 vs 4096 段数值积分（5 种形状，相对差 < 1e-9）；
  ② **可加性**（拆 2/7/64 段之和 == 整段），并断言"逐步矩形"在同一拆分下**明显漂移**
     （≈ 4%，正是条纹与整体亮度漂移的来源）；
  ③ HG 的**球面积分 = 1**（数值 + 原函数 `2/(1−g²)` 两路验证）；
  ④ GLSL **只声明一个采样器且必须真采样**（本轮实踩，见下）+ **阴影因子必须取反**。
- `scripts/run_all_tests.py` 注册第 10 个模块；README / examples/README 计数 33 → 34。

### 修复（本轮踩到四个）

| # | 症状 | 根因 |
|---|------|------|
| 18 | 画面**上下各出现一份一模一样的内容**（HUD 正常） | 全屏大三角的 `uv` 我直接当 NDC 用了（应为 `ndc*0.5+0.5`）⇒ 屏幕上的 uv 范围是 [−1,1]，采样 `u_scene` 时四周平铺/镜像。很容易误判成"场景画了两遍" |
| 19 | 光轴**完全看不见**，画面只是"雾很平" | `csm_shadow` 的约定是 **1 = 在阴影里**，我在雾里当成"照度"直接用 ⇒ 光轴画反（被挡住的空气反而发亮）。实测：光轴开关切换只差 **1.5/255**，符号修好后是 **9.9/255** |
| 20 | `prog['u_csm_split'] = [0.5]` 抛 `TypeError: must be real number` | **单元素**数组 uniform 在 pyglet 里退化成标量（GL 报 size=1 ⇒ 走标量 setter）—— 与 `mat4[]` 那条坑同源（pyglet 对"数组尺寸"的边界处理） |
| 21 | `ShaderException: A Uniform with the name 'u_fog_shadow' was not found` | 声明了一个"光轴委托给 `shadow_fn`"时**根本不会采样**的采样器 ⇒ 被驱动优化掉 ⇒ pyglet 赋值即崩。**改成根本不声明**（现在只声明 `u_fog_depth`，并有一个 `_scene_dist` 真的采样它） |

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_volumetrics` | **12/12** → `ALL_VOLUMETRICS_TESTS_PASSED`（含真驱动编译 + CSM 组合） |
| `scripts/run_all_tests.py` | **10/10 模块 / 237 项** / `ALL_TESTS_PASSED`（上一批 225 项） |
| `python examples/volumetric_fog.py --smoke 4` | `EXIT_OK` |
| `python examples/volumetric_fog.py --shot` | `[shot] OK 2 files` |
| 光轴贡献（像素均值，画面中央走廊） | **有光轴 88.31 / 只雾 78.45 / 无雾 77.11** |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（零回归） |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK (34 demos)` |

## [未发布] — ④-1：级联阴影（CSM）—— 把一张阴影图切成 N 级

「单张阴影图精度固定」这件事的正面解法：按视距分区，**第 0 级只罩最近一段**
（正交盒小 ⇒ 纹素细 ⇒ 近处锐），往后逐级变大，远处也还有影子。
单张要么近处糊成锯齿（半径给大），要么远处整片没阴影（半径给小）——CSM 两个都要。

### 新增

- **`engine/csm.py`**（纯数学 + 可注入 GLSL，全部可 headless 断言）：
  * `split_scheme`   —— PSSM 线性/对数混合分割（λ=0 等分、λ=1 等比，端点精确）；
  * `cascade_corners`—— 一段视锥的 8 个世界角点（不依赖 GL，只用视图矩阵求逆）；
  * `light_ortho_box`—— 8 角点 → **紧贴**它们的正交光盒（正方盒 + 深度向两侧撑 `z_extra`）；
  * `texel_snap`     —— 把光空间平移吸附到**纹素栅格**（消抖动；这是最易漏的一步，静帧看不出来）；
  * `select_cascade` / `csm_matrices` / `csm_uniforms` / `csm_glsl`。
- **`examples/csm_shadow.py`**（第 33 个示例）：柱林 + 程序化棋盘地面；`C` 切 1~4 级、
  `V` **按级染色**（青/紫/橙/绿 —— 级联边界一眼可见）、`P` PCF 半径、`S` 阴影开关；
  左上是某一级的深度图小窗（render-to-texture 自证）。剧照默认开染色（静帧不染色看不出机制）。
- **`tests/test_csm.py`（20 项）**，其中 3 项是硬不变量 / 回归守卫：
  ① 8 个视锥角点必须正好落在 NDC 立方体的角上（fov/near/far/朝 -z 任一处写错都会炸）；
  ② 纹素吸附后世界原点必须**正好**落在纹素栅格上（残差 0）且位移 < 1 纹素；
  ③ 生成的 GLSL **不许出现非常量下标索引 `sampler2D` 数组**（GL 3.3 不支持）。
- `scripts/run_all_tests.py` 注册第 9 个模块（`tests.test_csm`）。

### 修复（本轮踩到的四个，全是"画面看起来正常、其实机制没生效"）

| # | 症状 | 根因 |
|---|------|------|
| 14 | 改机位**完全没反应**；地面整片消失 | 从未设置 `window.view` —— 平台层只在 resize 时设 `projection`，`view` 一直是**单位矩阵** ⇒ 相机形同不存在，而地面正好落在相机高度上被看成零厚度 |
| 15 | 完全没有阴影，其余一切正常 | `glActiveTexture(GL_TEXTURE0+i); tex.bind()` —— pyglet 的 `Texture.bind()` **默认绑到 0 号单元**，于是 N 张阴影图全挤在 0 号上，1~3 号采到未绑定单元。正解：`tex.bind(i)` |
| 16 | `prog['u_csm_vp'] = [64 个 float]` 直接 AssertionError | pyglet 2.1.16 对 `uniform mat4 u_vp[4]` 的 `_c_array` 只按 **4** 个 float 分配（把 GL 报的"数组长度 4"当成"分量数"）。改成**每级一个独立 `mat4` uniform**（选级本来就是展开的，正好一致） |
| 17 | 深度图小窗一片黑，以为 render-to-texture 没跑 | 小窗显示的是**第 0 级**，而相机离场景 195m ⇒ 0~60m 那段本就是空空间，那张图**本来就该全远（全黑）**。改显示中间那一级 |

> 另有两处 GLSL 层面的硬约束写进了代码注释（不是文档）：
> **`uniform block` 必须在每个用到它的着色器阶段各声明一遍**（只在 VS 声明、FS 里用会
> `ERROR: 'window' : undeclared identifier`）；
> 而**选级必须是 if/else 展开链**（GL 3.3 不允许动态下标索引 `sampler2D` 数组）。

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_csm` | **20/20** → `ALL_CSM_TESTS_PASSED`（含真驱动编译 + uniform 上传） |
| `scripts/run_all_tests.py` | **9/9 模块 / 225 项** / `ALL_TESTS_PASSED`（上一批 205 项） |
| `python examples/csm_shadow.py --smoke 3` | `EXIT_OK` |
| `python examples/csm_shadow.py --shot` | `[shot] OK 2 files`（两张分别展示不同光向 + 级联染色边界） |
| 级联实测数据 | 3 级 → 半径 54.6 / 140.4 / 593.7，纹素 **0.022 / 0.130 / 0.548 世界单位**（近处比最远级细 25 倍） |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（零回归） |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK (33 demos)` |

## [未发布] — 《砖境 / Brickward》B4：成片（已录、**未挂**）

BQM 致敬线的收尾。等距视角与程序化 SFX 其实在 B3 就顺手做完了，B4 只剩**录制**
与**攒批**两件事 —— 而"攒批"是硬约束：Gitee 的 release 附件**只能追加、不能单独替换**，
所以要替换 `boxward_60s.mp4`（视角改造后旧片已过时）就必然要删整个 release 重传 362MB。

### 新增

- **`recordings/brickward_60s.mp4`**（60.00s / 1800 帧 / 1280×720 / 0.7MB / h264@30fps）：
  求解器 auto 连闯 7 关（直推教学 → 钥匙金门 → 拉杆切门 → 炸药开路 → 火球烧箱 →
  滚石垫路 → 引怪入瓮）。
- **`record_all.py` 新条目 `brickward_60s`**，`flags='auto,pace=0.45'`；
  demo 新增 `--flag pace=<秒>` 调 auto 回放步长（默认 0.30s 是给剧照/验收用的，
  录成片要放慢到能看清机关）。
- `docs/分发指南.md` §3.0 的**待重建清单**更新：`boxward_60s.mp4`（替换）+ 
  `brickward_60s.mp4`（新增）—— 后者本可直接追加，凑一趟是因为前者**必须重建**。

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `scripts/record_all.py --only brickward` | `[ok] brickward_60s: 1800 帧 / 60s / 1280x720 / 0.7MB` → `ALL_RECORDED (1 files)` |
| `ffmpeg -i` | `Duration: 00:01:00.00` / `1280x720` / `h264 yuv420p 30fps`（**无 ffprobe，用 ffmpeg 本身读**） |
| `ffmpeg -f null -` 全片解码 | 零错误（不是"能读头但中间是坏帧"） |
| 抽帧 4 张（t=4/20/40/55s） | md5 两两不同；肉眼核对：t=20s 是「拉杆切门」、t=40s 是「滚石垫路」（状态行与棋盘一致） |
| `python examples/brickward.py --smoke 2 --flag auto,pace=0.45` | `EXIT_OK` |

> **未做**：挂到 Gitee release。按 §3.0 攒批铁律，等发布节点与 `boxward_60s.mp4`
> 的替换一起处理。`recordings/` 在 `.gitignore` 里，成片不入库。

## [未发布] — 《砖境 / Brickward》B3：谜题编辑器 + 可玩 demo

B1/B2 把内核立住了（11 类元素、连接绑定、BFS 求解器、13/13 可解），但**只有 headless
断言，没人能真的玩**。B3 补两件：**关卡 IO**（编辑器/CLI/内核同一个 schema）与
**可玩 + 可编辑的 demo**。至此这条线才算"有产品形态"。

### 新增

- **关卡 IO（`games/brickward/kernel.py`）**：`level_to_json` / `level_from_json` /
  `LEVEL_JSON_KEYS`。schema 就是内核吃的那个 dict（`name/h/w/rows/links/par`）。
  * 导出侧拒绝**非矩形** `rows` —— `parse_level` 会用 `.` 补齐，那是"静默改关卡"；
  * 导入侧把坐标**列表还原成元组**，并且导入即校验（不合法抛 `ValueError`）。
- **编辑器纯函数（同文件）**：`level_set_cell` / `level_add_link` /
  `level_clear_links` / `level_blank` / `prune_links`。
  **规则全在内核**、全部可 headless 测 —— demo 只负责把 `ValueError` 变成屏幕提示。
- **`examples/brickward.py`**（交互 demo，32 个示例之一）：
  * 渲染：墙走 `world3d.engine.greedy_mesh.layer_mesh` 一次建网（与 boxward 同一套地基），
    其余元素用共享小网格（cube / sphere / quad / 自建 pyramid）逐个 batch；
    **正交等距视角**（偏航 +45°，与 boxward 同一套看的），`Q/E` 切 90° 档、`P` 循环俯角；
  * 游玩：WASD/方向键走·推·点火，`Z` 重开、`N` 下一关、`R` 种子关；`--flag auto`
    = **求解器回放**（与 `config_boot brickward` 的 headless 验收同源）；
  * **编辑器**（`M`）：左键摆当前道具、右键擦成地板、`[`/`]`/滚轮换道具（15 格道具栏，
    HUD 高亮当前项 + 光标处道具预览）、`C` **连接模式**（先点开关、再点门）、
    `T` 换连接模式（open/toggle/close）、`SHIFT+C` 清空连接、`V` 校验+试解、
    `E` 导出 JSON 到 `levels/`、`I` 载入 `levels/*.json`、`B` 新建空白关；
  * 表现：程序化 SFX（走/推/点火/滚动/开锁/爆炸/失败/胜利）+ 通关/失败叠层 +
    **引信越短闪得越快**的炸弹 + 本步爆炸火光 + 编辑模式的连接虚线示意。
- **配置树**：`cordis.brickward.yml` 增加 `render`（demo 要用 `ctx.render` 记账），
  `WANT_BRICKWARD = ('brickward', 'render')`；`config_boot` 对 brickward 传
  `require_gl=False`（内核从不取 GL 句柄，否则那套"等 `live_count() > 0`"永远超时）。
- **9 项新单测**（`tests/test_brickward.py` 56 → **65 项**），其中 2 项是回归守卫。
- 剧照 `docs/brickward_a.png` / `b.png`（auto 回放的两个不同关卡中段）；
  `README.md` / `examples/README.md` 同步（31 → 32 个示例）。

### 修复 / 决策

| # | 内容 | 说明 |
|---|------|------|
| 11 | **导入必须把坐标列表还原成元组** | `validate_level` 用集合成员判定（`lk['from'] in (buttons \| levers)`），而 JSON 读回来的 `[1, 4] != (1, 4)` ⇒ 不还原的话**每一关都被判"连接源不是按钮/拉杆"**，带连接的关卡一个都读不进来。守护：`test_level_from_json_restores_tuples_regression` |
| 12 | **摆放不能做完整性校验** | 第一版 `level_set_cell` 末尾直接 `validate_level` ⇒ 空白板上摆第一格时"必然既没有 P 也没有 E" ⇒ **一步都摆不下去**，编辑器等于废掉。改成"摆放只拦结构性错误（越界/边框锁死/未知元素/唯一性），完整性是试解与导出的门槛"。守护：`test_editor_blank_board_is_buildable_step_by_step` |
| 13 | **剧照两张逐像素一样** | `--shot` 靠 auto 回放取两个时刻，而 auto 的"计划"只在换关路径里算 —— **不给任何 flag 时一次换关都不会发生**，计划恒为空、一步不动。这不是剧照机制坏了，是计划没算。守护：**两张剧照的 md5 必须不同**（渲染本身有像素级噪声，所以不引具体 hash，只引"两张不同"这个事实） |

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_brickward` | **65/65** → `ALL_BRICKWARD_TESTS_PASSED` |
| `scripts/run_all_tests.py` | 8/8 模块 / **205 项** / `ALL_TESTS_PASSED`（上一批 196 项） |
| `python -m world3d.cli.config_boot brickward` | 7 手工关 + 6 种子 = **13/13** 可解且回放到胜 → `BRICKWARD_OK` |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（零回归） |
| `python examples/brickward.py --smoke 3` | `EXIT_OK` |
| `python examples/brickward.py --shot` | `[shot] OK 2 files`（**两张 md5 不同** —— 同一张图重复输出会被这条抓住） |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK (32 demos)` |

## [未发布] — 《砖境 / Brickward》B2b：滚石与史莱姆

机关内核的**第三个扩展包**，也是 B2 的最后一块。B2a 加的是"会自己炸"的元件，
B2b 加的是"**会自己滚 / 会自己走**"的元件 —— 它们把"世界的一步"真正变成一个
**有自己行为的东西**，而不只是玩家动作的副作用。

### 新增

- **滚石 `r`**：推动 = 朝该方向**一直滚到底**（不可停）。沿途**压死史莱姆、压灭火球、
  把尖刺压失效**，且**都不减速**。被墙 / 箱子 / 炸弹 / 另一块滚石 / 关着的门挡住，
  开着的门不挡。
  > **滚石压不到玩家 —— 这条不需要判定，是可以证明的**：它只朝"推它的人的反方向"滚，
  > 推的人一定在后方，而一次滚动是一条不走回头路的直线 ⇒ 玩家不可能出现在路径前方。
- **史莱姆 `s`**：每 `SLIME_PERIOD = 2` 步行动一次，朝玩家**贪心**挪一格（先走偏离大的
  那条轴，被挡就换轴，都挡则不动）。纯贪心、无随机 ⇒ 整局依旧确定。
  * 玩家走进它的格 → 玩家死（它不是"挡路"，是"送死"）；
  * 它走进玩家的格 → 玩家死；
  * 它自己踩尖刺 → 死（**尖刺仍在**，不是同归于尽）；
  * 它踩到炸弹 → 炸弹引爆、同归于尽（"用炸弹引怪"是正经解法）；
  * 被爆炸 / 火球 / 滚石 → 死。
- **世界时钟 `tick`**：指纹里放 **`tick % SLIME_PERIOD` 相位**而不是绝对值。
- **两个手工关**：
  - 「**滚石垫路**」：滚石挡在唯一通路上，推一下它一路滚过去，**顺手把整条尖刺走廊
    压失效**（5 个），玩家随后走过去才安全 —— 12 步；
  - 「**引怪入瓮**」：史莱姆堵住唯一下行口（1 格宽走廊里"走过去"和"等它过来"都是送死），
    只能推滚石把它压死 —— 13 步。
- **14 项新单测**（`tests/test_brickward.py` 42 → **56 项**）。

### 修复 / 决策

| # | 内容 | 说明 |
|---|------|------|
| 9 | `tick` **只进相位、不进绝对值** | 史莱姆的行动只取决于"这一步该不该动"。放绝对值 = 把同一局面拆成 `PERIOD` 份白烧内存；完全不放 = 行动时刻算错。指纹里是 `tick % SLIME_PERIOD` |
| 10 | **机制在册，但随包关卡从没触发过** | 第一版「引怪入瓮」把滚石放在玩家手边，第 2 步就把史莱姆压死了 ⇒ **史莱姆 AI 一次都没跑过**。关卡能通关、单测全绿，机制却等于没上线。改成"滚石离玩家 2 格、史莱姆堵住唯一下行口"，玩家走 3 步才够得着石头，这段时间史莱姆已经挪了一格 |

> 第 10 条是这一批最值得记的**验收**教训：**"能通关" ≠ "机制被驱动过"**。
> 前者求解器一跑就知道，后者得逐元素点名检查。
> 同类的机械门禁是 `test_elements_table_covers_art`（表里每个元素都必须在某关出现过），
> B2b 让它多了一层"要真的动起来"。

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_brickward` | **56/56** → `ALL_BRICKWARD_TESTS_PASSED` |
| `scripts/run_all_tests.py` | 8/8 模块 / **196 项** / `ALL_TESTS_PASSED`（上一批 182 项） |
| `python -m world3d.cli.config_boot brickward` | 7 手工关 + 6 种子 = **13/13** 可解且回放到胜 → `BRICKWARD_OK` |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（零回归） |

## [未发布] — 《砖境 / Brickward》B2a：炸弹与火球

机关内核的**第二个扩展包**。B1 已经把确定性模拟 + 连接绑定 + BFS 求解器立住，
B2a 加的是"**会自己动、会自己炸**"的元件 —— 它们把"一步"从"玩家的一步"
扩展成"玩家的一步 + 世界的一步"，也是最容易写出静默 bug 的一类。

### 新增

- **炸弹 `b`**（`games/brickward/kernel.py`）：
  - 可推；**推动即点引信**（`FUSE = 2`），世界推进里每步减 1，归零在该格爆炸；
    推着它连续走是合法技巧（每推一次重置引信）；
  - 爆炸形状 `BLAST_SHAPE` = **十字 1 格**（自身 + 上下左右），不是 3×3；
  - 爆炸**摧毁**：箱子、炸弹（**连锁**，队列展开）、火球（扑灭）；
    **不影响**：墙、门、金门、尖刺、钥匙、按钮、拉杆、出口；玩家在波及格内 → 死；
  - `blasts` 记录**本步**的波及格（含不可摧毁物）供渲染画火光，属瞬态，不进状态指纹。
- **火球 `f`**：
  - 可推；**推动即点燃**并朝被推方向滚，此后每步滚一格（本步先不滚，
    否则会"追着玩家走"）；
  - 撞墙 / 关着的门 / 未开金门 → **熄灭**；撞炸弹 → 引爆它并熄灭；
    撞箱子 → 烧毁箱子并熄灭；撞另一个火球 → 双双熄灭；撞玩家 → 玩家死；
  - **未被推过的火球静止不动**（方向为 `None`）。
- **两个手工教学关**：
  - 「**炸药开路**」：出口区的 1 格宽竖井被箱子堵死、箱子上面就是出口（推上去 = 自己堵死出口），
    **必须**用炸弹炸掉它 —— 9 步；
  - 「**火球烧箱**」：推火球一下就开始滚，烧掉挡路的箱子后熄灭 —— 10 步。
- **12 项新单测**（`tests/test_brickward.py` 30 → **42 项**），其中 2 项是回归守卫。

### 修复

| # | 症状 | 根因 |
|---|------|------|
| 7 | 炸弹搬走后**原格凭空爆炸**，把已走开的玩家炸死，整关被 BFS 判"不可解" | 引信写在 `fuses[格子]` 上，`_push` 只往新格写、忘 `pop` 旧格 —— **引信挂错了主体**（它是炸弹的属性，不是格子属性） |
| 8 | 静止火球一装载就"滚" → `KeyError: None`，整个求解器炸掉 | `_advance_world` 对所有火球都调 `_roll_fireball`，而"没被推过"的火球方向是 `None`，`DIRS[None]` 直接炸 |

顺带在重构里堵掉一处**同源缺陷**：`_flush_switches`（触发集对账）一步里要跑两次
（玩家动作后 + 世界推进后），而拉杆翻转原先嵌在"结算"里 ⇒ 站在拉杆上会被翻两次
（净效果为 0）、撞墙不动更会反复翻。现在拉杆翻转独立成 `_step_on_lever()`，
**只在真的移动了的那一步**调用，`_flush_switches` 因此可以安全地跑任意多次。

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_brickward` | **42/42** → `ALL_BRICKWARD_TESTS_PASSED` |
| `scripts/run_all_tests.py` | 8/8 模块 / **182 项** / `ALL_TESTS_PASSED`（上一批 170 项） |
| `python -m world3d.cli.config_boot brickward` | 5 手工关 + 6 种子 = **11/11** 可解且回放到胜 → `BRICKWARD_OK` |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（零回归） |

> 数值是**实测定**的：`FUSE=2` + 十字 1 格。1 步等于自杀，3 步会让"1 格宽走廊"
> 失去设计空间，3×3 在 1 格宽走廊里必然连推炸弹的玩家一起炸。
> 第一版「炸药开路」把炸弹放在侧边走廊，要"右推两下再绕到下方上推"，中途必然多花 2 步、
> 引信正好烧完、玩家被炸死 —— BFS 直接判"不可解"。**数值与关卡互相约束，
> 必须先定数值 → 再画关 → 用求解器证明可解。**

## [未发布] — 《砖境 / Brickward》B1：机关内核 + 连接绑定 + 求解器

BQM（《砖块迷宫建造者》）**机制致敬**的第二阶段落地。合规边界见
`docs/BQM机制致敬_复刻可行性.md` §2 —— 名称/美术/音效/关卡/联网经济一律自创或不做，
只吸收玩法机制（方块地牢 + 一格一步 + 机关组合 + 编辑器）。

### 新增

- **`games/brickward/kernel.py`**（纯逻辑，`inject = []`，零 GL、零外部依赖）：
  - **元素表 11 类**：`#` 墙 / `.` 地板 / `P` 玩家 / `C` 箱子 / `o` 按钮 / `L` 拉杆 /
    `D` 门 / `g` 金门 / `k` 钥匙 / `^` 尖刺 / `E` 出口；`ELEMENTS` 表带
    `block` / `pushable` 标志，供编辑器（B3）与渲染（B4）共用；
  - **一格一步的确定性模拟**：同关卡 + 同输入 ⇒ 同结果（可回放、可断言）；
  - **「连接」绑定**（BQM 编辑器的核心机制）：用 P0-5 自研的
    `world3d.engine.orchestration.Bus` 做级联，`mode = open | close | toggle`，
    事件 `src_on` / `src_off` / `src_flip`；
  - **BFS 最短解求解器**：状态指纹去重 + `DIR_ORDER` 固定 ⇒ **同关同解**
    （方向串可直接当断言用）；`make_offline(level)` 是 headless 求解/试解的唯一入口；
  - **`validate_level`**：装载前拒绝缺 `P` / 缺 `E` / 坏连接源 / 坏连接目标 /
    连到金门 / 未知模式 —— 全部给**明确原因**（编辑器要用）；
  - **3 个手工教学关**（直推教学 / 钥匙金门 / 拉杆切门）+ **`generate(seed)`**
    种子生成器（模板 + 换手 + 撒尖刺，**由求解器把关可解**，同种子 byte 级一致）；
  - **越界即挡**：`step` 不再假设"画图的人写了边框"（此前会走出地图）。
- **`configs/cordis.brickward.yml`** + `host/registry.py` 注册短名 `brickward`
  + `host/tree.py` 的 `WANT_BRICKWARD`（**不列 `render`** —— B1 压根不用 GL）。
- **`cli/config_boot.py`** 新增 `run_brickward`：手工关 + 6 个种子全部
  「求解器解出 → **回放到胜** → 再解一次逐字一致」；`--seeds` 对
  `brickward` 生效。
- **`tests/test_brickward.py`**（**30 项**，零 GL）：元素表完备性、校验器正反例、
  墙/边界、门与拉杆、三种连接模式真值表、金门与钥匙、箱子/按钮/尖刺、
  状态指纹完备性、克隆独立性、求解器最短性/确定性/不可解、生成器、服务面与快照。

### 修复（都是"静默失效"，不报错、测试还是绿的）

| # | 症状 | 根因 |
|---|------|------|
| 1 | 三关全报"可解"，回放却全是**穿模** | `doors` 一个集合既表示"哪里有门"又表示"哪扇门开着" ⇒ 关着的门能穿、开着的门挡人 |
| 2 | 拉杆关是纯装饰 | `_settle` 查 `self.levers`（本意是"on 的集合"，装载后恒为空）⇒ 拉杆从不翻转 |
| 3 | BFS 解全是错的 | `clone_from` 里带 `_settle` ⇒ "人正站在拉杆上"的节点被克隆时把拉杆**扳回去** |
| 4 | 拉杆关"能用"纯属巧合 | `_bind_links` 三种事件全绑，flip 处理函数**写死 `mode='toggle'`**、无视连接声明的 mode ⇒ `open` 连接每步"先开再翻回"、靠回调顺序抵销 |
| 5 | `mode='close'` 的门永远堵死 | `src_on`/`src_off` 只在**变化**时发，"装载时本来就没触发"不算变化 ⇒ 等不到第一发 `src_off`（新增 `_resync_links` 装载后算到位） |
| 6 | 求解器回溯 `KeyError` | 终态从不入队，父指针表里没有它的条目 ⇒ 发现胜利时**先补写父指针**再回溯 |

现在门/金门各有两套数据（`*_cells` = "哪里有"、`doors`/`gold_open` = "此刻是否开着"），
`_bind_links` **按 mode 只订阅一类事件**；`_settle` 三类事件一次算清并**排序**后遍历
（集合迭代序不进玩法语义）。这六条已全部写成回归守卫。

### 验收（实测）

| 门禁 | 结果 |
|------|------|
| `python -m tests.test_brickward` | **30/30** → `ALL_BRICKWARD_TESTS_PASSED` |
| `scripts/run_all_tests.py` | 8/8 模块 / **170 项** / `ALL_TESTS_PASSED`（原 140 项 +30） |
| `python -m world3d.cli.config_boot brickward` | 3 手工关 + 6 种子 = 9/9 可解且回放到胜 → `BRICKWARD_OK` |
| `python -m world3d.cli.config_boot all` | **10 个** OK 标记（新增 brickward） |
| `scripts/verify_demos.py` 全量 | `ALL_DEMOS_OK`（零回归） |

## [未发布] — 引擎化改造 P2-3：`demos/` → `examples/`

引擎项目里那些单文件示例与仓库工具是**示例**，不是产品本体；目录名改回它该有的语义。
`git mv` 保历史，全仓引用**一次改完（68 个文件）**：

- 30 个示例自身的用法行（`python examples/<名>.py`）；
- `scripts/verify_demos.py`（`DEMOS_DIR` → `EXAMPLES_DIR`）、
  **`scripts/record_all.py` 的 22 条 ENTRIES 路径**、`scripts/build_exe.py` 的 13 条打包条目
  （这两处最脆：录制/打包按路径 import 模块，改错就直接跑不起来）；
- `pyproject.toml` 的 `exclude = ["examples*"]`；9 棵配置树的注释；
  `core` / `engine` / `host` / `cli` 里的文档串；活文档与 `examples/README.md`。

> **迁移映射规则（长期有效）**：**2026-10-14 起 `demos/` ⇒ `examples/`**。
> 有日期的 design note 与 CHANGELOG 历史条目里的 `demos/` 是当时的记录，**不追改**。

### 验收（实测，未设 `CORDIS_SRC`）

| 门禁 | 结果 |
|------|------|
| 示例直跑 | `python examples/boids.py --smoke 1` → `EXIT_OK` |
| **录制脚本**（改名后最脆的一环） | `record_all.py --only boids --dur-override 1` → `ALL_RECORDED`；随后恢复完整 45s 成片 |
| `scripts/run_all_tests.py` | 7/7 模块 / **140 项** / `ALL_TESTS_PASSED` |
| `python main.py --shot` / `kkrieger_demo.py --shot` | `EXIT_OK` |
| `python -m world3d.cli.config_boot all` | 9 个 OK 标记 |
| `scripts/verify_demos.py` 全量 | **ALL_DEMOS_OK (31 examples)** |

> 顺带一个操作教训：**全仓文本替换会把"描述迁移本身"的句子也改掉**
> （`demos/ → examples/` 被改成 `examples/ → examples/`）—— 这类**映射句必须人工复核**。

## [未发布] — 引擎化改造 P2-1/P2-2：分层归位

依据 `docs/5_引擎化改造规划.md` §6-P2。P1 让仓库"能装"，P2 让**分层真的成立**。

### P2-1 平台层抽出（`examples/_harness.py` → `world3d/platform/app.py`）

`_harness.py` 是与任何具体 demo 都无关的**平台层**（32 个 demo/脚本靠它开窗口、解析命令行、
抓帧、HUD、主循环），却寄生在 `examples/` 里。现在正名为 `world3d/platform/app.py`：

- 全部 20 个 demo + 2 个脚本（`verify_demos` / `record_all`）的导入统一为
  `from world3d.platform.app import ...`；顺手修掉 `examples/scene_viewer.py` 里
  `from demos._harness import ...` 这个**全仓唯一的不一致形态**（它会让同一个文件被当成两个
  模块导入、`DemoApp` 变成两个类对象，`issubclass` 判定失败）；
- `world3d/platform/app.py` 收口了 `__all__`（兼容层靠它转发，所以必须显式声明）；
- **旧路径 `examples/_harness.py` 保留为薄兼容层**（`from world3d.platform.app import *`），
  实测旧用法仍可用且是同一个类对象。

#### ⚠️ 硬约束：顶层包不能叫 `platform`

一开始按规划写成顶层 `platform/`，**立刻炸**：它**遮蔽标准库的 `platform` 模块**
（pyglet 自己就 `import platform` 取 `platform.architecture()`），单测与 `main.py` 同时报
`AttributeError: module 'platform' has no attribute 'architecture'`。
而规划 §3.2 的目标结构本来就是 `world3d/platform/` —— 于是直接落到**最终位置**，
一举免掉 P2-4 的二次搬迁。**同类命名约束**：导入包名不能以数字开头（P1 的 `world3d`）。

### P2-2 `core/` 越界清出

| 旧（越界） | 新（归位） | 理由 |
|-----------|-----------|------|
| `core/renderer.py`（`WorldRenderer`） | `presentation/world_renderer.py` | 是 `main.py` 48s 演出的渲染器 |
| `core/kkrieger_scene.py`（`KKRenderer`） | `presentation/kkrieger_scene.py` | 同理，kkrieger 漫游的表现层渲染器 |
| `core/nordic_scene.py`（`build_nordic_scene`） | `logic/nordic_scene.py` | 是场景**内容/布局**，被 `logic/nordic_saga.py` 与 demo 消费 |

同步 7 个消费方 + 3 处测试导入 + 文档对齐说明；`docs/架构设计_3D动画方向.md` 那张
2026-10-08 的分层快照加了失效注（指向当前权威文档）。
`core/geometry.py` / `core/resources.py` 是否随之迁走**留作后续评估**。

### 两个已踩的迁移坑（写进规划 §6 检查表）

1. **引用形态三种**都要 grep：`from world3d.core.<mod> import X` / **`from core import <mod> as y`** /
   `import world3d.core.<mod>` —— P2-2 漏了第二种，被 `test_nordic_scene_geometry` 抓出来；
2. **路径层级推导要同步改**：`world3d/platform/app.py` 找仓库根要 `dirname` 三次
   （`examples/_harness.py` 是两次）。"少一层就炸"这类问题在 P0-3（内核 `_ROOT`）也踩过一次。

### 验收（实测，未设 `CORDIS_SRC`）

| 门禁 | 结果 |
|------|------|
| 兼容层自检 | `examples/_harness.DemoApp is world3d.platform.app.DemoApp` → **True**；`__all__` 全部转发到位 |
| `scripts/run_all_tests.py` | 7/7 模块 / **140 项** / `ALL_TESTS_PASSED` |
| `python main.py --shot` / `python kkrieger_demo.py --shot` | `EXIT_OK`（4 张 / 9 张） |
| `scripts/verify_demos.py`（31 个全量冒烟 + 截图） | 见提交信息（本批的最强门禁：所有 demo 都改了导入） |
| `python -m world3d.cli.config_boot all` | 9 个 OK 标记 |

## [未发布] — 引擎化改造 P1：库化（可安装 + 公共 API 面 + CLI 入口）

依据 `docs/5_引擎化改造规划.md` §6-P1。P0 把试点全量转正后，P1 让仓库**能像库一样被安装使用**。

### 新增

- **`pyproject.toml`**（PEP 621，单一事实来源）：元数据 / 依赖 / extras（`dev`、`pyglet1x`）/
  库级入口点 / 打包范围 / ruff 配置。**库版本用 SemVer，从 `0.1.0` 起步**（发行版仍用 CalVer）。
- **`world3d/` 薄门面包**：把引擎公共面从 `engine` 转发出来（公共面由 `world3d.engine.__all__` 收口，
  不维护第二份清单）；含 `py.typed`。**发行名 `3dworld` / 导入名 `world3d`** —— 导入包名不能以
  数字开头（`import 3dworld` 是语法错、`'3dworld'.isidentifier()` 为 False），PEP 508 发行名允许。
- **库级 CLI 入口**：`world3d-info`（环境自检：版本/依赖/GL/cordis/配置树，任何安装方式可用）、
  `world3d-config`（配置树 headless 验收）、`world3d-pipeline`（场景校验流水线）。
- `world3d/_info.py`：自检实现（全部带兜底，缺 GL / 缺可选件都不炸）。

### 变更

- **依赖收口为一份**：`requirements.txt` 改为**转发**（内容就是 `-e .`）—— 此前它与项目元数据是
  两份清单、必然漂移（上线前全检的 P0 发布阻断即"依赖没声明全"）。`requirements-pyglet1x.txt`
  作为 cocos2d 兼容路线备用保留。
- `host/tree.py`：配置树目录支持 **`WORLD3D_CONFIGS`** 环境变量覆盖（`configs/` 是仓库资产、
  不随 wheel 分发，非 editable 安装下需要逃生口）。
- `engine/__init__.py`：公共面补 `unit_cube` / `unit_sphere`（与 `layer_mesh` / `merge_rects` 同族）。
- `README.md`：安装段重写（方式 A 项目 venv / 方式 B 当库装）+ 说明"库 vs 仓库资产"的边界。

### 修掉的两个打包缺陷（**在干净 venv 里装一遍才发现**）

1. **顶层模块没被打包**：`_cordis_locate.py` 是**模块不是包**，`packages.find` 只找包 →
   装上后 `world3d.host.tree` 报 `ModuleNotFoundError: No module named '_cordis_locate'`。
   **editable 安装看不出来**（源码本来就在 `sys.path` 上），只有非 editable 装才暴露。
   修复：`[tool.setuptools] py-modules = ["_cordis_locate"]`。
2. `world3d-info` 取依赖版本用 `__import__(n).__version__` → `watchdog 4.x` 没有该属性，
   直接 `AttributeError`。改为 `importlib.metadata.version('<发行名>')`。

### 验收（实测：另建一个干净 venv，用 `<PATH>` 指的完整 Python（`<PATH>` = 系统 Python 的安装目录））

| 步骤 | 结果 |
|------|------|
| `pip install .`（非 editable） | `import world3d` → **0.1.0**，公共面 28 项；`engine/core/logic/presentation/host/cli/games` 全部可导入（旧路径零破坏） |
| `world3d-info` | `pyglet=2.1.16 PyYAML=6.0.3 watchdog=6.0.0`；`cordis` 解析到**装出来的副本**（vendored 打包成功）；GL `(4,6) Intel UHD 630`；着色器 19 / 服务表 23；配置树缺失时给出 `WORLD3D_CONFIGS` 提示 |
| `pip install -e .` | `cordis` 解析回仓库 `vendor/cordis/src` |
| `scripts/run_all_tests.py`（用该 venv 跑） | 7/7 模块 / **140 项** / `ALL_TESTS_PASSED` |
| `world3d-config all` | **9 个 OK 标记**（TD/GODHAND/FPS/BOXWARD/STORM/HALL/VOID/PULSE/CORES） |
| `world3d-pipeline` | `PIPELINE_OK` |

## [未发布] — 引擎化改造 P0：`experiments/` 全量转正

依据 `docs/5_引擎化改造规划.md`（全哥立项）。目标：把仓库从"演示合集"改造为
**3D 引擎项目**——本批（P0）先把 `experiments/` 里的试点（6516 行 / 45 个文件）
全部**转正或退役**，做到"**没有试点目录，只有正式层**"。

### ⚠️ 破坏性变更（Breaking）

| 旧 | 新 |
|----|----|
| `experiments/cordis/<x>_kernel.py` | **`games/<x>/kernel.py`**（8 个玩法内核） |
| `experiments/cordis/tree_boot.py` | **`host/tree.py`** |
| `experiments/cordis/config_boot.py` | **`cli/config_boot.py`**，调用方式改 `python -m world3d.cli.config_boot <kind>` |
| `experiments/cordis/cordis.*.yml` | **`configs/*.yml`**（9 棵） |
| `experiments/cordis/services/*.py`（24 个 5 行壳） | **删除** → `host/registry.py` 的服务短名表（yml 里写 `- name: economy`） |
| `experiments/cordis/scene_pipeline.py` | **`host/pipeline.py`**（`python -m host.pipeline`） |
| `experiments/fixed_timestep/compare.py` | **`tests/bench_fixedstep.py`**（从对照脚本变**带断言的回归基准**） |
| `experiments/cordis/levels/`（boxward 关卡编辑器导出目录） | 仓库顶层 **`levels/`**（已加 `.gitignore`） |

`import experiments.*` 一律失效；本仓库内已全部改完（`grep` 复查无活引用）。

### 新增

- **`engine/fsm.py`**：确定性有限状态机（时间窗 + 事件转移 + 进出钩子 + 轨迹）。
  自研替代 `experiments/allin_decision/`（原依赖外部仓库 allin_engine，其源码本机已离线）。
- **`engine/orchestration.py`**：事件总线 + 声明式 `when→then` 级联 + 环检测。
  自研替代 `experiments/zhuangtaiji_orchestration/`（同上，源库已离线）。
- **`engine/baked_mesh.py`**：`unit_cube` / `unit_sphere`（烘焙明暗三角汤）
  —— 原先住在塔防内核里被**六个内核横向 import**，上提后消除"游戏依赖游戏"。
- **`engine/greedy_mesh.py`**（P0-1）：单层体素贪心合批，从内核上提。
- **`host/registry.py`**：服务短名 → 实现类（23 条 = 13 共同核 + 10 内核）。
- **`docs/cordis集成.md`**：Cordis 集成的正式文档（前身是试点目录里的 README）。
- 测试：`tests/test_engine.py` +2 项（FSM / 事件总线）→ 全套 **140 项**。

### 试点去向（18 项，逐项交代）

| 试点 | 处置 | 依据 |
|------|------|------|
| 8 个玩法内核（4381 行） | **转正** → `games/<名>/kernel.py` | 早被 8 个 demo 正式依赖，"试点"身份名不副实 |
| 20 个服务壳 + 宿主 + 9 棵 yml | **转正** → `host/` + `configs/` + `cli/` | 见上表 |
| `greedy_mesh.py` | **转正** → `engine/greedy_mesh.py` | 零依赖纯函数，属引擎算法件 |
| `scene_pipeline.py` | **转正** → `host/pipeline.py` | Cordis 三服务流水线（checker→loader→reporter），`PIPELINE_OK` |
| `fixed_timestep/compare.py` | **转正** → `tests/bench_fixedstep.py` | 两组对照结论加断言，成回归基准 |
| `allin_decision/`（FSM 决策） | **能力自研**（`engine/fsm.py`），试点退役 | 依赖外部仓库；本机 G 盘已移除，不可复现 |
| `zhuangtaiji_orchestration/`（编排） | **能力自研**（`engine/orchestration.py`），试点退役 | 同上 |
| `bloodmusic_ost/remake_act6.py` | **退役**（能力已有） | 原生 OST 已在 `logic/kkrieger_audio.py`（第六幕） |
| `scene_walker/walk.py` | **退役**（被取代） | 正式版 `examples/scene_walker.py`（652 行）⊃ 试点（422 行），且多出热重载/限时挑战/结算 |
| `scene_walker/bgm.py`、`gen_sfx.py` | **退役**（被取代） | 已转正为 `engine/adaptive_music.py` 与 `scripts/gen_sfx.py` |

### 顺手修掉的两个真缺陷

1. **玩法内核之间的横向依赖**（见 `docs/引擎设计.md` §三.12）：共享几何上提 engine。
2. **配置树挂载失败的误导性报错**：cordis 的 Loader 会吞掉插件构造期异常，
   只表现为"服务不就绪"。已在 `host/tree.py` 的超时错误里加定位提示。

### 验收（全部实测，且刻意不设 `CORDIS_SRC`）

- `scripts/run_all_tests.py` → 7/7 模块 / **140 项** / `ALL_TESTS_PASSED`；
- `python -m world3d.cli.config_boot all` → **9 个 OK 标记**（TD/GODHAND/FPS/BOXWARD/STORM/HALL/VOID/PULSE/CORES）；
- `python -m host.pipeline` → `PIPELINE_OK`（含卸载回滚与 coeffect 断言）；
- `python -m tests.bench_fixedstep` → `BENCH_OK`（固定步长帧率无关 Δx=0；变步长 Δ=0.0333m；
  0.5s 卡帧下 变步长穿墙 / 固定步长拦住）；
- `scripts/verify_demos.py`（31 个 demo 全量冒烟 + 截图）→ `ALL_DEMOS_OK`。

## [2026.10.13] — 上线前全检修复

首个显式发布版本。本次以「上线前全检」（代码审查 + 安全审计 + QA 测试）的发现为准绳，
**修复全部集中在发布工程侧**，产品代码逻辑未做改动。

对应基线提交：`03c8c71`（`feat(demos): ③ 可视化导演台`）。

### 修复（发布阻断项）

- **依赖声明不完整导致环境不可复现**（P0，原 🔴 发布阻断）
  - `requirements.txt` 原本只有 `pyglet==2.1.16`，但 vendored `cordis` 硬依赖
    **PyYAML** 与 **watchdog**（上游把二者标为 optional extra，实为硬依赖：
    `cordis/__init__.py` 无条件 `from .hmr import Hmr`，而 `hmr.py` 在模块级把
    未安装 watchdog 时会变成 `None` 的 `FileSystemEventHandler` 当基类使用）。
  - 后果：全新克隆执行 `pip install -r requirements.txt` 后，7 个发行 demo
    （boxward / godhand / tower_defense / voidward / pulsefall / stillhall /
    swarmward）与 `core/` 全部共同核均无法 import。
  - 现状：`requirements.txt` 补全两者，全新克隆无需任何手工接线即可跑通。

- **误导性报错掩盖真实根因**（P0）
  - cordis 定位兜底此前统一报「未找到 cordis 包，请设置 `CORDIS_SRC`」。而
    `ModuleNotFoundError` 是 `ImportError` 的子类，所以「cordis **已找到**、
    只是自身依赖缺失」也会被同一段兜底捕获并改写成该文案 —— 给出的是一条
    **明确但永远无效**的修复指令。
  - 现状：定位与报错收口到 `_cordis_locate`，报错区分「未找到」与「已定位但导入
    失败」，后者直接带出真实根因并提示 `pip install -r requirements.txt`；
    同时捕获 `TypeError`（缺 watchdog 时抛的是 `TypeError` 而非 `ImportError`，
    此前会完全绕过兜底）。

- **cordis 定位逻辑重复 10 处且只认环境变量**（P0）
  - `core/_cordis.py` 与 `experiments/cordis/` 下 9 个内核各自复制一段兜底，
    且只查 `CORDIS_SRC`、**不查仓库自带的** `vendor/cordis/src`。
  - 现状：统一改为 `_cordis_locate.ensure()`；`CORDIS_SRC` 仍可显式覆盖，但需
    先通过 `os.path.isdir` 校验才允许进入 `sys.path`（安全审计 F-004）。

- **契约自检的误分类**（P0）
  - `core/contracts.py` 用 `if 'cordis' in str(e)` 判定，会把「依赖缺失」误记为
    `pending:cordis`，把排查方向从「装依赖」带偏到「去暴露 cordis」。
  - 现状：新增 `_root_cause()` 沿 `__cause__` 链取根因，按根因缺失的模块名分类。

### 新增

- `scripts/run_all_tests.py` —— 一键回归入口（原项目零 CI、零一键入口）。
  用子进程逐个跑 6 个测试模块，判定通过 = 退出码 0 **且**出现专属 PASSED 标记；
  以**实际执行数**为分母统计（跑挂的模块记为未执行，不混同于跳过）。
- `_cordis_locate.py` —— cordis 统一定位模块（含安全校验与可读报错）。
- `requirements.txt` 补齐 `PyYAML`、`watchdog`。

### 安全加固（P1）

- **F-004 环境变量目录注入 `sys.path[0]`**：`experiments/` 下两个试点脚本原本写成
  `os.environ.get('ZHUANGTAIJI_PATH', r'<PATH>')` / `AN_ENGINE_PATH`
  默认 `<PATH>`，然后模块级 `sys.path.insert(0, …)`。**带机器相关默认值
  意味着无需设置任何环境变量** —— 只要目标机器存在可写的 G 盘，放入同名包即自动
  激活，等同于随代码分发一条活性注入路径。现改为必须显式指定且先经 `os.path.isdir`
  校验，未配置时给出明确提示（不再是崩溃或隐性加载）。
- **F-002 配置树 entry 白名单**：cordis 会把 yml 里每条 entry 的 `name` 直接交给
  `importlib.import_module`，即"改配置 = 执行代码"，而 `.yml` 在评审者眼里通常是
  数据。`tree_boot.load_tree` 现强制校验 `name` 前缀，白名单外直接拒绝。

### 覆盖率（P2）

- 新增 `tests/test_timeline_ui.py`：`presentation/timeline_ui.py` 覆盖率
  **27% → 100%**（该文件是本次 HEAD 可视化导演台引入的新 UI，原为全仓最低覆盖盲区）。
  - 顺带修出一个真实边界缺陷：`_t_from_x()` 在 `duration` 为负时会返回负时间
    （`update()` 有 `duration <= 0` 守卫而它没有，两处口径不一致）。已在
    `_t_from_x` 补同款守卫。
  - 用例对「幕刻度必须存入 `self.act_ticks`」做了断言 —— pyglet `Batch` 不持有
    Shape 引用，不存会被 GC 回收而**静默不画**（M6 踩过的坑，注释里有记录）。

### 验收（本次实测）

- 单测：**138 / 138 全部通过**（7/7 模块；修复前全新克隆为 92/129，2 个模块崩溃、
  36 项从未执行；本次新增 timeline_ui 9 项）。
- Demo：**31 / 31 通过**（`ALL_DEMOS_OK`），含此前无法启动的 7 个 cordis 系 demo。
- 配置树：`config_boot` 对 puzzle / cores / td / hall / void / pulse 六棵树全部通过
  （验证 F-002 白名单未误伤合法配置）。

### 变更文件

- 新增：`_cordis_locate.py`、`scripts/run_all_tests.py`、`tests/test_timeline_ui.py`、
  `.github/workflows/ci.yml`、`VERSION`、`CHANGELOG.md`、`requirements-dev.txt`。
- 修改：`requirements.txt`、`core/_cordis.py`、`core/contracts.py`、
  `presentation/timeline_ui.py`、`experiments/cordis/` 下 9 个内核与引导模块、
  `experiments/` 下 2 个试点脚本。

### 说明

- 按决策 **`experiments/` 随包发布**：其中 `zhuangtaiji_orchestration/` 与
  `allin_decision/` 依赖本仓库之外的兄弟仓库（`core/orchestrator.py`、`allin_engine`
  均不存在），属 dev-only 死代码。未删除（按决策保留），但已改为**未配置时明确报错**
  而非隐性加载任意路径，随发布附带的风险已收敛。
- CI 目前只跑 `windows-latest`：渲染层依赖 OpenGL，Linux runner 无 GL 上下文时 GL
  用例会走 SKIP 分支（不失败但等于没测到）。接入 EGL/OSMesa 后再扩展矩阵。
- 文档截图（`docs/*.png`）由 `scripts/verify_demos.py` 重新生成，本次**未随修复提交**
  （66 个二进制文件会淹没代码改动）。需要刷新时单独执行该脚本并提交。
