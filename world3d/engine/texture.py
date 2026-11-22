# -*- coding: utf-8 -*-
"""贴图管线：颜色空间 / 通道打包 / 法线约定 / 显存账务 / GL 上传。

2026-11-22 依据《游戏贴图全链路实操手册》与本仓既有 proctex 管线补齐。
**分工**：``proctex`` 负责"程序化生成像素"，本模块负责"外部像素的正确落地"
（文件 / GLB 内嵌图 → GL 纹理）与"跨引擎口径的换算与账务"。

三条规范硬事实（来源见文末）：

1. **颜色空间按槽位分**：baseColor / emissive 是 sRGB（上传用
   ``GL_SRGB8_ALPHA8``，硬件采样时解码）；normal / metallicRoughness /
   occlusion 是线性（``GL_RGBA8``）。把线性数据误标 sRGB 会把 0.5 变成
   约 0.21（粗糙度整体塌掉）；反向误标则会把颜色洗亮——两种都是"看起来
   还能看"的静默错误，所以按 role 分格式是硬约束。
2. **通道打包**：glTF 的 MR 图是 G=粗糙 / B=金属 / R 可放 AO；UE 的 ORM 是
   R=AO / G=粗糙 / B=金属；Unity 的 Mask Map 是 R=金属 / G=AO / B=Detail /
   A=Smoothness(=1−粗糙)。同一份数据跨引擎必须重排，不能在原图上反复改。
3. **法线约定**：glTF / OpenGL 是 +Y（绿朝上），DirectX 是 −Y。转换只在
   上传时翻**一次** G 通道；引擎切线空间按 +Y 消费。

GL 部分与 GL 无关部分**分离在同一模块的两半**：上半段纯标准库（可 headless
单测，见 ``tests/test_texture.py``），下半段才 import pyglet/GL。

用法::

    from world3d.engine.texture import (upload, from_image_file,
                                        convert_packed, estimate_bytes)
    tex = from_image_file('wood_basecolor.png', role='base')     # sRGB 上传
    orm = convert_packed(mr_bytes, 'gltf_mr', 'orm')            # 通道重排
    mb = estimate_bytes(2048, 2048, 'bc7') / 1e6                # 显存账务

来源：
  - glTF 2.0 规范 §3.9（baseColor/emissive sRGB；MR/normal/occlusion 线性；
    occlusion 只影响间接光；normal scale / occlusion strength 标量）
  - Microsoft BCn 块字节数（BC1/BC4=8 B/块，BC3/BC5/BC6H/BC7=16 B/块）
  - Khronos ASTC（恒 16 B/块，4×4=8.00 bpp → 12×12=0.89 bpp）
  - Adobe Substance 3D Painter 纹理膨胀（Padding 公式 2×ceil(Res/256)）
"""
from __future__ import annotations

import io
import math

__all__ = [
    # 颜色空间
    'SRGB_ROLES', 'LINEAR_ROLES', 'role_is_srgb',
    'srgb_to_linear', 'linear_to_srgb',
    # 通道打包
    'PACK_LAYOUTS', 'unpack_packed', 'convert_packed',
    # 法线
    'flip_green', 'renormalize_normal', 'reconstruct_normal_z',
    # 账务
    'mip_levels', 'mip_chain_factor', 'bc_bytes', 'astc_bytes',
    'estimate_bytes', 'texel_density', 'padding_px', 'stretch_ratio',
    # GPU（需要 GL 上下文）
    'upload', 'from_pixels', 'from_image_file', 'from_image_bytes',
    'from_gltf_texture', 'material_from_gltf',
]

# ---------------------------------------------------------------------------
# 一、纯 CPU：颜色空间
# ---------------------------------------------------------------------------
#: 按 sRGB 传输函数编码的槽位（其余全部按线性处理）
SRGB_ROLES = frozenset({'base', 'basecolor', 'emissive', 'albedo'})
#: 明确要求线性的数据槽位
LINEAR_ROLES = frozenset({'normal', 'mr', 'metallicroughness', 'orm', 'mask',
                          'occlusion', 'ao', 'roughness', 'metallic', 'height'})


