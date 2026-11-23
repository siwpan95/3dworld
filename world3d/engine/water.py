# -*- coding: utf-8 -*-
"""Gerstner 水面 —— 顶点位移在 GPU，波浪参数来自 `logic/waves`。

自 `examples/water_waves.py` 上提（2026-11-23）：Gerstner 位移 + 菲涅尔天空反射 +
太阳碎金 + 白沫是一套通用视觉件，不只 demo 用，所以落到引擎侧。

为什么单独一个 program、不进 `shaders.SHADERS`
--------------------------------------------
水面不是"PBR 材质的一个参数"：它要 12 组波的方向/波数/角频率（数组 uniform），
还要按 uv 做离岸淡出。硬塞进 `pbr` 会让那个 shader 承载两种完全不同的光照模型。
所以它和 `particles` 一样：自己一套 program，由调用方在合适的趟里画。

**数组 uniform 的坑（绕了两圈，照抄 demo 的结论）**
------------------------------------------------
1. 别用 12 个独立 uniform（u_p0..u_p11）展开累加 —— 驱动会把末尾几项优化掉，
   `prog['u_p11']` 直接抛 "Uniform not found"。
2. 用数组 uniform 时，pyglet 的 `_introspect_uniforms` 会 `strip('[0]')`，
   所以 Python 侧键名是 `u_kd` / `u_amp`（**不带下标**），一次赋整份数据；
   写 `prog['u_kd[0]']` 会 KeyError。
3. 顶点着色器里固定循环 12 次、不做 `if (i >= count) break` —— 否则"振幅恒为 0
   的那组"同样会被优化掉。多算几次 sin/cos 的代价可以忽略。
"""
from __future__ import annotations

import math

from pyglet.gl import GL_TRIANGLES
from pyglet.graphics.shader import Shader, ShaderProgram

#: 着色器里的槽位数（与 WATER_VERT 的循环次数、pack_waves 的输出长度必须一致）
MAX_WAVES = 12

WATER_VERT = '''#version 330 core
in vec3 position;      // 基础平面：x/z 是世界坐标，y=0
in vec2 uv;            // uv.y 作为"离岸距离"，用来淡出短波细节
out vec3 v_world;
out vec3 v_normal;
out vec2 v_uv;
out vec3 v_view;

uniform WindowBlock { mat4 projection; mat4 view; } window;
uniform float u_time;
uniform vec4  u_kd[12];   // xyz = (dx*k, dz*k, k)，w = 角频率 ω（深水色散 √(gk)）
uniform float u_amp[12];  // 每波振幅

void main() {
    vec2 xz = position.xz;
    float h = 0.0;
    vec2 grad = vec2(0.0);
    for (int i = 0; i < 12; i++) {      // 固定 12 次：不 break，防驱动优化掉槽位
        vec3 kd = u_kd[i].xyz;
        float amp = u_amp[i];
        float phase = kd.x * xz.x + kd.y * xz.y - u_kd[i].w * u_time;
        h += amp * sin(phase);
        grad += amp * cos(phase) * kd.xy;
    }
    v_world = vec3(xz.x, h, xz.y);
    v_normal = normalize(vec3(-grad.x, 1.0, -grad.y));
    v_uv = uv;
    vec4 vp = window.view * vec4(v_world, 1.0);
    v_view = vp.xyz;
    gl_Position = window.projection * vp;
}'''

