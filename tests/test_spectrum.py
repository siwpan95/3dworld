# -*- coding: utf-8 -*-
"""光谱渲染 / 晶体致色能力测试套件 —— `world3d/engine/spectrum.py`。

运行::

    python -m tests.test_spectrum

盯住五件"看着像但其实是错的"的事：

1. **CIE 拟合不能退化**：Y 峰必须落在 555~570nm（视见函数峰），两端要衰减；
   D65 白点经矩阵后必须回到 (1,1,1) —— 矩阵抄错一列，整幅画面会偏色。
2. **分段高斯确实是"分段"的**：左右 σ 不同，写成对称高斯会悄悄改掉色序。
3. **干涉的 π 相移方向**：单次相移时相长条件是 `Δ=(k+½)λ`；写反了整个
   薄膜色序会反转，而画面"看起来还是彩虹"，肉眼抓不住。
4. **角度依赖方向**：倾斜时薄膜与 Bragg 峰都应**蓝移**（cosθ / √(n²−sin²θ)
   都变小），搞反会把欧泊做成"转起来变红"。
5. **Cauchy 归一化**：n(589) 必须等于 n_D；钻石临界角 ≈24.4° 可对表核对。

另外钉住 CPU 版与可注入 GLSL 片段**同式同常数**：演示是 GLSL 快照，
引擎是黄金参考，两边漂移了要有地方报警。
"""
import math
import os
import re
import sys
from importlib import import_module

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.engine import spectrum as S                    # noqa: E402

# 显式按**模块名**取，不走包属性：包命名空间里若存在同名函数会遮蔽子模块
# （全量回归实测踩过一次，见 world3d/engine/__init__.py 的注释）。
G = import_module('world3d.engine.spectral_glsl')


def test_cmf_peak_and_range():
    """Y 峰在 555~570nm；全带非负；两端衰减；spectral_basis 与组合等价。"""
    ys = [(w, S.cie_xyz(w)[1]) for w in range(400, 701, 5)]
    peak_w = max(ys, key=lambda t: t[1])[0]
    assert 550 <= peak_w <= 575, f'Y peak at {peak_w}nm'
    assert all(y >= 0.0 for _, y in ys), 'CMF Y must be non-negative'
    assert ys[0][1] < 0.05 and ys[-1][1] < 0.05, 'CMF must decay at band edges'
    for w in (430.0, 550.0, 610.0, 680.0):
        assert S.spectral_basis(w) == S.xyz_to_linear_srgb(*S.cie_xyz(w))


def test_d65_white_maps_to_unit_rgb():
    """D65 白点 → linear sRGB ≈ (1,1,1)：钉住 XYZ→sRGB 矩阵的每一列。"""
    rgb = S.xyz_to_linear_srgb(0.9505, 1.0000, 1.0890)
    assert all(abs(c - 1.0) < 0.01 for c in rgb), f'D65 -> {rgb}'
    # 纯红基色：R 必须显著大于 G/B（矩阵抄错一列会立刻暴露）
    r = S.xyz_to_linear_srgb(*S.cie_xyz(640.0))
    assert r[0] > r[1] and r[0] > r[2], f'640nm should be reddish: {r}'


def test_piecewise_gauss_is_asymmetric():
    """左右 σ 不同：等距两侧的函数值不能相等。"""
    left = S.piecewise_gauss(599.8 - 20.0, 599.8, 37.9, 31.0)
    right = S.piecewise_gauss(599.8 + 20.0, 599.8, 37.9, 31.0)
    assert left > right, f'left {left} should exceed right {right}'
    assert abs(S.piecewise_gauss(599.8, 599.8, 37.9, 31.0) - 1.0) < 1e-12


def test_visible_spectrum_endpoints_and_count():
    """采样端点严格 400/700、数量正确、波长严格递增。"""
    sp = S.visible_spectrum(14)
    assert len(sp) == 14
    assert abs(sp[0][0] - 400.0) < 1e-9 and abs(sp[-1][0] - 700.0) < 1e-9
    assert all(sp[i + 1][0] > sp[i][0] for i in range(len(sp) - 1))
    assert abs((sp[1][0] - sp[0][0]) - 300.0 / 13.0) < 1e-9
    try:
        S.visible_spectrum(1)
    except ValueError:
        pass
    else:
        raise AssertionError('samples=1 must be rejected')


def test_beer_lambert_properties():
    """T=exp(-aL)：零吸收/零光程恒为 1，a 与 L 对称，单调递减。"""
    assert S.beer_lambert(0.0, 3.0) == 1.0
    assert S.beer_lambert(2.0, 0.0) == 1.0
    assert abs(S.beer_lambert(1.0, 2.0) - math.exp(-2.0)) < 1e-12
    assert abs(S.beer_lambert(2.0, 1.0) - S.beer_lambert(1.0, 2.0)) < 1e-12
    vals = [S.beer_lambert(1.0, L) for L in (0.0, 0.5, 1.0, 2.0, 4.0)]
    assert all(vals[i + 1] < vals[i] for i in range(len(vals) - 1))