def role_is_srgb(role: str) -> bool:
    """槽位是否按 sRGB 编码（未知槽位按线性——数据图误标 sRGB 更危险）。"""
    return role.lower() in SRGB_ROLES


def srgb_to_linear(c: float) -> float:
    """sRGB 电光传输 → 线性光（精确分段式，非 2.2 近似）。"""
    if c <= 0.04045:
        return c / 12.92
    return ((c + 0.055) / 1.055) ** 2.4


def linear_to_srgb(c: float) -> float:
    """线性光 → sRGB 编码（精确分段式）。"""
    if c <= 0.0031308:
        return c * 12.92
    return 1.055 * (c ** (1.0 / 2.4)) - 0.055


# ---------------------------------------------------------------------------
# 二、纯 CPU：通道打包（glTF MR / UE ORM / Unity Mask Map）
# ---------------------------------------------------------------------------
PACK_LAYOUTS = {
    # 名称: (ao 通道, rough 通道, metal 通道, smooth 通道)
    'gltf_mr': (0, 1, 2, None),        # R=AO(可选) G=Rough B=Metal
    'orm':     (0, 1, 2, None),        # R=AO G=Rough B=Metal（与 glTF MR 同排布）
    'maskmap': (1, None, 0, 3),        # R=Metal G=AO B=Detail A=Smooth
}


def _px(data, i):
    return data[i], data[i + 1], data[i + 2], data[i + 3]


def unpack_packed(rgba, layout: str = 'orm', sample: int = 0):
    """取打包图的**单个像素**解包成物理量（HUD / 单测用）。

    返回 ``{'ao','roughness','metallic'}``（0..1 浮点；缺省通道为 1.0）。
    """
    layout = layout.lower()
    if layout not in PACK_LAYOUTS:
        raise ValueError(f'未知打包排布: {layout}（可选 {sorted(PACK_LAYOUTS)}）')
    ao_c, rough_c, metal_c, smooth_c = PACK_LAYOUTS[layout]
    r, g, b, a = _px(rgba, sample * 4)
    out = {'ao': 1.0, 'roughness': 1.0, 'metallic': 1.0}
    ch = (r, g, b, a)
    if ao_c is not None:
        out['ao'] = ch[ao_c] / 255.0
    if rough_c is not None:
        out['roughness'] = ch[rough_c] / 255.0
    elif smooth_c is not None:
        out['roughness'] = 1.0 - ch[smooth_c] / 255.0
    if metal_c is not None:
        out['metallic'] = ch[metal_c] / 255.0
    return out


def convert_packed(rgba, src: str, dst: str):
    """整图通道重排（``src``/``dst`` ∈ :data:`PACK_LAYOUTS`）。返回 RGBA bytes。

    语义缺失的通道按规范填白：例如 glTF MR → Mask Map 时没有 AO，
    AO 通道填 255（不休假、也不假装有）。
    """
    src, dst = src.lower(), dst.lower()
    if src not in PACK_LAYOUTS or dst not in PACK_LAYOUTS:
        raise ValueError(f'未知打包排布: {src!r} -> {dst!r}')
    s_ao, s_rough, s_metal, s_smooth = PACK_LAYOUTS[src]
    d_ao, d_rough, d_metal, d_smooth = PACK_LAYOUTS[dst]
    out = bytearray(len(rgba))
    for i in range(0, len(rgba), 4):
        r, g, b, a = rgba[i], rgba[i + 1], rgba[i + 2], rgba[i + 3]
        ch = (r, g, b, a)
        ao = ch[s_ao] if s_ao is not None else 255
        rough = ch[s_rough] if s_rough is not None else (
            255 - ch[s_smooth] if s_smooth is not None else 255)
        metal = ch[s_metal] if s_metal is not None else 255
        vals = [0, 0, 0, 255]
        if d_ao is not None:
            vals[d_ao] = ao
        if d_rough is not None:
            vals[d_rough] = rough
        elif d_smooth is not None:
            vals[d_smooth] = 255 - rough
        if d_metal is not None:
            vals[d_metal] = metal
        out[i:i + 4] = bytes(vals)
    return bytes(out)


