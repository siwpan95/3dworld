# -*- coding: utf-8 -*-
"""按波长积分的光谱渲染 / 晶体致色机理（纯标准库，零 GL，可无窗口单测）。

2026-11-14 自 3dworld-demos 的《晶极 / Crystalward》演示**上提**：
演示本体按仓内惯例保持「剥离时自包含快照」（见
``3dworld-demos/examples/README.md``），**能力本体留在本模块**：

* CIE 1931 颜色匹配函数的解析拟合 → XYZ → linear sRGB；
* 体色：Beer-Lambert 选择性吸收；
* 假色：薄膜干涉 ``Δ = 2·n·d·cosθ_t``、欧泊 Bragg–Snell 衍射峰；
* 火彩：Cauchy 正常色散 ``n(λ)``、Schlick Fresnel、全反射临界角；
* 8 类矿物致色机理的参考吸收谱（与 GLSL 侧同式同常数）。

公式与调研出处见 ``3dworld-demos/docs/crystalward_调研与致色机理.md``。
CIE 拟合：Wyman, Sloan & Shirley, *Simple Analytic Approximations to the
CIE XYZ Color Matching Functions*, JCGT 2(2), 2013（数学公式，代码为本项目实现）。

**约定**：波长一律 nm；返回值是**线性** sRGB，不做 clamp / gamma / 色调映射
（负分量是 XYZ→sRGB 的正常结果，留给调用方在光谱积分后统一处理）。
"""
import math

__all__ = [
    'VISIBLE_MIN_NM', 'VISIBLE_MAX_NM', 'SODIUM_D_NM',
    'XYZ_TO_LINEAR_SRGB', 'MECHANISMS', 'MECHANISM_NOTES',
    'piecewise_gauss', 'cie_xyz', 'xyz_to_linear_srgb', 'spectral_basis',
    'visible_spectrum', 'gaussian_band', 'beer_lambert',
    'thin_film_path_difference', 'thin_film_interference',
    'bragg_snell_peak', 'bragg_intensity',
    'cauchy_ior', 'schlick_fresnel', 'critical_angle_deg',
    'absorption_coefficient',
]

VISIBLE_MIN_NM = 400.0
VISIBLE_MAX_NM = 700.0
SODIUM_D_NM = 589.0          # 折射率的惯例标定波长（钠 D 线）

#: Wyman 2013 分段高斯拟合：(幅度, 中心 nm, 左 σ, 右 σ)
_CMF_X = ((1.056, 599.8, 37.9, 31.0),
          (0.362, 442.0, 16.0, 26.7),
          (-0.065, 501.1, 20.4, 26.2))
_CMF_Y = ((0.821, 568.8, 46.9, 40.5),
          (0.286, 530.9, 16.3, 31.1))
_CMF_Z = ((1.217, 437.0, 11.8, 36.0),
          (0.681, 459.0, 26.0, 13.8))

#: sRGB / D65 的 XYZ→linear-RGB 矩阵（行主序；GLSL 侧展开为三个点积）
XYZ_TO_LINEAR_SRGB = ((3.2406, -1.5372, -0.4986),
                      (-0.9689, 1.8758, 0.0415),
                      (0.0557, -0.2040, 1.0570))

#: 与 GLSL 侧 ``u_mech`` 一一对应（顺序不可变）
MECHANISMS = (
    'CRYSTAL_FIELD',        # 0 过渡金属离子 d-d 跃迁（Cr3+）
    'CHARGE_TRANSFER',      # 1 Fe2+ -> Ti4+ 电荷迁移（蓝宝石）
    'COLOR_CENTER',         # 2 F 心 / [AlO4]4+ 色心（紫萤石、烟晶）
    'THIN_FILM',            # 3 氧化膜薄膜干涉（铋、晕彩石榴石）
    'BRAGG',                # 4 欧泊微球 Bragg 衍射变彩
    'DISPERSION',           # 5 色散火彩（钻石）
    'PLEOCHROISM',          # 6 多色性 / 双折射差异吸收
    'PHOTOLUMINESCENCE',    # 7 UV 激发光致发光
)

MECHANISM_NOTES = {
    'CRYSTAL_FIELD': 'Cr3+ 在刚玉配位场→红宝石、在绿柱石配位场→祖母绿',
    'CHARGE_TRANSFER': '电荷迁移吸收远强于 d-d 跃迁，蓝宝石的浓蓝由此而来',
    'COLOR_CENTER': '阴离子空位俘获电子；加热使缺陷复原、颜色褪去',
    'THIN_FILM': '假色，来自 Δ=2nd·cosθ_t 两束反射光的干涉，与成分无关',
    'BRAGG': '150~350nm SiO2 微球的周期性结构衍射，随观察角度变色',
    'DISPERSION': 'n 随 λ 变化；钻石 n≈2.417、色散 0.044、临界角 24.4°',
    'PLEOCHROISM': '两束偏振光差异吸收；与光源无关，只与观察方向有关',
    'PHOTOLUMINESCENCE': '缺陷中心吸收 UV 后发出可见光（常为蓝色）',
}


# ------------------------------------------------------------- 颜色匹配 --
def piecewise_gauss(x, mu, sigma_left, sigma_right):
    """左右 σ 不同的高斯（Wyman 拟合 CIE CMF 的基本件）。"""
    t = (x - mu) / (sigma_left if x < mu else sigma_right)
    return math.exp(-0.5 * t * t)


def cie_xyz(wavelength_nm):
    """400~700nm 单色光的 CIE 1931 XYZ 三刺激值（解析近似）。"""
    def fit(terms):
        return sum(a * piecewise_gauss(wavelength_nm, mu, s1, s2)
                   for a, mu, s1, s2 in terms)
    return fit(_CMF_X), fit(_CMF_Y), fit(_CMF_Z)


