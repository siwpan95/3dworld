# -*- coding: utf-8 -*-
"""pyglet 3D 引擎（3dworld 核心引擎抽取物）。

零业务依赖：只依赖 pyglet（数学用 pyglet.math，绘制用 pyglet.gl），
不含任何演出编排 / demo 场景内容。

分层（依赖只能自上而下，反向禁止）::

    app  ->  renderer / postfx  ->  mesh / material / shaders
                                ->  scene -> camera / frustum
    gltf  ->  mesh / material / scene
    mathkit / timeline / picking / physics / frustum / texproj：纯数学，可无窗口单测

``engine`` 同时是 3dworld 中 ``core/`` ``logic/`` ``presentation/`` 的
公共下沉层：原先散落在三层的通用件（四元数插值、时间轴、相机、HUD、
抓帧、主循环骨架）在这里有统一、可复用、可单测的实现。
"""

# 本值只作「源码直跑、未经安装」时的兜底：已安装时 ``world3d.__init__`` 走
# ``importlib.metadata.version('3dworld')``，以 pyproject 的 version 为准。
# 2026-11-23 与 pyproject 对齐（0.7.6 注记的「清单已到 0.7.3」已过期，实测 pyproject=0.9.6；
# 发布区门禁 release.version_mismatch 抓到两处不一致）。
__version__ = '0.9.6'


def _safe(name, factory):
    """延迟导入：GL 相关模块在无上下文环境下不应阻断 import engine。"""
    try:
        return factory()
    except Exception:            # pragma: no cover - 仅在缺 GL 上下文时触发
        return None


from world3d.engine.mathkit import (      # noqa: E402  纯数学，恒定可用
    clamp, lerp, smoothstep,
    quat_from_axis_angle, slerp, quat_to_mat4,
    look_at_matrix, mat4_from_trs, mat4_mul, mat4_inverse,
    normal_matrix, trs_decompose,
)
from world3d.engine.timeline import (     # noqa: E402
    Sampler, Channel, Timeline, PlaybackController,
)
from world3d.engine.frustum import Frustum, AABB, Sphere   # noqa: E402
from world3d.engine.greedy_mesh import layer_mesh, merge_rects   # noqa: E402  纯函数，无 GL
from world3d.engine.baked_mesh import unit_cube, unit_sphere      # noqa: E402  纯函数，无 GL
from world3d.engine.fsm import Machine, machine_from_keys        # noqa: E402  纯逻辑，无 GL
from world3d.engine.orchestration import Bus                     # noqa: E402  纯逻辑，无 GL
from world3d.engine.texproj import (                             # noqa: E402  纯数学，无 GL
    UvProjection, project_uv, uv_to_world, uv_for_faces, fit_projection,
    Atlas, TexWrap, wrap_uv, density_report, texel_scale,
)
from world3d.engine.spectrum import (                            # noqa: E402  纯标准库，无 GL
    cie_xyz, xyz_to_linear_srgb, spectral_basis, visible_spectrum,
    absorption_coefficient, thin_film_interference, bragg_snell_peak, cauchy_ior,
)
# ⚠️ 这里**只导出常量，不要导出 `spectral_glsl` 函数**：它与子模块
# `world3d.engine.spectral_glsl` 同名，一旦绑定进包命名空间就会把模块属性
# 遮蔽成函数，之后 `from world3d.engine import spectral_glsl` 拿到的是函数
# （全量回归 test_spectrum 实测踩过）。工厂函数请从子模块直接导入：
#     from world3d.engine.spectral_glsl import spectral_glsl
# 这与 `volumetrics.noise3_glsl` 不在包公共面里是同一套约定。
from world3d.engine.spectral_glsl import (                       # noqa: E402  GLSL 片段，无 GL
    SPECTRAL_GLSL, SPECTRAL_GLSL_FUNCS,
)
from world3d.engine.sdf2d import (                               # noqa: E402  纯标准库，无 GL
    smin, sd_cap2d, spiral_band, edge_band, shade_layer,
)
# ⚠️ 同 spectral_glsl 的遮蔽坑：工厂函数 `sdf2d_glsl` **不进包公共面**
# （与子模块 world3d.engine.sdf2d_glsl 同名会遮蔽模块）。请从子模块导入：
#     from world3d.engine.sdf2d_glsl import sdf2d_glsl
from world3d.engine.sdf2d_glsl import (                          # noqa: E402  GLSL 片段，无 GL
    SDF2D_GLSL, SDF2D_GLSL_FUNCS,
)
from world3d.engine.texture import (                             # noqa: E402  纯标准库（GL 部分延迟 import）
    srgb_to_linear, linear_to_srgb, role_is_srgb,
    unpack_packed, convert_packed, flip_green, renormalize_normal,
    reconstruct_normal_z, mip_levels, mip_chain_factor, bc_bytes, astc_bytes,
    estimate_bytes, texel_density, padding_px, stretch_ratio, PACK_LAYOUTS,
)

__all__ = [
    '__version__',
    'clamp', 'lerp', 'smoothstep',
    'quat_from_axis_angle', 'slerp', 'quat_to_mat4',
    'look_at_matrix', 'mat4_from_trs', 'mat4_mul', 'mat4_inverse',
    'normal_matrix', 'trs_decompose',
    'Sampler', 'Channel', 'Timeline', 'PlaybackController',
    'Frustum', 'AABB', 'Sphere',
    'layer_mesh', 'merge_rects',
    'unit_cube', 'unit_sphere',
    'Machine', 'machine_from_keys', 'Bus',
    'UvProjection', 'project_uv', 'uv_to_world', 'uv_for_faces', 'fit_projection',
    'Atlas', 'TexWrap', 'wrap_uv', 'density_report', 'texel_scale',
    'cie_xyz', 'xyz_to_linear_srgb', 'spectral_basis', 'visible_spectrum',
    'absorption_coefficient', 'thin_film_interference', 'bragg_snell_peak',
    'cauchy_ior', 'SPECTRAL_GLSL', 'SPECTRAL_GLSL_FUNCS',
    'smin', 'sd_cap2d', 'spiral_band', 'edge_band', 'shade_layer',
    'SDF2D_GLSL', 'SDF2D_GLSL_FUNCS',
    'srgb_to_linear', 'linear_to_srgb', 'role_is_srgb',
    'unpack_packed', 'convert_packed', 'flip_green', 'renormalize_normal',
    'reconstruct_normal_z', 'mip_levels', 'mip_chain_factor', 'bc_bytes',
    'astc_bytes', 'estimate_bytes', 'texel_density', 'padding_px',
    'stretch_ratio', 'PACK_LAYOUTS',
]
