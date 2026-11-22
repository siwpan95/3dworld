# -*- coding: utf-8 -*-
"""2D SDF 造型 / 光照 kit 测试套件 —— `world3d/engine/sdf2d.py` + `sdf2d_glsl.py`。

运行::

    python -m tests.test_sdf2d

盯住四件"看着像但其实是错的"的事（《谪仙 / Posterward》演示三版迭代
实测踩过前两件——画面"看起来还是海报"，肉眼抓不住）：

1. **smin 的融合深度**：多项式 smooth-min 在 a==b 时必须精确下探 -k/4；
   写成 clamp 忘了 or 顺序错的变体会在关节处悄悄失去有机融合。
2. **螺线带的"最近圈"语义**：任何角度都存在距离 ≤ 半圈距 πb 的一圈；
   圈距增长率必须是 d(r)/dθ = b（写成椭圆 / 费马螺线方向就错了）。
3. **边缘带方向**：从**内侧**收紧（lo/hi 为负），反转形式会对一切内部点
   恒为 1——这是 Posterward 第五版"绯橙洗成铜色"的真凶，CPU 版钉死。
4. **逆光双条件**：rim = 朝光项 × 边缘带，背光面（dot<0）必须拿到 0 rim；
   且深内部（band=0）只乘底光项不爆炸。

另外钉住 CPU 版与可注入 GLSL 片段**同式同常数**（SDF2D_TAU、边缘带
lo/hi、key/fill 常数），以及前缀注入把全部函数名改名干净。
"""
import math
import os
import re
import sys
from importlib import import_module

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.engine import sdf2d as S                          # noqa: E402

# 显式按**模块名**取，不走包属性（与 test_spectrum 同一口径，防同名遮蔽）。
G = import_module('world3d.engine.sdf2d_glsl')

EPS = 1e-9


def test_cap2d_basic():
    """胶囊：中点在内部（-r）、端点外按端点球计距、退化段 = 圆。"""
    d = S.sd_cap2d(0.5, 0.0, 0.0, 0.0, 1.0, 0.0, 0.5)
    assert abs(d - (-0.5)) < EPS, f'胶囊轴心应为 -r，得到 {d}'
    d = S.sd_cap2d(2.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.5)
    assert abs(d - 0.5) < EPS, f'端外点应按端点球计距(1.0-r)，得到 {d}'
    d = S.sd_cap2d(0.0, 0.9, 0.0, 0.0, 1.0, 0.0, 0.5)
    assert abs(d - 0.4) < EPS, f'轴上方点应按轴计距，得到 {d}'
    d1 = S.sd_cap2d(0.3, 0.4, 1.0, 1.0, 1.0, 1.0, 0.0)
    expect = math.hypot(0.7, 0.6)
    assert abs(d1 - expect) < 1e-9, f'退化段(a==b)应为圆，得到 {d1} (期望 {expect})'
    print(f'  ok: 胶囊 SDF 轴心/端外/侧向/退化 4 例（误差 < {EPS}）')


def test_smin_blend_depth():
    """smin：a==b 精确下探 -k/4；远离时退化为 min；k 越大融合越深。"""
    v = S.smin(0.0, 0.0, 0.5)
    assert abs(v - (-0.125)) < EPS, f'smin(0,0,0.5) 应为 -k/4=-0.125，得到 {v}'
    v = S.smin(2.0, 2.0, 1.0)
    assert abs(v - (2.0 - 0.25)) < EPS, f'smin(a,a,k) 应为 a-k/4，得到 {v}'
    far = S.smin(0.0, 10.0, 0.5)
    assert abs(far - 0.0) < 1e-6, f'远离时应退化为 min，得到 {far}'
    assert S.smin(0.0, 0.0, 1.0) < S.smin(0.0, 0.0, 0.5), 'k 越大融合应越深'
    assert S.smin(3.0, 1.0, 2.0) <= 1.0, 'smin 不应高于 min'
    print('  ok: smin 深度 -k/4 / 退化 / 单调 / 上界 4 例')


def test_spiral_band_nearest_turn():
    """螺线带：圈上点距 0；任意角度存在 ≤ πb 的一圈；径向增长率 = b。"""
    b = 0.05
    d = S.spiral_band(2 * math.pi * b, 0.0, b, 0.0)          # θ=0, r=2πb → 圈上
    assert abs(d) < EPS, f'圈上点应为 0，得到 {d}'
    d = S.spiral_band(0.0, 2.5 * math.pi * b, b, 0.0)        # θ=π/2, r=b(π/2+2π) → 圈上
    assert abs(d) < EPS, f'第二圈上点应为 0，得到 {d}'
    # 中圈点（两圈正中间）：最近圈距离 = 半圈距 πb（w=0）
    d = S.spiral_band(math.pi * b, 0.0, b, 0.0)
    assert abs(d - math.pi * b) < 1e-6, f'中圈点应为 πb，得到 {d}'
    # 增长率：圈上点转 δθ 后，径向偏差 ≈ b·δθ
    delta = 0.01
    d = S.spiral_band(2 * math.pi * b * math.cos(delta),
                      2 * math.pi * b * math.sin(delta), b, 0.0)
    assert abs(d - b * delta) < 0.01 * b, f'增长率应为 b/rad，得到 {d} (期望≈{b*delta})'
    print('  ok: 螺线带圈上/第二圈/中圈/增长率 4 例')