# ---------------------------------------------------------------------------
# 三、纯 CPU：法线约定
# ---------------------------------------------------------------------------
def flip_green(rgba):
    """翻转 G 通道（DirectX(−Y) ↔ OpenGL(+Y)）。翻两次 = 原图，可作单测。"""
    out = bytearray(rgba)
    for i in range(1, len(out), 4):
        out[i] = 255 - out[i]
    return bytes(out)


def renormalize_normal(rgba, scale: float = 1.0):
    """XY 乘 ``scale`` 后重新归一化并编码（glTF normalTexture.scale 语义）。

    规范：先缩放 XY，再归一化——顺序反了会让 scale 在陡面上失真。
    用于 ``scale != 1`` 的上传期烘入，也用于 mip 生成后的重归一化
    （直接平均编码值会把法线化成 (0,0,1) 附近的灰色，细节"化掉"）。
    """
    out = bytearray(len(rgba))
    for i in range(0, len(rgba), 4):
        x = (rgba[i] / 255.0) * 2.0 - 1.0
        y = (rgba[i + 1] / 255.0) * 2.0 - 1.0
        z = (rgba[i + 2] / 255.0) * 2.0 - 1.0
        x *= scale
        y *= scale
        ln = math.sqrt(x * x + y * y + z * z) or 1.0
        out[i] = int(max(0, min(255, round((x / ln * 0.5 + 0.5) * 255))))
        out[i + 1] = int(max(0, min(255, round((y / ln * 0.5 + 0.5) * 255))))
        out[i + 2] = int(max(0, min(255, round((z / ln * 0.5 + 0.5) * 255))))
        out[i + 3] = 255
    return bytes(out)


def reconstruct_normal_z(rgba):
    """只保留 XY、Z 由 ``sqrt(1−x²−y²)`` 重建（BC5 双通道法线的 CPU 侧等价）。"""
    out = bytearray(len(rgba))
    for i in range(0, len(rgba), 4):
        x = (rgba[i] / 255.0) * 2.0 - 1.0
        y = (rgba[i + 1] / 255.0) * 2.0 - 1.0
        z2 = max(0.0, 1.0 - x * x - y * y)
        out[i] = rgba[i]
        out[i + 1] = rgba[i + 1]
        out[i + 2] = int(round((math.sqrt(z2) * 0.5 + 0.5) * 255))
        out[i + 3] = 255
    return bytes(out)


# ---------------------------------------------------------------------------
# 四、纯 CPU：账务（mip / BCn / ASTC / 纹素密度 / padding）
# ---------------------------------------------------------------------------
def mip_levels(width: int, height: int) -> int:
    """完整 mip 链的级数（含 Level0，降到 1×1）。"""
    return int(math.floor(math.log2(max(width, height, 1)))) + 1


def mip_chain_factor() -> float:
    """完整 mip 链相对 Level0 的像素倍数：1 + 1/4 + 1/16 + … = 4/3。"""
    return 4.0 / 3.0


_BC_BYTES = {'bc1': 8, 'bc4': 8, 'bc3': 16, 'bc5': 16, 'bc6h': 16, 'bc7': 16}


def bc_bytes(width: int, height: int, fmt: str = 'bc7') -> int:
    """BCn 压缩后的字节数（4×4 纹素一块；BC1/BC4 8 B，其余 16 B）。"""
    fmt = fmt.lower()
    if fmt not in _BC_BYTES:
        raise ValueError(f'未知 BC 格式: {fmt}（可选 {sorted(_BC_BYTES)}）')
    blocks = math.ceil(width / 4) * math.ceil(height / 4)
    return blocks * _BC_BYTES[fmt]


