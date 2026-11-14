# -*- coding: utf-8 -*-
"""可注入的 GLSL 片段：光谱渲染 / 晶体致色（``#version 330 core``）。

与 ``engine/spectrum.py`` 是**同式同常数**的 GPU 侧实现：CPU 版用于单测与
离线计算，GLSL 片段用于任何需要按波长积分的片元着色器。两者都由
2026-11-14 从《晶极 / Crystalward》演示上提，演示本体保持自包含快照。

用法（片段不含 ``#version``，拼进宿主 shader 的函数区即可）::

    from world3d.engine.spectral_glsl import spectral_glsl

    FRAGMENT = '''#version 330 core
    ...宿主 uniforms / 其它函数...
    ''' + spectral_glsl('cw_') + '''
    void main() { vec3 c = cw_xyz2rgb(cw_cieXYZ(550.0)); }
    '''

加前缀是为了在已有同名函数的大 shader 里避免重定义（与
``engine/volumetrics.py`` 的 ``noise3_glsl(fn)`` 同一套做法）。
片段自带 ``SPECTRAL_PI`` 常量，不依赖宿主提供 ``PI``。
"""
import re

__all__ = ['SPECTRAL_GLSL', 'SPECTRAL_GLSL_FUNCS', 'spectral_glsl']

#: 会被 ``spectral_glsl(prefix)`` 一并重命名的函数名（定义 + 调用）
SPECTRAL_GLSL_FUNCS = (
    'pgauss', 'cieXYZ', 'xyz2rgb', 'band',
    'beerLambert', 'thinFilmDelta', 'thinFilmInterference',
    'braggSnellPeak', 'braggIntensity',
    'cauchyIOR', 'schlickFresnel',
)

SPECTRAL_GLSL = '''// ---- 光谱渲染片段（与 world3d.engine.spectrum 同式同常数）----
// CIE 1931 CMF：Wyman/Sloan/Shirley, JCGT 2(2), 2013 分段高斯拟合
const float SPECTRAL_PI = 3.14159265;

float pgauss(float x, float mu, float s1, float s2) {
    float t = (x - mu) * (x < mu ? 1.0 / s1 : 1.0 / s2);
    return exp(-0.5 * t * t);
}
vec3 cieXYZ(float w) {
    float x = 1.056 * pgauss(w, 599.8, 37.9, 31.0)
            + 0.362 * pgauss(w, 442.0, 16.0, 26.7)
            - 0.065 * pgauss(w, 501.1, 20.4, 26.2);
    float y = 0.821 * pgauss(w, 568.8, 46.9, 40.5)
            + 0.286 * pgauss(w, 530.9, 16.3, 31.1);
    float z = 1.217 * pgauss(w, 437.0, 11.8, 36.0)
            + 0.681 * pgauss(w, 459.0, 26.0, 13.8);
    return vec3(x, y, z);
}
vec3 xyz2rgb(vec3 c) {
    return vec3( 3.2406 * c.x - 1.5372 * c.y - 0.4986 * c.z,
                -0.9689 * c.x + 1.8758 * c.y + 0.0415 * c.z,
                 0.0557 * c.x - 0.2040 * c.y + 1.0570 * c.z);
}
float band(float w, float mu, float sigma) {
    float t = (w - mu) / sigma;
    return exp(-0.5 * t * t);
}
// Beer-Lambert：L 应为晶体内部真实光程
float beerLambert(float a, float L) { return exp(-a * L); }
// 薄膜干涉：Δ = 2·n·d·cosθ_t（nm）
float thinFilmDelta(float n, float d, float cosThetaT) {
    return 2.0 * n * d * cosThetaT;
}
// phaseFlip=1 表示只有一次 π 相移，相长条件 Δ=(k+½)λ
float thinFilmInterference(float w, float deltaNm, float phaseFlip) {
    float phase = 2.0 * SPECTRAL_PI * deltaNm / w + phaseFlip * SPECTRAL_PI;
    return 0.5 + 0.5 * cos(phase);
}
// 欧泊变彩：λ_peak = 2d·sqrt(n_eff² − sin²θ)
float braggSnellPeak(float d, float nEff, float sinTheta) {
    return 2.0 * d * sqrt(max(0.0, nEff * nEff - sinTheta * sinTheta));
}
float braggIntensity(float w, float peakNm, float widthNm) {
    float t = (w - peakNm) / widthNm;
    return exp(-t * t);
}
// Cauchy 正常色散，归一化到钠 D 线 589nm
float cauchyIOR(float nD, float B, float w) {
    return nD + B * (589.0 * 589.0 / (w * w) - 1.0);
}
float schlickFresnel(float f0, float ct) {
    return f0 + (1.0 - f0) * pow(1.0 - clamp(ct, 0.0, 1.0), 5.0);
}
'''


def spectral_glsl(prefix=''):
    """返回可注入的 GLSL 片段；``prefix`` 给所有函数名加命名空间。"""
    if not prefix:
        return SPECTRAL_GLSL
    out = SPECTRAL_GLSL
    for name in SPECTRAL_GLSL_FUNCS:
        out = re.sub(r'\b' + re.escape(name) + r'\b', prefix + name, out)
    return out
