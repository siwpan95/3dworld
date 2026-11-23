# -*- coding: utf-8 -*-
"""体积光柱（billboard）—— `render: "volumetric"` 的专用节点实现。

它做什么
--------
在一个位置竖一片**始终面向相机**的四边形，片元里用"水平向中心收、垂直向上淡"
的解析渐变做出光柱感。加法混合叠在场景上，配合 Bloom 就是"光穿过尘埃"。

它不做什么（诚实边界）
------------------
真体积光要射线步进 + 阴影贴图采样（`volumetrics` 的方案），那需要深度纹理和
每像素几十次采样。这里做的是**解析 billboard**：没有遮挡关系、没有体积厚度，
只在"光柱从光源往下打"这个特定构图下成立。够用，但不是通用解。

用法（scene JSON）::

    {"name": "shaft", "render": "volumetric",
     "params": {"x": 0, "y": 30, "z": -120, "height": 60, "width": 18,
                "color": [1.0, 0.86, 0.6], "intensity": 0.55, "tilt": 12}}
"""
from __future__ import annotations

import math

from pyglet.gl import (GL_BLEND, GL_CULL_FACE, GL_DEPTH_TEST, GL_ONE,
                       GL_ONE_MINUS_SRC_ALPHA, GL_SRC_ALPHA, GL_TRIANGLES,
                       glBlendFunc, glDepthMask, glDisable, glEnable)
from pyglet.graphics.shader import Shader, ShaderProgram

from world3d.engine.special import register, register_prepare

_SHAFT_VERT = '''#version 330 core
in vec3 position;
in vec2 uv;
out vec2 v_uv;

uniform WindowBlock { mat4 projection; mat4 view; } window;
uniform vec3 u_right;      // 相机右向量（billboard）
uniform vec3 u_up;
uniform vec3 u_center;
uniform vec2 u_size;       // (宽, 高)

void main() {
    // position.xy 是 [-0.5, 0.5] 的四边形，映射到 u_right/u_up 张成的平面
    vec3 p = u_center + u_right * (position.x * u_size.x)
                      + u_up * (position.y * u_size.y);
    v_uv = uv;
    gl_Position = window.projection * window.view * vec4(p, 1.0);
}'''

_SHAFT_FRAG = '''#version 330 core
in vec2 v_uv;
out vec4 final_colors;

uniform vec3  u_color;
uniform float u_intensity;
uniform float u_time;

void main() {
    // 水平：中间亮、两边收（平方衰减让边缘更软）
    float dx = (v_uv.x - 0.5) * 2.0;
    float horiz = pow(max(0.0, 1.0 - abs(dx)), 2.2);
    // 垂直：底亮顶暗（光从下往上散），再叠一点慢速噪声做出"尘埃流动"
    float vert = mix(0.15, 1.0, pow(1.0 - v_uv.y, 1.4));
    float flick = 0.82 + 0.18 * sin(u_time * 0.7 + v_uv.y * 9.0 + v_uv.x * 5.0);
    float a = horiz * vert * flick * u_intensity;
    final_colors = vec4(u_color * a, a);
}'''


class Shaft:
    """一片加法混合的光柱四边形。"""

    def __init__(self, width=18.0, height=60.0, color=(1.0, 0.86, 0.6),
                 intensity=0.55):
        self.program = ShaderProgram(Shader(_SHAFT_VERT, 'vertex'),
                                     Shader(_SHAFT_FRAG, 'fragment'))
        verts = [-0.5, -0.5, 0.0, 0.5, -0.5, 0.0,
                 0.5, 0.5, 0.0, -0.5, 0.5, 0.0]
        uvs = [0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0]
        # GL_QUADS 在 3.3 core profile 已移除 —— 必须用两个三角形
        self.vlist = self.program.vertex_list_indexed(
            4, GL_TRIANGLES, [0, 1, 2, 0, 2, 3],
            position=('f', verts), uv=('f', uvs))
        self.width = float(width)
        self.height = float(height)
        self.color = tuple(float(c) for c in color)
        self.intensity = float(intensity)

    def draw(self, time, eye, center):
        prog = self.program
        prog.use()
        # billboard 基：右 = 视线与世界上方的叉积，上 = 世界 Y
        fx, fz = float(eye[0]) - center[0], float(eye[2]) - center[2]
        L = math.sqrt(fx * fx + fz * fz) or 1.0
        right = (-fz / L, 0.0, fx / L)              # 视线在 XZ 平面的垂直方向
        up = (0.0, 1.0, 0.0)
        prog['u_right'] = right
        prog['u_up'] = up
        prog['u_center'] = tuple(float(v) for v in center)
        prog['u_size'] = (self.width, self.height)
        prog['u_color'] = self.color
        prog['u_intensity'] = self.intensity
        prog['u_time'] = float(time)

        glDepthMask(False)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE)            # 加法混合
        glDisable(GL_CULL_FACE)
        self.vlist.draw(GL_TRIANGLES)
        glEnable(GL_CULL_FACE)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)   # 恢复默认
        glDisable(GL_BLEND)
        glDepthMask(True)
        glEnable(GL_DEPTH_TEST)


@register_prepare('volumetric')
def _prepare(special):
    if special.impl is not None:
        return
    pr = special.params
    special.impl = Shaft(
        width=float(pr.get('width', 18.0)),
        height=float(pr.get('height', 60.0)),
        color=tuple(pr.get('color', (1.0, 0.86, 0.6))),
        intensity=float(pr.get('intensity', 0.55)))


@register('volumetric')
def _draw(special, camera, time, env=None):
    _prepare(special)
    pr = special.params
    cx = float(pr.get('x', 0.0))
    cy = float(pr.get('y', 30.0))
    cz = float(pr.get('z', 0.0))
    special.impl.draw(time, camera.position, (cx, cy, cz))


__all__ = ['Shaft']