def astc_bytes(width: int, height: int, bx: int = 6, by: int = 6) -> int:
    """ASTC 压缩字节数（恒 16 B/块）。4×4=8.00 bpp … 12×12≈0.89 bpp。"""
    return math.ceil(width / bx) * math.ceil(height / by) * 16


def estimate_bytes(width: int, height: int, fmt: str = 'rgba8',
                   mips: bool = True) -> int:
    """单张纹理的字节估算（``fmt``: rgba8 / bc1 / bc3 / bc4 / bc5 / bc6h / bc7）。"""
    fmt = fmt.lower()
    base = (width * height * 4 if fmt == 'rgba8' else bc_bytes(width, height, fmt))
    return int(base * (mip_chain_factor() if mips else 1.0))


def texel_density(texture_px: int, object_meters: float,
                  uv_ratio: float = 1.0) -> float:
    """纹素密度 px/m：``分辨率 ÷ 实际尺寸 ÷ UV 占用比例``。

    角色/主武器 1024–2048、前景道具 1024、中景 512、移动端 256–512 px/m。
    """
    if object_meters <= 0 or uv_ratio <= 0:
        raise ValueError('object_meters / uv_ratio 必须为正')
    return texture_px / object_meters / uv_ratio


def padding_px(resolution: int) -> int:
    """UV 岛 padding 推荐值：``max(2, 2×ceil(Res/256))`` px。

    2048²→16、1024²→8、512²→4、256²→2（Adobe 的 infinite padding 是上界做法）。
    """
    return max(2, 2 * math.ceil(resolution / 256.0))


def stretch_ratio(sides3, sides_uv) -> float:
    """逐三角形 UV 拉伸判据：3D 边长 / UV 边长 的 max/min 比。

    ``> 1.25`` 复查、``> 2.0`` 重展（手册经验阈值）。
    """
    if len(sides3) != 3 or len(sides_uv) != 3:
        raise ValueError('需要 3 条边的长度')
    ratios = [a / max(b, 1e-9) for a, b in zip(sides3, sides_uv)]
    lo = min(ratios)
    return (max(ratios) / lo) if lo > 0 else float('inf')


# ---------------------------------------------------------------------------
# 五、GPU：上传（以下需要 GL 上下文）
# ---------------------------------------------------------------------------
def _apply_sampler(tex, wrap='repeat', mips=True, aniso=8):
    """设 wrap / 过滤 / 各向异性（失败静默——各向异性是可选优化）。"""
    import ctypes

    from pyglet.gl import (GL_LINEAR, GL_LINEAR_MIPMAP_LINEAR,
                           GL_CLAMP_TO_EDGE, GL_REPEAT, GL_TEXTURE_2D,
                           GL_TEXTURE_MAG_FILTER, GL_TEXTURE_MIN_FILTER,
                           GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, glBindTexture,
                           glTexParameteri)
    wrap_gl = {'repeat': GL_REPEAT, 'clamp': GL_CLAMP_TO_EDGE,
               'clamp_to_edge': GL_CLAMP_TO_EDGE}.get(wrap, GL_REPEAT)
    glBindTexture(GL_TEXTURE_2D, tex.id)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, wrap_gl)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, wrap_gl)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_LINEAR)
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER,
                    GL_LINEAR_MIPMAP_LINEAR if mips else GL_LINEAR)
    if aniso and mips:
        # GL_TEXTURE_MAX_ANISOTROPY_EXT（无扩展时 glTexParameterf 会被忽略/抛错）
        try:
            from pyglet.gl import glGetFloatv, glTexParameterf
            GL_MAX_ANISO = 0x84FF
            GL_MAX_ANISO_TEX = 0x84FE
            cap = ctypes.c_float(0.0)
            glGetFloatv(GL_MAX_ANISO, ctypes.byref(cap))
            if cap.value >= 2.0:
                glTexParameterf(GL_TEXTURE_2D, GL_MAX_ANISO_TEX,
                                min(float(aniso), cap.value))
        except Exception:                                   # noqa: BLE001
            pass