def test_thin_film_constructive_with_phase_flip():
    """单次 π 相移：Δ=(k+½)λ 相长、Δ=kλ 相消；无相移时反过来。"""
    w = 550.0
    bright = S.thin_film_interference(w, 1.5 * w, True)
    dark = S.thin_film_interference(w, 2.0 * w, True)
    assert bright > 0.999, f'constructive should be 1, got {bright}'
    assert dark < 0.001, f'destructive should be 0, got {dark}'
    assert S.thin_film_interference(w, 2.0 * w, False) > 0.999
    assert S.thin_film_interference(w, 1.5 * w, False) < 0.001
    # Δ=2nd·cosθ_t 的线性性
    assert abs(S.thin_film_path_difference(1.92, 300.0, 0.9)
               - 2.0 * 1.92 * 300.0 * 0.9) < 1e-9


def test_thin_film_blueshift_with_angle():
    """倾斜 → cosθ_t 变小 → Δ 变小 → **同一干涉级**的峰向短波移动。

    注意不能直接用「扫描 400~700 取最大强度」来比：薄膜是多级干涉，
    两套 Δ 可能在可见带里各自命中不同的级却都取到 1.0，`max` 会误判。
    相长条件 Δ=(m−½)λ ⇒ λ_m = Δ/(m−½)，固定 m 比较才是正确判据。
    """
    delta_face = S.thin_film_path_difference(1.92, 400.0, 1.0)
    delta_tilt = S.thin_film_path_difference(1.92, 400.0, 0.6)
    assert delta_tilt < delta_face
    m = 3
    lam_face = delta_face / (m - 0.5)
    lam_tilt = delta_tilt / (m - 0.5)
    assert lam_tilt < lam_face, f'same order must blueshift: {lam_tilt}/{lam_face}'
    # 解析峰必须真的落在数值强度曲线的极大上
    for delta, lam in ((delta_face, lam_face), (delta_tilt, lam_tilt)):
        if 400.0 <= lam <= 700.0:
            assert S.thin_film_interference(lam, delta, True) > 0.999
    # Δ 越大，可见带里容纳的干涉级越多（高阶干涉色趋近粉彩/白的依据）
    def orders(delta):
        return sum(1 for k in range(1, 12)
                   if 400.0 <= delta / (k - 0.5) <= 700.0)
    assert orders(delta_face) >= orders(delta_tilt)


def test_bragg_snell_blueshift():
    """欧泊：λ=2d√(n_eff²−sin²θ)，法向 ≈667nm、掠射 ≈483nm，随角度蓝移。"""
    d, n_eff = 230.0, 1.45
    normal = S.bragg_snell_peak(d, n_eff, 0.0)
    grazing = S.bragg_snell_peak(d, n_eff, 1.0)
    assert abs(normal - 2 * d * n_eff) < 1e-9
    assert 470.0 < grazing < 500.0, f'grazing peak {grazing}'
    assert grazing < normal
    peaks = [S.bragg_snell_peak(d, n_eff, s) for s in (0.0, 0.25, 0.5, 0.75, 1.0)]
    assert all(peaks[i + 1] < peaks[i] for i in range(4))
    assert S.bragg_intensity(normal, normal, 34.0) == 1.0
    assert S.bragg_intensity(normal + 200.0, normal, 34.0) < 0.01


def test_cauchy_normalized_and_monotonic():
    """n(589)=n_D；短波 n 更大；钻石临界角 ≈24.4°。"""
    n_d, b = 2.417, 0.044
    assert abs(S.cauchy_ior(n_d, b, S.SODIUM_D_NM) - n_d) < 1e-12
    n400 = S.cauchy_ior(n_d, b, 400.0)
    n700 = S.cauchy_ior(n_d, b, 700.0)
    assert n400 > n_d > n700, f'normal dispersion broken: {n400}/{n700}'
    assert abs(S.critical_angle_deg(n_d) - 24.4) < 0.2
    assert abs(S.schlick_fresnel(0.04, 1.0) - 0.04) < 1e-12
    assert abs(S.schlick_fresnel(0.04, 0.0) - 1.0) < 1e-12