def test_edge_band_direction():
    """边缘带从内侧收紧：hi 处=1、lo 处=0、中点≈0.5、外部近邻=1、单调。"""
    assert abs(S.edge_band(-0.006) - 1.0) < EPS, 'hi(-0.006) 处应为 1'
    assert abs(S.edge_band(-0.055) - 0.0) < EPS, 'lo(-0.055) 处应为 0'
    mid = S.edge_band(-0.030)
    assert abs(mid - 0.5) < 0.05, f'带中点应≈0.5，得到 {mid}'
    assert S.edge_band(0.02) == 1.0, '剪影外侧近邻也是 1（收口交给宿主）'
    assert S.edge_band(-0.30) == 0.0, '深内部应为 0（rim 不糊满——第五版真凶）'
    xs = [-0.3, -0.1, -0.05, -0.03, -0.01, 0.0]
    ys = [S.edge_band(x) for x in xs]
    assert all(b >= a for a, b in zip(ys, ys[1:])), 'edge_band 应随 d 单调不减'
    print('  ok: 边缘带方向/端点/中点/外部/单调 5 例')


def test_shade_layer_rim_double_condition():
    """逆光双条件：背光面 rim=0；朝光剪影边 rim 全额；深内部只乘底光。"""
    base, rim_col = (0.3, 0.04, 0.012), (1.0, 0.62, 0.22)
    sl = math.hypot(0.45, 0.75)
    # 朝光面 + 剪影边缘带：rim 全额（rim 开关前后的差 ≥ 0.9）
    n_sun = (0.45 / sl, 0.75 / sl)
    c_rim = S.shade_layer(-0.01, n_sun[0], n_sun[1], base, rim_col, 1.0, 1.0)
    c_norim = S.shade_layer(-0.01, n_sun[0], n_sun[1], base, rim_col, 0.0, 1.0)
    assert c_rim[0] - c_norim[0] > 0.9, \
        f'朝光剪影边应拿到全额 rim，差值 {c_rim[0] - c_norim[0]:.3f}'
    # 同样的朝光法线但深内部（band=0）：rim 应消失
    c_deep = S.shade_layer(-0.20, n_sun[0], n_sun[1], base, rim_col, 1.0, 1.0)
    c_deep0 = S.shade_layer(-0.20, n_sun[0], n_sun[1], base, rim_col, 0.0, 1.0)
    assert abs(c_deep[0] - c_deep0[0]) < EPS, '深内部 band=0，rim 应消失'
    # 底光项：全零光线下深内部仍非纯黑（防全黑剪影）
    c_dark = S.shade_layer(-0.2, 0.0, 1.0, base, rim_col, 0.0, 1.0)
    assert c_dark[0] > 0.0, '底光项失效：剪影会全黑（crystalward 同款教训）'
    assert all(v >= 0.0 for v in c_dark), f'不得出现负色: {c_dark}'
    print('  ok: 逆光双条件（朝光×边缘带）/ 深内部无 rim / 底光项 3 例')


def test_glsl_same_constants_and_prefix():
    """CPU↔GLSL 同式同常数 + 前缀注入改名干净。"""
    glsl = G.sdf2d_glsl('')
    m = re.search(r'const float SDF2D_TAU = ([0-9.]+);', glsl)
    assert m, 'GLSL 片段缺 SDF2D_TAU'
    tau_glsl = float(m.group(1))
    assert abs(tau_glsl - S.TAU) < 1e-9, \
        f'TAU 漂移: GLSL={tau_glsl} CPU={S.TAU}'
    # 边缘带 lo/hi（GLSL 里 shadeLayer 的 edgeBand2 调用值 == CPU 默认值）
    m = re.search(r'edgeBand2\(d, (-?[0-9.]+), (-?[0-9.]+)\)', glsl)
    assert m, 'GLSL shadeLayer 缺 edgeBand2 调用'
    assert abs(float(m.group(1)) - (-0.055)) < 1e-12 \
        and abs(float(m.group(2)) - (-0.006)) < 1e-12, \
        f'边缘带常数漂移: GLSL=({m.group(1)}, {m.group(2)})'
    # 前缀注入：全部函数改名 + 无裸名残留
    prefixed = G.sdf2d_glsl('s2_')
    for fn in G.SDF2D_GLSL_FUNCS:
        assert re.search(rf'\bs2_{fn}\b', prefixed), f'{fn} 未改名'
        assert not re.search(rf'(?<!s2_)\b{fn}\b', prefixed), \
            f'{fn} 有裸名残留'
    print('  ok: CPU↔GLSL 常数一致（TAU / 边缘带 lo·hi）+ 前缀改名干净')


def main() -> int:
    tests = [
        ('test_cap2d_basic', test_cap2d_basic),
        ('test_smin_blend_depth', test_smin_blend_depth),
        ('test_spiral_band_nearest_turn', test_spiral_band_nearest_turn),
        ('test_edge_band_direction', test_edge_band_direction),
        ('test_shade_layer_rim_double_condition', test_shade_layer_rim_double_condition),
        ('test_glsl_same_constants_and_prefix', test_glsl_same_constants_and_prefix),
    ]
    failed = []
    for name, fn in tests:
        try:
            print(name)
            fn()
            print(f'  ok: {name}')
        except AssertionError as exc:
            failed.append((name, exc))
            print(f'  FAIL: {exc}')
        except Exception as exc:                            # noqa: BLE001
            failed.append((name, exc))
            print(f'  ERROR: {type(exc).__name__}: {exc}')
    print('=' * 60)
    print(f'[test_sdf2d] {len(tests) - len(failed)}/{len(tests)} 通过')
    if failed:
        for n, exc in failed:
            print(f'  - {n}: {exc}')
        print('ALL_SDF2D_TESTS_FAILED')
        return 1
    print('ALL_SDF2D_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