def upload(width, height, rgba, role='base', wrap='repeat', mips=True,
           aniso=8, normal_scale=1.0, flip_g=False):
    """把 RGBA 字节上传成 GL 纹理（按 role 选 sRGB / 线性内部格式）。

    - ``role`` 决定颜色空间：base/emissive → ``GL_SRGB8_ALPHA8``，
      其余 → ``GL_RGBA8``（符合 glTF 规范）；
    - ``mips=True`` 生成完整 mip 链并设三线性过滤（远景不闪）；
    - ``normal_scale`` / ``flip_g`` 仅对 ``role='normal'`` 生效：
      XY 缩放后归一化（规范顺序）、G 通道翻转（DirectX −Y → OpenGL +Y）。

    与 :func:`proctex.texture` 同样的坑：创建纹理会占用**当前激活的纹理单元**
    ，渲染中途调用会冲掉已有绑定——这里保存/恢复激活单元与绑定。
    """
    import ctypes

    from pyglet.gl import (GL_ACTIVE_TEXTURE, GL_RGBA, GL_SRGB8_ALPHA8,
                           GL_TEXTURE_2D, GL_TEXTURE_BINDING_2D, GL_UNSIGNED_BYTE,
                           GLint, glActiveTexture, glBindTexture, glGenerateMipmap,
                           glGetIntegerv, glTexImage2D)
    from pyglet.image import Texture

    data = bytes(rgba)
    if len(data) != width * height * 4:
        raise ValueError(f'像素数据长度不符: {len(data)} != {width}*{height}*4')
    if role.lower() == 'normal':
        if flip_g:
            data = flip_green(data)
        if abs(normal_scale - 1.0) > 1e-6:
            data = renormalize_normal(data, normal_scale)

    internal = GL_SRGB8_ALPHA8 if role_is_srgb(role) else GL_RGBA

    active, bound = GLint(), GLint()
    glGetIntegerv(GL_ACTIVE_TEXTURE, ctypes.byref(active))
    glGetIntegerv(GL_TEXTURE_BINDING_2D, ctypes.byref(bound))
    try:
        tex = Texture.create(width, height, internalformat=internal,
                             fmt=GL_RGBA)
        glBindTexture(GL_TEXTURE_2D, tex.id)
        glTexImage2D(GL_TEXTURE_2D, 0, internal, width, height, 0, GL_RGBA,
                     GL_UNSIGNED_BYTE, data)
        if mips:
            glGenerateMipmap(GL_TEXTURE_2D)
        _apply_sampler(tex, wrap=wrap, mips=mips, aniso=aniso)
    finally:
        glActiveTexture(active.value)
        glBindTexture(GL_TEXTURE_2D, bound.value)
    return tex


def from_pixels(width, height, rgba, role='base', **kwargs):
    """语义别名：直接给像素字节（proctex 产物 / 自造图走这里）。"""
    return upload(width, height, rgba, role=role, **kwargs)


def _image_to_rgba(img):
    """pyglet ImageData → (w, h, RGBA bytes)（兼容下载/内嵌的任意尺寸）。"""
    img = img.get_image_data()
    w, h = img.width, img.height
    return w, h, img.get_data('RGBA', img.pitch)


def from_image_file(path, role='base', **kwargs):
    """从图片文件加载（PNG/JPEG…）并按 role 上传成 GL 纹理。"""
    import pyglet
    w, h, rgba = _image_to_rgba(pyglet.image.load(path))
    return upload(w, h, rgba, role=role, **kwargs)


def from_image_bytes(data, ext='.png', role='base', **kwargs):
    """从内存字节加载（GLB 内嵌图 / data URI）。``ext`` 用于挑解码器。"""
    import pyglet
    buf = io.BytesIO(data)
    depth = 0
    while True:
        try:
            img = pyglet.image.load(f'image_{depth}{ext}', file=buf)
            break
        except Exception:                                    # noqa: BLE001
            if depth >= 2:
                raise
            depth += 1
    w, h, rgba = _image_to_rgba(img)
    return upload(w, h, rgba, role=role, **kwargs)