WATER_FRAG = '''#version 330 core
in vec3 v_world;
in vec3 v_normal;
in vec2 v_uv;
in vec3 v_view;
out vec4 final_colors;

uniform vec3  u_eye;
uniform vec3  u_sun_dir;
uniform vec3  u_deep;
uniform vec3  u_shallow;
uniform vec3  u_sky_top;
uniform vec3  u_sky_hz;
uniform float u_foam;

void main() {
    vec3 N = normalize(v_normal);
    vec3 V = normalize(u_eye - v_world);
    vec3 L = normalize(u_sun_dir);
    float ndv = max(dot(N, V), 0.0);

    // --- 菲涅尔：Schlick 近似 F0=0.02（水的垂直入射反射率）---
    float fres = 0.02 + 0.98 * pow(1.0 - ndv, 5.0);

    // --- 反射方向采样"天空"：地平线方向偏白，抬头方向偏蓝 ---
    vec3 R = reflect(-V, N);
    float up = clamp(R.y * 0.5 + 0.5, 0.0, 1.0);
    vec3 sky = mix(u_sky_hz, u_sky_top, pow(up, 0.65));

    // --- 水体颜色：视线越"贴水"越深，正上方看下去偏浅（深浅水色）---
    vec3 body = mix(u_deep, u_shallow, clamp(V.y * 1.35, 0.0, 1.0));

    // --- 太阳镜面高光（Blinn-Phong，非常尖，做出"阳光碎金"）---
    vec3 H = normalize(L + V);
    float spec = pow(max(dot(N, H), 0.0), 420.0) * 2.6
               + pow(max(dot(N, H), 0.0), 48.0) * 0.10;

    // --- 白沫：波峰越高越白，远处（uv.y 大）淡出，避免地平线变成白线。
    //     上限压到 0.5：全白会把画面糊成"冰川"，留一半水色反而更像白浪。
    float crest = smoothstep(0.90, 1.70, v_world.y);
    float foam = crest * u_foam * (1.0 - smoothstep(0.35, 0.85, v_uv.y));

    vec3 col = mix(body, sky, fres) + vec3(1.0, 0.96, 0.88) * spec;
    col = mix(col, vec3(0.86, 0.93, 0.97), min(foam * 0.72, 0.5));

    // --- 雾：远处融进天空地平线色，藏掉水面 plane 的边界 ---
    float fog = 1.0 - exp(-0.00035 * dot(v_world.xz, v_world.xz));
    col = mix(col, u_sky_hz, clamp(fog, 0.0, 1.0));

    // --- 色调映射 + gamma ---
    col = (col * (2.51 * col + 0.03)) / (col * (2.43 * col + 0.59) + 0.14);
    col = pow(clamp(col, 0.0, 1.0), vec3(1.0 / 2.2));
    final_colors = vec4(col, 1.0);
}'''


def pack_waves(waves):
    """`Wave` 列表 → (kd_flat, amps)。空槽补零，长度恒为 ``MAX_WAVES``。

    纯函数、零 GL：``tests/test_water.py`` 直接断言，不需要窗口。

    ``kd`` 是 12 个 4 元组（**不是**扁平 float 列表，见下方注释）；
    ``amps`` 是 12 个 float —— 槽位不足补 0（振幅 0 的波对 sin/cos 无贡献）。
    """
    kd, amps = [], []
    for i in range(MAX_WAVES):
        if i < len(waves):
            w = waves[i]
            k = 2.0 * math.pi / float(w.wavelength)
            # ⚠️ 必须按 **vec4 元组** 给，不能展开成扁平 float 列表：
            # pyglet 对 `vec4[12]` 的校验是 "12 个值"，传 48 个 float 会抛
            # AssertionError: Size of data (48) does not match ... uniform: 12。
            kd.append((w.direction[0] * k, w.direction[1] * k, k, float(w.omega)))
            amps.append(float(w.amplitude))
        else:
            kd.append((0.0, 0.0, 0.0, 0.0))
            amps.append(0.0)
    return kd, amps


def build_grid(size=200.0, segs=48, y=0.0):
    """正方形水面网格（XZ 平面），返回 (verts, uvs, indices)。

    uv.y=0 在近端、=1 在远端，着色器用它做"远处白沫淡出"。
    ``segs`` 建议 32~64：顶点数 (segs+1)² 平方增长，48 时 2401 顶点、索引 16 位够用。
    """
    n = int(segs)
    half = float(size) / 2.0
    verts, uvs, idx = [], [], []
    for r in range(n + 1):
        for c in range(n + 1):
            verts += [-half + size * c / n, float(y), -half + size * r / n]
            uvs += [c / n, r / n]
    for r in range(n):
        for c in range(n):
            i = r * (n + 1) + c
            idx += [i, i + 1, i + n + 1, i + 1, i + n + 2, i + n + 1]
    return verts, uvs, idx


