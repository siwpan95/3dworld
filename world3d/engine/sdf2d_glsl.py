# -*- coding: utf-8 -*-
"""可注入的 GLSL 片段：2D SDF 造型 / 光照 kit（``#version 330 core``）。

与 :mod:`world3d.engine.sdf2d` 是**同式同常数**的 GPU 侧实现（沿用
``engine/spectral_glsl.py`` 的双件套模式）。2026-11-22 从《谪仙 /
Posterward》演示上提。

用法（片段不含 ``#version``，拼进宿主 shader 的函数区即可）::

    from world3d.engine.sdf2d_glsl import sdf2d_glsl

    FRAGMENT = '''#version 330 core
    ...宿主 uniforms / 其它函数...
    ''' + sdf2d_glsl('s2_') + '''
    void main() { float d = s2_sdCap2(p, a, b, r); }
    '''

加前缀是为了在已有同名函数的大 shader 里避免重定义（与
``engine/spectral_glsl(prefix)``、``engine/volumetrics.noise3_glsl(fn)``
同一套做法）。片段自带 ``SDF2D_TAU``，不依赖宿主提供 ``TAU``/``PI``。

**语义要点**（在《谪仙》演示里实测钉过的坑，见 engine/sdf2d.py docstring）：
``s2_edgeBand`` 必须从内侧收紧（lo/hi 为负）；``s2_shadeLayer`` 的逆光是
"朝光 × 近剪影"双条件 + 无方向底光项——单用 ``1−dot(n,L)`` 会让整个背光面
命中、把主色洗成奶白。
"""
import re

__all__ = ['SDF2D_GLSL', 'SDF2D_GLSL_FUNCS', 'sdf2d_glsl']

#: 会被 ``sdf2d_glsl(prefix)`` 一并重命名的函数名（定义 + 调用）
SDF2D_GLSL_FUNCS = ('sdCap2', 'smin2', 'spiralBand2', 'edgeBand2', 'shadeLayer')

SDF2D_GLSL = '''// ---- 2D SDF 造型/光照片段（与 world3d.engine.sdf2d 同式同常数）----
const float SDF2D_TAU = 6.28318530718;

// 2D 胶囊：点到线段 [a,b] 距离 - r（分层拟人 / 飘带带宽的基础原语）
float sdCap2(vec2 p, vec2 a, vec2 b, float r) {
    vec2 pa = p - a, ba = b - a;
    float h = clamp(dot(pa, ba) / max(dot(ba, ba), 1e-12), 0.0, 1.0);
    return length(pa - ba * h) - r;
}

// 多项式 smooth-min（a == b 时精确下探 -k/4）
float smin2(float a, float b, float k) {
    float h = clamp(0.5 + 0.5 * (b - a) / k, 0.0, 1.0);
    return mix(b, a, h) - k * h * (1.0 - h);
}

// 阿基米德螺线带：|r - b*(a + TAU*k)| - w 取最近圈（祥云/云纹核心；
// 珠链 smin 近似出不了螺旋感——实测）。调用方自行 max(d, r - r_max) 裁圈数。
float spiralBand2(vec2 p, float b, float w) {
    float r = max(length(p), 1e-6);
    float a = atan(p.y, p.x);
    float k = floor((r / b - a) / SDF2D_TAU + 0.5);
    return abs(r - b * (a + SDF2D_TAU * k)) - w;
}

// 贴剪影的边缘带 ∈ [0,1]，默认从内侧收紧（lo/hi 为负！）。
// 反转形式 smoothstep(0.055, 0.006, d) 会对一切 d < hi 恒为 1，
// rim 糊满整个形状内部——Posterward 第五版踩过。
float edgeBand2(float d, float lo, float hi) {
    float t = clamp((d - lo) / (hi - lo), 0.0, 1.0);
    return t * t * (3.0 - 2.0 * t);
}

// 分层着色黄金参考：主光（左下暖）+ 逆光轮廓（朝光×近剪影双条件）+ 底光项。
// n 为该层 SDF 梯度（单位向量）。逐通道返回线性 RGB。
vec3 shadeLayer(float d, vec2 n, vec3 base, vec3 rimCol,
                float rimAmt, float luma,
                vec2 keyDir, vec2 sunDir,
                float keyLo, float keyGain, float fill) {
    float key = keyLo + keyGain * max(dot(n, normalize(keyDir)), 0.0);
    float back = pow(max(dot(n, normalize(sunDir)), 0.0), 3.0);
    float band = edgeBand2(d, -0.055, -0.006);
    vec3 col = base * (key + fill) + rimCol * back * band * rimAmt;
    col *= luma;
    col *= smoothstep(0.012, 0.002, d);          // 边缘收口（剪影外归零）
    return col;
}'''


def sdf2d_glsl(prefix: str = '') -> str:
    """返回带命名空间的 GLSL 片段（定义 + 调用一并重命名）。"""
    out = SDF2D_GLSL
    for fn in SDF2D_GLSL_FUNCS:
        out = re.sub(rf'\b{fn}\b', prefix + fn, out)
    return out
