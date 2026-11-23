# -*- coding: utf-8 -*-
"""渲染器：把场景画进 MRT 目标，再跑后处理链输出到屏幕。

一帧的流程::

    1) 绑定到场景目标（COLOR0=HDR 颜色，COLOR1=视空间法线+线性深度）
    2) 天空 pass（先画，关深度写入，不参与 SSAO）
    3) 几何 pass：不透明（按材质分组） -> 半透明（按距离从远到近，关深度写入）
    4) SSAO（读 COLOR1） -> 盒式模糊
    5) Bloom（读 COLOR0） -> 金字塔 -> 合成前的 bloom 纹理
    6) 合成：HDR * AO + Bloom -> 曝光 -> tonemap -> 暗角 -> gamma -> 屏幕

两个容易踩的点:

- **WindowBlock 与渲染目标无关**：即使画到 FBO，``window.projection`` /
  ``window.view`` 仍然生效（它是全局 UBO），所以相机照常设这两个即可。
- **半透明必须最后画且关深度写入**：先画不透明保证深度正确，再按距离
  从远到近画半透明——顺序反了会看到后面的物体"透过"前面的。
"""
from pyglet.gl import (GL_BLEND, GL_DEPTH_TEST, GL_ONE_MINUS_SRC_ALPHA,
                       GL_SRC_ALPHA, GL_TRIANGLES, glBlendFunc, glDepthMask,
                       glDisable, glEnable)
from pyglet.math import Mat4, Vec3

from world3d.engine.mathkit import mat4_to_Mat4
from world3d.engine.postfx import FullscreenQuad, PostChain, PostSettings, bind_screen
from world3d.engine.shaders import get
from world3d.engine.targets import RenderTarget
from world3d.engine.scene import Scene

__all__ = ['Renderer', 'PointLight']

PointLight = tuple      # (position(x,y,z), color(r,g,b))