class WaterPlane:
    """一块 Gerstner 水面。调用方负责在场景之后、后处理之前 `draw()`。

    用法::

        water = WaterPlane(waves, size=160.0, segs=48, y=2.0)
        # 每帧（相机/环境就绪后）：
        water.draw(time, camera.position, env)
    """

    def __init__(self, waves=(), size=200.0, segs=48, y=0.0,
                 deep=(0.010, 0.045, 0.075), shallow=(0.05, 0.18, 0.22),
                 foam=0.55):
        self.program = ShaderProgram(Shader(WATER_VERT, 'vertex'),
                                     Shader(WATER_FRAG, 'fragment'))
        verts, uvs, idx = build_grid(size, segs, y)
        self.vlist = self.program.vertex_list_indexed(
            len(verts) // 3, GL_TRIANGLES, idx,
            position=('f', verts), uv=('f', uvs))
        self.y = float(y)
        self.deep = tuple(deep)
        self.shallow = tuple(shallow)
        self.foam = float(foam)
        self.set_waves(waves)

    def set_waves(self, waves):
        """换一组波（预设过渡时逐帧调用也不会重建网格）。"""
        kd, amps = pack_waves(list(waves or ()))
        self.program.use()          # 必须先绑定，否则 uniform 静默失效
        self.program['u_kd'] = kd
        self.program['u_amp'] = amps
        self.waves = list(waves or ())

    def draw(self, time, eye, env=None):
        """画一帧。``env`` 用于取天空/太阳色（不传则用中性默认值）。"""
        prog = self.program
        prog.use()
        prog['u_time'] = float(time)
        prog['u_eye'] = tuple(float(v) for v in eye)
        prog['u_deep'] = self.deep
        prog['u_shallow'] = self.shallow
        prog['u_foam'] = self.foam
        if env is not None:
            prog['u_sun_dir'] = tuple(env.sun_dir)
            prog['u_sky_top'] = tuple(env.sky_zenith)
            prog['u_sky_hz'] = tuple(env.sky_horizon)
        else:
            prog['u_sun_dir'] = (0.3, 0.8, 0.2)
            prog['u_sky_top'] = (0.20, 0.42, 0.75)
            prog['u_sky_hz'] = (0.62, 0.76, 0.90)
        self.vlist.draw(GL_TRIANGLES)


__all__ = ['MAX_WAVES', 'WaterPlane', 'build_grid', 'pack_waves']


# ---------------------------------------------------------------- special --
from world3d.engine.special import register, register_prepare  # noqa: E402


@register_prepare('water')
def _prepare_water_special(special):
    """只创建 WaterPlane（会建 VAO），**必须在 FBO 未绑定**时调用。"""
    if special.impl is not None:
        return
    from world3d.logic.waves import scaled_preset
    pr = special.params
    waves = scaled_preset(int(pr.get('preset', 0)))[1]
    special.impl = WaterPlane(
        waves,
        size=float(pr.get('size', 200.0)),
        segs=int(pr.get('segs', 48)),
        y=float(pr.get('y', 0.0)),
        deep=tuple(pr.get('deep', (0.010, 0.045, 0.075))),
        shallow=tuple(pr.get('shallow', (0.05, 0.18, 0.22))),
        foam=float(pr.get('foam', 0.55)))


@register('water')
def _draw_water_special(special, camera, time, env=None):
    """scene JSON 里 ``{"render": "water", "params": {...}}`` 的绘制。"""
    _prepare_water_special(special)          # 兜底：漏调 prepare 也不会崩
    special.impl.draw(time, camera.position, env)