def xyz_to_linear_srgb(x, y, z):
    """XYZ → linear sRGB。不 clamp、不做 gamma，负值保留。"""
    return tuple(row[0] * x + row[1] * y + row[2] * z
                 for row in XYZ_TO_LINEAR_SRGB)


def spectral_basis(wavelength_nm):
    """某一波长对最终 RGB 的**基向量**（光谱渲染里逐波长累加的就是它）。"""
    return xyz_to_linear_srgb(*cie_xyz(wavelength_nm))


def visible_spectrum(samples=14):
    """等距采样可见光谱，返回 ``[(nm, r, g, b), ...]``。"""
    if samples < 2:
        raise ValueError('samples must be >= 2')
    step = (VISIBLE_MAX_NM - VISIBLE_MIN_NM) / (samples - 1)
    return [(VISIBLE_MIN_NM + i * step,) + spectral_basis(VISIBLE_MIN_NM + i * step)
            for i in range(samples)]


# ------------------------------------------------------------- 光学原语 --
def gaussian_band(w, center_nm, sigma_nm):
    """一条吸收/发射带（归一化到峰值 1）。"""
    t = (w - center_nm) / sigma_nm
    return math.exp(-0.5 * t * t)


def beer_lambert(absorbance, path_length):
    """``T = exp(-a·L)``；L 应取晶体内部的真实光程，不是常数。"""
    return math.exp(-absorbance * path_length)


def thin_film_path_difference(n_film, thickness_nm, cos_theta_t):
    """``Δ = 2·n·d·cosθ_t``（nm）；θ_t 是膜内折射角。"""
    return 2.0 * n_film * thickness_nm * cos_theta_t


def thin_film_interference(w, delta_nm, phase_flip=True):
    """两束反射光干涉后的归一化强度 ``0.5+0.5·cos(2πΔ/λ + φ)``。

    ``phase_flip`` 对应只有一次 π 相移的情形（如金属氧化膜 / 肥皂泡），
    此时相长条件为 ``Δ = (k+½)λ``；两次或零次相移则是 ``Δ = kλ``。
    """
    phase = 2.0 * math.pi * delta_nm / w + (math.pi if phase_flip else 0.0)
    return 0.5 + 0.5 * math.cos(phase)


def bragg_snell_peak(plane_spacing_nm, n_eff, sin_theta):
    """Bragg–Snell：``λ_peak = 2d·sqrt(n_eff² − sin²θ)``。"""
    return 2.0 * plane_spacing_nm * math.sqrt(max(0.0, n_eff ** 2 - sin_theta ** 2))


def bragg_intensity(w, peak_nm, width_nm):
    """衍射峰附近的高斯响应（峰值 1）。"""
    return math.exp(-((w - peak_nm) / width_nm) ** 2)


def cauchy_ior(n_d, dispersion_b, wavelength_nm):
    """``n(λ) = n_D + B·(589²/λ² − 1)``，归一化到钠 D 线。"""
    return n_d + dispersion_b * (SODIUM_D_NM ** 2 / wavelength_nm ** 2 - 1.0)


def schlick_fresnel(f0, cos_theta):
    return f0 + (1.0 - f0) * (1.0 - min(1.0, max(0.0, cos_theta))) ** 5


def critical_angle_deg(n_inside):
    """从折射率 n 的介质射向空气的临界角（度）。"""
    if n_inside <= 1.0:
        return 90.0
    return math.degrees(math.asin(1.0 / n_inside))


# ------------------------------------------------------- 致色机理吸收谱 --
def absorption_coefficient(mech, w, *, site=0.0, anneal=0.0, view_axis=0.5):
    """单位光程的吸收系数 ``a(λ)``（与 GLSL 侧同式同常数）。

    参数
    ----
    mech : int 或 str
        ``MECHANISMS`` 的序号或名字。
    site : float
        晶体场配位场：0 = 刚玉（红宝石），1 = 绿柱石（祖母绿）。
    anneal : float
        色心退火进度 0..1，1 = 完全褪色。
    view_axis : float
        多色性的方向插值 0..1（两束偏振光吸收谱的权重）。
    """
    if isinstance(mech, str):
        mech = MECHANISMS.index(mech)
    if not 0 <= mech < len(MECHANISMS):
        raise ValueError(f'mech out of range: {mech}')
    a = 0.012
    if mech == 0:
        if site < 0.5:
            a += 1.85 * gaussian_band(w, 550.0, 58.0) + 1.05 * gaussian_band(w, 410.0, 45.0)
        else:
            a += 1.55 * gaussian_band(w, 620.0, 72.0) + 1.35 * gaussian_band(w, 430.0, 48.0)
    elif mech == 1:
        a += 2.70 * gaussian_band(w, 580.0, 88.0) + 0.42 * gaussian_band(w, 430.0, 62.0)
    elif mech == 2:
        a += 3.10 * (1.0 - anneal) * gaussian_band(w, 555.0, 62.0) + 0.035
    elif mech == 3:
        a += 0.26
    elif mech == 4:
        a += 0.16 + 0.30 * gaussian_band(w, 625.0, 95.0)
    elif mech == 5:
        a += 0.010
    elif mech == 6:
        k = min(1.0, max(0.0, view_axis))
        a += (1.0 - k) * 1.95 * gaussian_band(w, 595.0, 62.0) \
            + k * 2.00 * gaussian_band(w, 470.0, 68.0)
    else:
        a += 0.022
    return a
