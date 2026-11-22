# -*- coding: utf-8 -*-
"""2D SDF 造型 / 光照 kit（CPU 黄金参考，纯标准库，零 GL）。

与 :mod:`world3d.engine.sdf2d_glsl` 是**同式同常数**的 CPU 侧实现：
CPU 版用于单测、黄金值计算与离线验证，GLSL 片段供片元着色器注入。
2026-11-22 从《谪仙 / Posterward》演示上提——上提前在演示里实测钉过的
四条教训（rim 双条件 / 边缘带内收 / 底光项 / 反转 smoothstep 陷阱）
都体现在函数语义里，见各函数 docstring 与演示 shader 注释。

用法::

    from world3d.engine.sdf2d import sd_cap2d, smin, spiral_band, edge_band

    d = sd_cap2d(0.5, 0.0, 0.0, 0.0, 1.0, 0.0, 0.5)   # -0.5（胶囊内）
    band = edge_band(-0.02)                            # 贴剪影的边缘带 ∈ [0, 1]

光照参考 :func:`shade_layer` 是《谪仙》三版迭代收敛的分层着色公式：
主光（左下暖）+ 逆光轮廓（朝光 × 近剪影**双条件**）+ 底光项 + 亮度系数。
"""
from __future__ import annotations

import math

__all__ = [
    'TAU', 'smin', 'sd_cap2d', 'spiral_band', 'edge_band', 'shade_layer',
]

TAU = 2.0 * math.pi


def smin(a: float, b: float, k: float) -> float:
    """多项式 smooth-min（IQ）：``mix(b, a, h) - k·h·(1-h)``，h 截到 [0,1]。

    与 ``min`` 的差别：两值接近时下探 ``-k/4``（``a == b`` 时精确），
    用于关节 / 裙袖的有机融合——硬 ``min`` 会把拟人造型拼成木偶。
    """
    h = 0.5 + 0.5 * (b - a) / k
    if h < 0.0:
        h = 0.0
    elif h > 1.0:
        h = 1.0
    return b * (1.0 - h) + a * h - k * h * (1.0 - h)


def sd_cap2d(px: float, py: float,
             ax: float, ay: float, bx: float, by: float,
             r: float) -> float:
    """2D 胶囊 SDF：点到线段 [a, b] 的距离减半径 ``r``。

    负值在胶囊内。这是分层拟人（四肢 / 裙袖 / 飘带带宽）的基础原语。
    """
    pax, pay = px - ax, py - ay
    bax, bay = bx - ax, by - ay
    bb = bax * bax + bay * bay
    h = (pax * bax + pay * bay) / bb if bb > 1e-12 else 0.0
    if h < 0.0:
        h = 0.0
    elif h > 1.0:
        h = 1.0
    dx, dy = pax - bax * h, pay - bay * h
    return math.hypot(dx, dy) - r


def spiral_band(px: float, py: float, b: float, w: float) -> float:
    """阿基米德螺线带 SDF：``|r − b·(θ + 2πk)| − w`` 取最近圈。

    经典云纹 / 祥云卷的核心原语。**珠链 smin 近似出不了螺旋感**（实测），
    螺旋必须用本式的"取最近圈距离"。精确螺旋 SDF 不存在，此为工程近似
    （来源：sylvain69780《Arithmetic spirals and Helix SDF》2023-03-12；
    域重复套路见 iquilezles.org/articles/distfunctions）。

    ``b`` 是螺距（每转一圈半径增量），``w`` 是带宽的一半。
    调用方自行裁剪显示圈数（如 ``max(d, r - r_max)``）。
    """
    r = math.hypot(px, py)
    if r < 1e-6:
        r = 1e-6
    a = math.atan2(py, px)
    k = math.floor((r / b - a) / TAU + 0.5)
    dr = abs(r - b * (a + TAU * k))
    return dr - w


def edge_band(d: float, lo: float = -0.055, hi: float = -0.006) -> float:
    """贴剪影的边缘带 ∈ [0, 1]：``smoothstep(lo, hi, d)``（lo < hi，**不反转**）。

    三条实测教训钉在这里：
      1. 带要从**内侧**收紧（lo/hi 都是负的，SDF 内部为负）——
         写成 ``smoothstep(0.055, 0.006, d)`` 这种反转形式，会对一切
         ``d < hi`` 的内部点恒为 1，rim 糊满整个形状内部；
      2. ``d > hi``（含剪影外侧近邻）也是 1——轮廓光允许溢出半像素宽的
         抗锯齿边，宿主用 ``smoothstep(0.012, 0.002, d)`` 收口；
      3. rim 光必须 **edge_band × 朝光项** 双条件（见 :func:`shade_layer`），
         单用 ``1 − dot(n, L)`` 会让整个背光面命中。
    """
    t = (d - lo) / (hi - lo)
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    return t * t * (3.0 - 2.0 * t)


def shade_layer(d: float, nx: float, ny: float,
                base: tuple[float, float, float],
                rim_col: tuple[float, float, float],
                rim_amt: float, luma: float,
                key_dir: tuple[float, float] = (-0.55, -0.75),
                sun_dir: tuple[float, float] = (0.45, 0.75),
                key_lo: float = 0.30, key_gain: float = 0.42,
                fill: float = 0.16) -> tuple[float, float, float]:
    """分层着色黄金参考：《谪仙》三版迭代收敛的公式。

    ``d`` 是该层 SDF 值，``(nx, ny)`` 是其梯度（伪法线，单位向量）。

    - **主光**：左下暖（低角度仰拍的"地面余光"）``key_lo + key_gain·max(dot(n,key),0)``；
      全量 key 会把深色主色洗成奶白（第二版踩过）。
    - **逆光轮廓**：``pow(max(dot(n,sun),0),3) × edge_band(d) × rim_amt``——
      "朝光 + 近剪影"双条件，缺一不可（第三 / 五版各踩过一半）。
    - **底光项** ``fill``：与方向无关，强逆光造型的剪影防全黑保险
      （与 crystalward 折射材质的结论相互独立地二次验证）。
    """
    kl = math.hypot(*key_dir)
    sl = math.hypot(*sun_dir)
    kx, ky = key_dir[0] / kl, key_dir[1] / kl
    sx, sy = sun_dir[0] / sl, sun_dir[1] / sl
    key = key_lo + key_gain * max(nx * kx + ny * ky, 0.0)
    back = max(nx * sx + ny * sy, 0.0) ** 3
    band = edge_band(d)
    out = []
    for i in range(3):
        c = base[i] * (key + fill) + rim_col[i] * back * band * rim_amt
        c *= luma
        # 边缘收口：|d| 从 0.012 收到 0.002（反转 smoothstep，轮廓外快速归零）
        t = (d - 0.012) / (0.002 - 0.012)
        if t < 0.0:
            t = 0.0
        elif t > 1.0:
            t = 1.0
        c *= t * t * (3.0 - 2.0 * t)
        out.append(max(c, 0.0))
    return tuple(out)
