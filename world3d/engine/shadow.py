# -*- coding: utf-8 -*-
"""阴影贴图（0.9.7，csm 的第一步）—— 单级 + 3x3 PCF。

为什么先做单级
-------------
`csm.py` 的三级级联数学是完整的（`csm_matrices` / `split_scheme` / `texel_snap`），
但"级联"要处理**接缝**（不同级的分辨率/精度在边界处突变），那是第二步。
先把"投影能落在地上"这一件事跑通，级联之后再加。

用 `csm_matrices(n=1)` 借它的**正交包围盒**（把视锥 8 个角点投到光源空间取 AABB），
这比自己手算 ortho 更可靠 —— 手算最容易犯的错是 near/far 卡掉一半阴影。

用法::

    sm = ShadowMap(1024)
    vp = sm.compute_vp(camera, aspect, light_dir)     # 光源视角矩阵
    sm.begin(); sm.render(scene, vp); sm.end()        # 渲深度
    # 之后 pbr 用 sm.texture 采样
"""
from __future__ import annotations

import math

from world3d.engine.camera import FlyCamera
from world3d.engine.frustum import AABB
from pyglet.gl import GL_VIEWPORT, GLint, glGetIntegerv

from world3d.engine.targets import RenderTarget


class ShadowMap:
    """单级 shadow map：一张深度纹理 + 一个正交光源矩阵。"""

    def __init__(self, size: int = 1024):
        self.size = int(size)
        # color_count=1 是"占位"：GL 要求至少一个 color attachment 才完整。
        # 真正用的是 depth（texture 模式才可采样）。
        self.rt = RenderTarget(self.size, self.size, color_count=1,
                               depth=True, depth_attachment='texture')
        self.vp = None

    # ---- 光源矩阵 ----
    def compute_vp(self, camera, aspect: float, light_dir, scene_aabb=None):
        """用主相机视锥的角点算光源正交矩阵。

        有 `scene_aabb` 时取**场景与视锥的交集**（更紧的 ortho = 更高的有效精度）；
        没有就退化成"罩住整个视锥"。
        """
        from world3d.engine.csm import csm_matrices
        z_far = float(getattr(camera, 'far', 400.0))
        z_near = max(0.1, float(getattr(camera, 'near', 0.1)))
        # 视锥太远时正交盒会大到精度不够；先截到 300m（可配）
        z_far = min(z_far, 300.0)
        tan_half = math.tan(math.radians(float(getattr(camera, 'fov', 60.0))) * 0.5)
        view = camera.view_Mat4()
        cascades = csm_matrices(view, z_near, z_far, tan_half, aspect,
                                light_dir, n=1, size=self.size)
        self.vp = cascades[0]['vp']          # 列主序 16 元组
        self.cascade = cascades[0]
        return self.vp

    # ---- 渲染深度 ----
    def begin(self):
        from pyglet.gl import GL_DEPTH_TEST, glEnable, glClear, GL_DEPTH_BUFFER_BIT
        from pyglet.gl import glViewport
        # **先存下原视口**：shadow pass 要把视口改成 1024x1024，
        # 不存不恢复的话，后续所有渲染都会在 1024x1024 的视口里画 640x360 的内容
        # —— 画面只画出一角，表现为"全黑/纯色"。这是本项目最后找到的一个坑。
        self._prev_viewport = (GLint * 4)()
        glGetIntegerv(GL_VIEWPORT, self._prev_viewport)
        self.rt.bind()
        glViewport(0, 0, self.size, self.size)
        glEnable(GL_DEPTH_TEST)
        glClear(GL_DEPTH_BUFFER_BIT)

    def end(self):
        self.rt.unbind()
        from pyglet.gl import glViewport
        v = self._prev_viewport
        glViewport(v[0], v[1], v[2], v[3])

    def render(self, scene, program, camera):
        """用 `shadow` program 把场景画进深度图。

        注意：**不设 `uCamPos`/雾/灯光** —— 这个 program 只写深度，
        设了反而会因为 uniform 不存在而抛错（wboit 那次就是这么挂的）。
        """
        from world3d.engine.csm import mat4_as_Mat4
        prog = program
        prog.use()
        prog['uLightVP'] = mat4_as_Mat4(self.vp)
        self._draw(scene.root, prog)
        return self

    def _draw(self, node, prog):
        """递归画所有带 mesh 的节点（不做剔除 —— 阴影 pass 宁多勿漏）。

        **`skip_material=True` 是关键**：否则 `Mesh.draw` 会调 `Material.apply()`，
        去设 `uBaseColor`/`uRoughness` 等 uniform —— 而 `shadow` program 没有这些，
        pyglet 直接抛异常；首版用 `except: pass` 吞掉，结果**一个 drawable 都没画进
        深度图**，深度恒为 1 → 全屏判为阴影 → 画面全黑。
        """
        d = getattr(node, 'drawable', None)
        if d is not None:
            # **必须临时换 program**：`Mesh.draw()` 里用的是 `self.program`
            # （每个 Mesh 在构建时就绑死了 pbr），外面 `prog.use()` 根本不起作用。
            # 首版就是这么错的：以为 use() 能覆盖，结果画的全是 pbr，深度图依旧空。
            old = d.program
            d.program = prog
            try:
                d.draw(unit_start=0, skip_material=True)
            finally:
                d.program = old
        for ch in getattr(node, 'children', ()):
            self._draw(ch, prog)

    @property
    def texture(self):
        return self.rt.depth

    def delete(self):
        self.rt.delete()