#: GLB/glTF material 槽位 → (image role, 是否 sRGB)
_GLTF_SLOTS = {
    'baseColorTexture': ('base', True),
    'metallicRoughnessTexture': ('mr', False),
    'normalTexture': ('normal', False),
    'occlusionTexture': ('occlusion', False),
    'emissiveTexture': ('emissive', True),
}

_GLTF_TEX_CACHE = {}


def from_gltf_texture(gltf, texture_index, role='base', **kwargs):
    """glTF ``textures[i]`` → GL 纹理（含 sampler wrap / normal scale 语义）。"""
    if texture_index is None:
        return None
    key = (id(gltf), int(texture_index), role)
    if key in _GLTF_TEX_CACHE:
        return _GLTF_TEX_CACHE[key]
    src, sampler = gltf.texture_source(texture_index)
    ext = '.png'
    mime = gltf.image_mime(src)
    if 'jpeg' in mime or 'jpg' in mime:
        ext = '.jpg'
    data = gltf.image_bytes(src)
    wrap = 'clamp' if sampler.get('wrapS') == 33071 else 'repeat'
    tex = from_image_bytes(data, ext=ext, role=role, wrap=wrap, **kwargs)
    _GLTF_TEX_CACHE[key] = tex
    return tex


def material_from_gltf(gltf, index, normal_y='gl'):
    """glTF 材质 → 带贴图槽的 :class:`~engine.material.Material`。

    与 :meth:`GLTF.material` 的区别：会真正**上传**贴图（需要 GL 上下文），
    并把 ``normalTexture.scale`` / ``occlusionTexture.strength`` 带进材质。
    ``normal_y='dx'`` 时在上传前翻 G 通道（DirectX 约定资产）。
    """
    from world3d.engine.material import Material
    if index is None or not (0 <= index < len(gltf.json.get('materials', []))):
        return Material(name='default')
    m = gltf.json['materials'][index]
    pbr = m.get('pbrMetallicRoughness', {})
    bc = pbr.get('baseColorFactor', [1, 1, 1, 1])
    em = m.get('emissiveFactor', [0, 0, 0])
    mat = Material(
        name=m.get('name', f'material_{index}'),
        base_color=(bc[0], bc[1], bc[2]),
        metallic=float(pbr.get('metallicFactor', 1.0)),
        roughness=float(pbr.get('roughnessFactor', 1.0)),
        emissive=(em[0], em[1], em[2]),
        alpha=float(bc[3]) if len(bc) > 3 else 1.0,
        alpha_mode=m.get('alphaMode', 'OPAQUE'),
        alpha_cutoff=float(m.get('alphaCutoff', 0.5)),
        double_sided=bool(m.get('doubleSided', False)))

    def _idx(slot):
        d = m.get(slot) or pbr.get(slot)
        return int(d['index']) if d and 'index' in d else None

    mat.base_tex = from_gltf_texture(gltf, _idx('baseColorTexture'), 'base')
    mat.mr_tex = from_gltf_texture(gltf, _idx('metallicRoughnessTexture'), 'mr')
    mat.occlusion_tex = from_gltf_texture(gltf, _idx('occlusionTexture'),
                                          'occlusion')
    mat.emissive_tex = from_gltf_texture(gltf, _idx('emissiveTexture'),
                                         'emissive')
    n_idx = _idx('normalTexture')
    if n_idx is not None:
        nd = m.get('normalTexture') or {}
        scale = float(nd.get('scale', 1.0))
        tex = from_gltf_texture(gltf, n_idx, 'normal',
                                normal_scale=scale,
                                flip_g=(normal_y.lower() == 'dx'))
        mat.normal_tex = tex
    od = m.get('occlusionTexture') or {}
    mat.occlusion_strength = float(od.get('strength', 1.0))
    return mat