class Renderer:
    """前向 PBR 渲染器 + 后处理链。"""

    MAX_POINT_LIGHTS = 4
    DEFAULT_POINT_RADIUS = 30.0

    def __init__(self, width, height, environment=None, post_settings=None,
                 quad=None):
        from world3d.engine.material import default_textures
        # 默认贴图（白/法线/黑）要赶在任何绑定之前建好：懒创建会撞上
        # "pyglet 建纹理时冲掉当前激活单元绑定"的坑（见 targets 文档）
        default_textures()
        self.width, self.height = int(width), int(height)
        self.environment = environment
        self.quad = quad or FullscreenQuad()
        self.post = PostChain(self.width, self.height, quad=self.quad,
                              settings=post_settings or PostSettings())
        # depth 用 texture 而非 renderbuffer：景深（0.9.3）与体积雾都要采样它。
        # renderbuffer 不可采样 —— 首版用默认值，dof 直接拿不到深度。
        self.scene_target = RenderTarget(self.width, self.height, color_count=2,
                                         depth_attachment='texture')
        self.point_lights = []
        self._vp_prev = None
        self.programs = {}
        self.stats = {'draw_calls': 0, 'triangles': 0, 'visible': 0,
                      'culled': 0, 'instances': 0}
        self.sort_transparent = True
        # 顺序无关透明（0.9.5）：透明物走 WBOIT 累积。
        # **默认关**：OIT 的合成结果仍是灰白（见 CHANGELOG 0.9.5 的 Known issue），
        # 而普通 alpha 混合在修好 wboit 的 uniform 名后已经正确 —— 默认走它更安全。
        self.use_oit = False
        # 阴影（0.9.7）：单级 shadow map。级联（csm 的 n>1）是下一步。
        # 默认关：shadow map 生成正常（37.88% 有几何）但 pbr 采样后画面无变化，
        # 见 CHANGELOG「阴影」条的 Known issue。等采样通了再默认开。
        self.use_shadow = False
        self._shadow = None
        self._oit = None

    # ---- 着色器 ----
    def program(self, name):
        if name not in self.programs:
            self.programs[name] = get(name)
        return self.programs[name]

    # ---- 尺寸 ----
    def resize(self, width, height):
        w, h = int(width), int(height)
        if w == self.width and h == self.height:
            return False
        self.width, self.height = w, h
        self.scene_target.resize(w, h)
        self.post.resize(w, h)
        return True

    # ---- 灯光 ----
    def set_point_lights(self, lights):
        """最多 4 盏点光。每项 ``(pos, col)`` 或 ``(pos, col, radius)``。

        ``radius`` 是影响半径（米）：光在 r 处平滑归零（0.9.2 起）。缺省用
        ``DEFAULT_POINT_RADIUS``。此前的实现是纯 1/d²，光会泄漏到很远 ——
        洞窟里一支火把能照亮整条走廊，不物理。
        """
        self.point_lights = list(lights)[:self.MAX_POINT_LIGHTS]
        return self

    def _apply_lights(self, program):
        program['uPointCount'] = len(self.point_lights)
        for i in range(self.MAX_POINT_LIGHTS):
            if i < len(self.point_lights):
                item = self.point_lights[i]
                pos, col = item[0], item[1]
                radius = item[2] if len(item) > 2 else self.DEFAULT_POINT_RADIUS
                program[f'uPointPos{i}'] = Vec3(*pos)
                program[f'uPointColor{i}'] = Vec3(*col)
                program[f'uPointRadius{i}'] = float(radius)
            else:
                program[f'uPointPos{i}'] = Vec3(0, 0, 0)
                program[f'uPointColor{i}'] = Vec3(0, 0, 0)
                program[f'uPointRadius{i}'] = 1.0

    # ---- 一帧 ----
    def render(self, camera, scene, aspect=None, window=None, pre_post=None,
               time=0.0):
        """渲染一帧到屏幕。返回统计字典。

        ``pre_post``：**在场景画完、后处理之前**调用的零参回调（2026-11-22 新增）。
        用途是"场景内的自定义绘制"——GPU 粒子、贴花、体积光柱这类不走
        ``Mesh``/材质队列的东西。它们必须画进 scene_target、且在 Bloom/SSAO
        之前，否则加性光点不会被后处理照亮（画在 composite 之后就只是贴上去的死点）。
        """
        w, h = self.width, self.height
        aspect = aspect if aspect else (w / max(1.0, float(h)))

        # 相机矩阵进 WindowBlock（画到 FBO 也走这一套）
        if window is not None:
            window.projection = camera.projection(aspect)
            window.view = camera.view_Mat4()

        # 专用节点：**必须在 bind FBO 之前**创建 GL 对象（VAO 不能在 FBO 内建）
        specials = getattr(scene, 'specials', ())
        if specials:
            from world3d.engine.special import prepare_special
            for sp in specials:
                if not prepare_special(sp):
                    import warnings
                    warnings.warn(f"专用节点 {sp.name!r} 的 kind={sp.kind!r} 未注册"
                                  f"（缺 engine/{sp.kind}.py 或未调用 register）", RuntimeWarning)

        target = self.scene_target
        target.bind()
        target.clear(color=(0.0, 0.0, 0.0, 1.0), depth=True)
        glEnable(GL_DEPTH_TEST)

        # 场景自带点光源时自动应用（0.9.2）：让 scene JSON 的 "lights" 生效
        scene_lights = getattr(scene, 'point_lights', None)
        if scene_lights:
            self.set_point_lights(scene_lights)

        self._draw_sky(camera, aspect)

        visible = scene.cull(camera.frustum(aspect))
        opaque, transparent = [], []
        for d in visible:
            mode = getattr(getattr(d, 'material', None), 'alpha_mode', 'OPAQUE')
            (transparent if mode == 'BLEND' else opaque).append(d)

        # ---- 阴影 pass（0.9.7）：先生成 shadow map，再画不透明物 ----
        if self.use_shadow and opaque:
            from world3d.engine.shadow import ShadowMap
            if self._shadow is None:
                self._shadow = ShadowMap(1024)
            aspect_now = float(self.width) / max(1.0, float(self.height))
            self._shadow.compute_vp(camera, aspect_now, self.environment.sun_dir)
            self._shadow.begin()
            self._shadow.render(scene, self.program('shadow'), camera)
            self._shadow.end()

        stats = self._draw_list(opaque, camera)
        oit_color = None
        if transparent and self.use_oit:
            # WBOIT：累积到自己的 MRT，再合成回**独立 target**
            # （合成回 scene_target 会 sampling 与 render 同一纹理 → 反馈循环）
            from world3d.engine import oit as _oit_mod
            from world3d.engine.oit import WBOIT
            # supported() 是**模块级函数**，不是 WBOIT 的类方法（首版写成
            # WBOIT.supported() 直接 AttributeError）
            if _oit_mod.supported():
                if self._oit is None:
                    self._oit = WBOIT(self.width, self.height)
                    self._oit_out = RenderTarget(self.width, self.height)
                self._oit.resize(self.width, self.height)
                self._oit.begin()
                self._draw_list(transparent, camera, force_program='wboit')
                self._oit.end()
                self._oit_out.bind()
                self._oit.composite(target.color[0], self.width, self.height)
                self._oit_out.unbind()
                oit_color = self._oit_out.color[0]
        if transparent and not self.use_oit:
            if self.sort_transparent:
                eye = camera.position
                transparent.sort(key=lambda d: -_dist2(d, eye))
            glDepthMask(False)
            glEnable(GL_BLEND)
            glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
            t = self._draw_list(transparent, camera)
            glDisable(GL_BLEND)
            stats['draw_calls'] += t['draw_calls']
            stats['triangles'] += t['triangles']
            glDepthMask(True)

        # 专用渲染节点（不走 pbr 的 water / sdf / volumetric 等）
        if specials:
            from world3d.engine.special import draw_special
            for sp in specials:
                draw_special(sp, camera, time, self.environment)

        # 场景内自定义绘制（粒子等）：必须在 target 解绑前 + 后处理之前
        if pre_post is not None:
            pre_post()

        target.unbind()

        # ---- 后处理 ----
        post = self.post
        ao_tex, bloom_tex = None, None
        # 景深（0.9.3）：先把深度线性化，再按 dof.py 生成的 GLSL 做散景 gather。
        # 结果替代 scene color 继续走 bloom/composite —— 顺序不能反，
        # 否则 bloom 是在"未虚化"的画面上算的。
        # OIT 生效时用合成后的纹理（它已经包含不透明场景 + 透明累积）
        scene_color = oit_color if oit_color is not None else target.color[0]
        _near = getattr(camera, 'near', 0.1)
        _far = getattr(camera, 'far', 400.0)
        # 景深与运动模糊共用同一张线性距离图（两个模块都明确要求别各画一张）
        lin = None
        if post.settings.dof_enabled or post.settings.mblur_enabled:
            lin = post.render_linear_depth(target.depth, _near, _far)
        if post.settings.dof_enabled:
            scene_color = post.render_dof(scene_color, lin)
        if post.settings.mblur_enabled and self._vp_prev is not None:
            vp_cur = camera.view_projection(aspect)
            scene_color = post.render_motionblur(
                scene_color, lin,
                camera.inverse_view_projection(aspect),
                self._vp_prev, camera.position)
            self._vp_prev = vp_cur
        elif post.settings.mblur_enabled:
            # 第一帧没有上一帧的矩阵，跳过并记下来
            self._vp_prev = camera.view_projection(aspect)
        if post.settings.ssao_enabled:
            ao_tex = post.render_ssao(
                target.color[1],
                camera.projection(aspect),                       # Mat4
                mat4_to_Mat4(camera.inverse_view_projection(aspect)))
        if post.settings.bloom_enabled:
            bloom_tex = post.render_bloom(scene_color)
        post.composite(scene_color, w, h, bloom_tex, ao_tex)

        stats.update(visible=len(visible),
                     culled=scene.stats.get('culled', 0))
        self.stats.update(stats)
        return stats

    # ---- 各个 pass ----
    def _draw_sky(self, camera, aspect):
        if self.environment is None or not getattr(self.environment, 'baked', False):
            return
        prog = self.program('sky')
        glDisable(GL_DEPTH_TEST)
        glDepthMask(False)
        prog.use()
        self.environment.apply_sky(prog,
                                   Mat4(*camera.inverse_view_projection(aspect)),
                                   camera.position)
        self.quad.draw(prog)
        glDepthMask(True)
        glEnable(GL_DEPTH_TEST)

    def _draw_list(self, drawables, camera, force_program=None):
        """画一批可绘制物（已按材质/透明度分好组）。

        材质相同的连续物体只应用一次材质（纹理单元是全局状态，相邻绘制
        之间没人动 3~7 号单元，重复 apply 是纯浪费——每帧几百次 GL 调用
        就是这么攒出来的）。矩阵上传的去重在 Mesh 内部做（比较上次上传值）。
        """
        stats = {'draw_calls': 0, 'triangles': 0, 'instances': 0}
        by_program = {}
        for d in drawables:
            # 按网格类型选程序（Mesh.PROGRAM_NAME：pbr / pbr_inst / pbr_skin …）
            name = force_program or getattr(d, 'PROGRAM_NAME', 'pbr')
            by_program.setdefault(name, []).append(d)
        for prog_name, items in by_program.items():
            prog = self.program(prog_name)
            prog.use()
            # `wboit` 是**纯合成型**着色器（只写累积/揭示两张图），没有 IBL/灯的
            # uniform。首版没排除它，`environment.apply()` 直接抛
            # "uIrradiance was not found"。
            if prog_name == 'wboit':
                for d in items:
                    d.draw(unit_start=0)
                    stats['draw_calls'] += 1
                continue
            # 环境（IBL 三张图 + 太阳）与灯光每帧设一次，物体间不用重复
            start = 0
            if self.environment is not None and getattr(self.environment, 'baked', False):
                start = self.environment.apply(prog, 0)
            else:
                prog['uSunDir'] = Vec3(0, 1, 0)
                prog['uSunColor'] = Vec3(0, 0, 0)
                prog['uIblIntensity'] = 0.0
                prog['uPrefilterMaxLod'] = 0.0
            prog['uCamPos'] = Vec3(*camera.position)
            # 阴影：纹理单元 8（0~3 给材质，留出余量）
            if self._shadow is not None and prog_name.startswith('pbr'):
                from world3d.engine.targets import bind_texture as _bt
                # 纹理单元 8 疑似被占（材质 0~3，其余 pass 也可能用），换到 4 验证
                _bt(4, self._shadow.texture)
                prog['uShadowMap'] = 4
                from world3d.engine.csm import mat4_as_Mat4
                prog['uLightVP'] = mat4_as_Mat4(self._shadow.vp)
                prog['uShadowEnabled'] = 1.0
                prog['uShadowBias'] = 0.0025
            elif prog_name.startswith('pbr'):
                prog['uShadowEnabled'] = 0.0
            # 高度雾（2026-11-23）：环境没设就 density=0，着色器整段跳过
            _env = self.environment
            prog['uFogDensity'] = float(getattr(_env, 'fog_density', 0.0))
            prog['uFogFalloff'] = float(getattr(_env, 'fog_falloff', 0.045))
            prog['uFogColor'] = Vec3(*getattr(_env, 'fog_color', (0.52, 0.56, 0.62)))
            prog['uFogBase'] = float(getattr(_env, 'fog_base', 0.0))
            self._apply_lights(prog)
            last_material = None
            for d in items:
                same_material = d.material is last_material
                d.draw(unit_start=start, skip_material=same_material)
                last_material = d.material
                stats['draw_calls'] += 1
                data = getattr(d, 'data', None)
                if data is not None:
                    n = data.triangle_count
                    cnt = getattr(d, 'count', 1) or 1
                    stats['triangles'] += n * cnt
                    if cnt > 1:
                        stats['instances'] += cnt
        return stats


def _dist2(drawable, eye):
    box = getattr(drawable, 'world_aabb', None)
    c = box.center if box is not None else (0.0, 0.0, 0.0)
    return ((c[0] - eye[0]) ** 2 + (c[1] - eye[1]) ** 2 + (c[2] - eye[2]) ** 2)