def test_absorption_mechanisms_distinct():
    """8 条谱真的不同：红/绿宝石分野、色心退火褪色、IVCT 更强、多色性换挡。"""
    ruby = lambda w: S.absorption_coefficient(0, w, site=0.0)
    emerald = lambda w: S.absorption_coefficient(0, w, site=1.0)
    assert ruby(550.0) > ruby(680.0) + 1.0, 'ruby must absorb green/yellow'
    assert emerald(620.0) > emerald(530.0) + 0.5, 'emerald must absorb red'
    # 同一个 Cr3+，配位场一换，吸收带从 550 挪到 620（交叉对比才钉得住）
    assert ruby(550.0) > emerald(550.0) + 0.5, 'corundum field absorbs green'
    assert emerald(620.0) > ruby(620.0) + 0.5, 'beryl field absorbs red'
    fresh = S.absorption_coefficient(2, 555.0, anneal=0.0)
    heated = S.absorption_coefficient(2, 555.0, anneal=1.0)
    assert fresh > heated + 2.5, 'annealing must bleach the F-center'
    assert S.absorption_coefficient(1, 580.0) > S.absorption_coefficient(0, 550.0)
    p0 = S.absorption_coefficient(6, 595.0, view_axis=0.0)
    p1 = S.absorption_coefficient(6, 595.0, view_axis=1.0)
    assert p0 > p1 + 1.0, 'pleochroism must swap spectra with direction'
    assert S.absorption_coefficient(5, 550.0) < 0.05, 'diamond is colourless'
    assert S.absorption_coefficient('COLOR_CENTER', 555.0) == fresh
    try:
        S.absorption_coefficient(99, 550.0)
    except ValueError:
        pass
    else:
        raise AssertionError('out-of-range mech must be rejected')


def test_glsl_matches_python_constants():
    """GLSL 片段与 CPU 版同式同常数；前缀注入能完整重命名所有函数。"""
    src = G.SPECTRAL_GLSL
    for token in ('1.056', '0.821', '1.217', '3.2406', '-0.9689', '1.0570',
                  '599.8', '442.0', '501.1', '589.0',
                  'thinFilmDelta', 'braggSnellPeak', 'cauchyIOR'):
        assert token in src, f'GLSL lost constant/function {token}'
    assert src.count('{') == src.count('}'), 'unbalanced GLSL braces'
    assert '#version' not in src, 'fragment must be injectable (no #version)'
    for name in G.SPECTRAL_GLSL_FUNCS:
        assert re.search(r'\b' + name + r'\s*\(', src), f'missing {name}'
    prefixed = G.spectral_glsl('cw_')
    for name in G.SPECTRAL_GLSL_FUNCS:
        assert re.search(r'\bcw_' + name + r'\s*\(', prefixed), f'prefix failed: {name}'
        assert not re.search(r'(?<!cw_)\b' + name + r'\s*\(', prefixed), \
            f'unprefixed {name} left behind'
    assert G.spectral_glsl() == src
    assert 'SPECTRAL_PI' in prefixed, 'self-contained PI constant must survive'


def main():
    tests = [
        ('test_cmf_peak_and_range', test_cmf_peak_and_range),
        ('test_d65_white_maps_to_unit_rgb', test_d65_white_maps_to_unit_rgb),
        ('test_piecewise_gauss_is_asymmetric', test_piecewise_gauss_is_asymmetric),
        ('test_visible_spectrum_endpoints_and_count', test_visible_spectrum_endpoints_and_count),
        ('test_beer_lambert_properties', test_beer_lambert_properties),
        ('test_thin_film_constructive_with_phase_flip', test_thin_film_constructive_with_phase_flip),
        ('test_thin_film_blueshift_with_angle', test_thin_film_blueshift_with_angle),
        ('test_bragg_snell_blueshift', test_bragg_snell_blueshift),
        ('test_cauchy_normalized_and_monotonic', test_cauchy_normalized_and_monotonic),
        ('test_absorption_mechanisms_distinct', test_absorption_mechanisms_distinct),
        ('test_glsl_matches_python_constants', test_glsl_matches_python_constants),
    ]
    failed = []
    for name, fn in tests:
        try:
            fn()
            # runner 的 `_count_ok` 数 `ok:` 行 —— 少了这行，全量回归会把
            # 本模块记成「0 项」，与 README 的 11 项对不上。
            print(f'  ok: {name}')
        except AssertionError as exc:
            failed.append((name, exc))
            print(f'  FAIL: {exc}')
        except Exception as exc:                            # noqa: BLE001
            failed.append((name, exc))
            print(f'  ERROR: {type(exc).__name__}: {exc}')
    print('=' * 60)
    print(f'[test_spectrum] {len(tests) - len(failed)}/{len(tests)} 通过')
    if failed:
        for n, exc in failed:
            print(f'  - {n}: {exc}')
        print('ALL_SPECTRUM_TESTS_FAILED')
        return 1
    print('ALL_SPECTRUM_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
