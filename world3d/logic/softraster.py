# -*- coding: utf-8 -*-
"""CPU 软件光栅化器 —— 给「没有 GPU 也要出图」的场合兜底。

**定位：测试夹具与基线，不是渲染后端。**
三角面数量级几十到几百、分辨率 320×240 级别。不做 PBR、阴影、后处理；
只把四件容易做错的事做对：

1. **top-left 填充规则**（整数子像素 + 精确边界判定）——否则相邻三角形之间
   会出现 1px 缝或重复覆盖，而"缝"在基线哈希里会变成随机噪声；
2. **1/w 深度**（透视线性的量）——直接插值 z 是错的，在近处尤其明显；
3. **透视校正 UV**——插值 ``uv/w`` 与 ``1/w`` 再相除，而不是在屏幕空间线性插值；
4. **近平面裁剪**——相机穿过三角形时不裁会得到无穷大坐标与 NaN。

为什么不复用 GL：``tests/_glctx.py`` 已经证明「能建窗口 ≠ 能跑 GL」（GDI 会给
1.1 上下文），CI 的 runner 干脆没有 GPU。本模块只依赖 numpy，任何环境都能跑，
所以它可以当**视觉基线的像素源**，而 GL 路径只能当"看得见就顺便看看"。

坐标约定（与 3dworld 其余部分一致）：右手系、Y 上；相机看向 **-Z**，
``w_clip = -z_view``（正值 = 在相机前方），因此 ``1/w`` 越大越近。

实现口径（2026-12-02 调研，三条都来自公开资料而非拍脑袋）：

- 顶左规则 + 整数子像素：D3D/Vulkan 的 fill rule。浮点边函数在共享边上会抖，
  必须吸到 1/16 像素的整数格再比较（``abstracttui/three/raster.rs`` 的注释）；
- 透视校正：插值 ``Q/w`` 与 ``1/w`` 后相除（``jamielittle.uk`` 的推导）；
- 深度：投影后的 z 已是 ``a + b/z`` 形式，屏幕空间线性插值即正确
  （computergraphics.stackexchange 的说明）。
"""
from __future__ import annotations

import numpy as np

__all__ = ["Framebuffer", "perspective", "look_at", "transform", "render_mesh",
           "SoftRasterBudgetError", "MAX_PIXELS", "MAX_TRIANGLES", "SUBPIXEL"]

#: 子像素精度（1/16 像素）。边界判定用整数算，浮点会在共享边上抖。
SUBPIXEL = 16
_EPS = 1e-6

# ---------------------------------------------------------------- 预算 --
# 「这不是渲染后端」如果只写在 docstring 里，等于没写（见
# superengine/docs/quality/约束可执行口径.md）。这里把它变成**会抛错的预算**：
# 一旦有人拿它去画真实场景，立刻报错而不是让他等 30 秒再纳闷为什么这么慢。
#
# 阈值来自实测（本机 @SIWPAN，纯 Python + numpy，2026-12-02）：
#
#   320x240 /    2 三角   8 ms      640x480 / 968 三角   452 ms
#   320x240 /  128 三角  85 ms     1280x720 / 968 三角  1035 ms
#   320x240 /  968 三角 685 ms     320x240 / 4050 三角  3067 ms
#
# 也就是 **~0.7 ms/三角面**，且与分辨率基本无关（逐三角形的 numpy 小数组
# 开销主导）。预算取夹具的 10~40 倍余量，且不超过 ~3 秒。
MAX_PIXELS = 1920 * 1080
MAX_TRIANGLES = 4096


class SoftRasterBudgetError(RuntimeError):
    """超出夹具预算：说明有人把这条路径当渲染后端用了。"""


def _check_budget(fb: "Framebuffer", n_tris: int) -> None:
    px = fb.width * fb.height
    if px > MAX_PIXELS:
        raise SoftRasterBudgetError(
            f'软光栅夹具：帧缓冲 {fb.width}x{fb.height} = {px} 像素，'
            f'超过上限 {MAX_PIXELS}（1920x1080）。'
            f'这条路径是**测试夹具与像素基线**，不是渲染后端——成片请走 GPU 路径'
            f'（engine/renderer.py + engine/postfx.py）。')
    if n_tris > MAX_TRIANGLES:
        raise SoftRasterBudgetError(
            f'软光栅夹具：{n_tris} 个三角面，超过上限 {MAX_TRIANGLES}。'
            f'实测约 0.7 ms/三角面（纯 Python），{n_tris} 面要 '
            f'{n_tris * 0.7 / 1000:.1f} 秒——这不是夹具该干的事。'
            f'成片请走 GPU 路径。')


# --------------------------------------------------------------------------
# 矩阵
# --------------------------------------------------------------------------
def perspective(fov_deg: float, aspect: float, near: float, far: float) -> np.ndarray:
    """标准 OpenGL 透视投影（右手系，看向 -Z，NDC z ∈ [-1, 1]）。"""
    f = 1.0 / np.tan(np.radians(fov_deg) / 2.0)
    m = np.zeros((4, 4), dtype=np.float64)
    m[0, 0] = f / max(aspect, _EPS)
    m[1, 1] = f
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = (2.0 * far * near) / (near - far)
    m[3, 2] = -1.0
    return m


def look_at(eye, target, up=(0.0, 1.0, 0.0)) -> np.ndarray:
    """右手系视图矩阵（与 ``engine/mathkit.look_at_matrix`` 同约定）。"""
    e = np.asarray(eye, dtype=np.float64)
    t = np.asarray(target, dtype=np.float64)
    u = np.asarray(up, dtype=np.float64)
    f = t - e
    n = np.linalg.norm(f)
    if n < _EPS:
        raise ValueError("look_at: eye 与 target 重合")
    f = f / n
    s = np.cross(f, u)
    sn = np.linalg.norm(s)
    if sn < _EPS:
        raise ValueError("look_at: up 与视线平行")
    s = s / sn
    u2 = np.cross(s, f)
    m = np.eye(4, dtype=np.float64)
    m[0, :3], m[1, :3], m[2, :3] = s, u2, -f
    m[0, 3], m[1, 3], m[2, 3] = -s @ e, -u2 @ e, f @ e
    return m


def transform(positions, m) -> np.ndarray:
    """``(n,3)`` 点集乘 4×4 矩阵，返回 ``(n,3)``。"""
    p = np.asarray(positions, dtype=np.float64)
    ones = np.ones((p.shape[0], 1), dtype=np.float64)
    return (np.hstack([p, ones]) @ np.asarray(m, dtype=np.float64).T)[:, :3]


# --------------------------------------------------------------------------
# 帧缓冲
# --------------------------------------------------------------------------
class Framebuffer:
    """颜色 + 深度。深度存 ``1/w``（0 = 未覆盖），越大越近。"""

    def __init__(self, width: int, height: int, background=(0.05, 0.06, 0.08)):
        if width < 1 or height < 1:
            raise ValueError(f"帧缓冲尺寸必须为正：{width}x{height}")
        self.width = int(width)
        self.height = int(height)
        self.background = np.asarray(background, dtype=np.float32)[:3]
        self.color = np.empty((self.height, self.width, 3), dtype=np.float32)
        self.depth = np.zeros((self.height, self.width), dtype=np.float32)
        self.clear()

    def clear(self, background=None) -> "Framebuffer":
        if background is not None:
            self.background = np.asarray(background, dtype=np.float32)[:3]
        self.color[:] = self.background
        self.depth[:] = 0.0
        return self

    def coverage(self) -> int:
        """已写入的像素数（深度 > 0）。用于断言"该盖住的都盖住了"。"""
        return int(np.count_nonzero(self.depth))

    def to_uint8(self) -> np.ndarray:
        return np.clip(np.rint(self.color * 255.0), 0, 255).astype(np.uint8)


# --------------------------------------------------------------------------
# 光栅化
# --------------------------------------------------------------------------
def _orient2d(ax, ay, bx, by, px, py):
    """整数边函数（子像素单位）；与 y 向下的正面积绕序配套。"""
    return (bx - ax) * (py - ay) - (by - ay) * (px - ax)


def _is_top_left(ax, ay, bx, by) -> bool:
    """顶左规则：水平向右边是 top edge；向上的边是 left edge。

    约定与 ``raster.rs`` 注释一致（positive area + y-down）。不遵守它，
    相邻三角形共享边上的像素会被画两次或零次。
    """
    dx, dy = bx - ax, by - ay
    return (bool(dy == 0 and dx > 0)) or bool(dy < 0)


def _clip_near(clip: np.ndarray, attrs: np.ndarray, eps: float = 1e-5):
    """裁剪空间对近平面 ``z + w >= eps`` 做 Sutherland–Hodgman。

    返回 ``(clip_pts (k,4), attrs (k,d))``，k 为 0 或 >= 3。
    """
    n = clip.shape[0]
    dist = clip[:, 2] + clip[:, 3] - eps
    out_c, out_a = [], []
    for i in range(n):
        j = (i + 1) % n
        di, dj = dist[i], dist[j]
        if di >= 0:
            out_c.append(clip[i])
            out_a.append(attrs[i])
        if (di >= 0) != (dj >= 0):
            t = di / (di - dj)
            out_c.append(clip[i] + t * (clip[j] - clip[i]))
            out_a.append(attrs[i] + t * (attrs[j] - attrs[i]))
    if not out_c:
        return np.zeros((0, 4)), np.zeros((0, attrs.shape[1]))
    return np.asarray(out_c), np.asarray(out_a)


def _sample_texture(tex: np.ndarray, u: np.ndarray, v: np.ndarray,
                    wrap: bool) -> np.ndarray:
    """最近邻采样 ``(h,w,3)`` 纹理（夹具不需要各向异性/双线性）。"""
    h, w = tex.shape[:2]
    iu = (u * w).astype(np.int64)
    iv = (v * h).astype(np.int64)
    if wrap:
        iu, iv = np.mod(iu, w), np.mod(iv, h)
    else:
        iu, iv = np.clip(iu, 0, w - 1), np.clip(iv, 0, h - 1)
    return tex[iv, iu]


def render_mesh(fb: Framebuffer, positions, triangles, *, view_proj,
                uvs=None, texture=None, color=(0.85, 0.85, 0.9),
                light_dir=None, ambient: float = 0.25,
                two_sided: bool = True, wrap: bool = True,
                budget: bool = True) -> int:
    """把三角网格光栅化进 ``fb``，返回通过深度测试并写入的像素数。

    ``light_dir`` 给定时按**世界空间面法线**做 Lambert（``two_sided`` 取绝对值，
    用于薄片/地形这类双面几何）。夹具不做逐顶点平滑，见模块 docstring 的定位。

    ``budget=True``（默认）会在超预算时抛 ``SoftRasterBudgetError``——这是
    "不是渲染后端"这条约束的**可执行形态**。真要做大图（例如一次性生成大尺寸
    基线），显式传 ``budget=False`` 并在调用处说明原因。
    """
    pos = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
    tris = np.asarray(triangles, dtype=np.int64).reshape(-1, 3)
    if budget:
        _check_budget(fb, int(tris.shape[0]))
    if tris.size and (tris.min() < 0 or tris.max() >= pos.shape[0]):
        raise IndexError("triangles 引用了不存在的顶点")
    uv = None if uvs is None else np.asarray(uvs, dtype=np.float64).reshape(-1, 2)
    tex = None if texture is None else np.asarray(texture, dtype=np.float32)
    if tex is not None and (tex.ndim != 3 or tex.shape[2] < 3):
        raise ValueError(f"texture 必须是 (h,w,3+) 数组，收到 {tex.shape}")
    vp = np.asarray(view_proj, dtype=np.float64)

    ones = np.ones((pos.shape[0], 1), dtype=np.float64)
    clip_all = np.hstack([pos, ones]) @ vp.T

    light = None
    if light_dir is not None:
        light = np.asarray(light_dir, dtype=np.float64)
        norm = np.linalg.norm(light)
        if norm < _EPS:
            raise ValueError("light_dir 不能是零向量")
        light = light / norm

    base = np.asarray(color, dtype=np.float64)[:3]
    drawn = 0
    for tri in tris:
        shade = 1.0
        if light is not None:
            e1 = pos[tri[1]] - pos[tri[0]]
            e2 = pos[tri[2]] - pos[tri[0]]
            nrm = np.cross(e1, e2)
            nn = np.linalg.norm(nrm)
            if nn > _EPS:
                nrm = nrm / nn
                lam = float(nrm @ light)
                lam = abs(lam) if two_sided else max(0.0, lam)
                shade = ambient + (1.0 - ambient) * lam

        attrs = uv[tri] if uv is not None else np.zeros((3, 2), dtype=np.float64)
        c, a = _clip_near(clip_all[tri], attrs)
        if c.shape[0] < 3:
            continue
        # 裁出来的多边形按扇形三角化（凸多边形，凸裁剪结果必然凸）
        for k in range(1, c.shape[0] - 1):
            idx = [0, k, k + 1]
            drawn += _raster_one(fb, c[idx], a[idx], base, tex, wrap, shade)
    return drawn


def _raster_one(fb, clip, attrs, base, tex, wrap, shade) -> int:
    w = clip[:, 3]
    if np.any(w <= _EPS):
        return 0
    ndc = clip[:, :3] / w[:, None]
    sx = (ndc[:, 0] * 0.5 + 0.5) * fb.width
    sy = (1.0 - (ndc[:, 1] * 0.5 + 0.5)) * fb.height

    ix = np.rint(sx * SUBPIXEL).astype(np.int64)
    iy = np.rint(sy * SUBPIXEL).astype(np.int64)
    area = _orient2d(ix[0], iy[0], ix[1], iy[1], ix[2], iy[2])
    if area == 0:
        return 0
    if area < 0:                       # 统一成正面积绕序（顺带修正背面）
        order = [0, 2, 1]
        ix, iy = ix[order], iy[order]
        attrs = attrs[order]
        w = w[order]
        area = -area

    minx = max(0, int(np.floor(ix.min() / SUBPIXEL)))
    maxx = min(fb.width - 1, int(np.ceil(ix.max() / SUBPIXEL)))
    miny = max(0, int(np.floor(iy.min() / SUBPIXEL)))
    maxy = min(fb.height - 1, int(np.ceil(iy.max() / SUBPIXEL)))
    if minx > maxx or miny > maxy:
        return 0

    gx, gy = np.meshgrid(np.arange(minx, maxx + 1, dtype=np.int64),
                         np.arange(miny, maxy + 1, dtype=np.int64))
    # 像素中心吸到子像素整数格：中心在 x+0.5，乘 SUBPIXEL 后是 (2x+1)*SUBPIXEL/2
    px = (gx * 2 + 1) * (SUBPIXEL // 2)
    py = (gy * 2 + 1) * (SUBPIXEL // 2)

    e0 = _orient2d(ix[0], iy[0], ix[1], iy[1], px, py)
    e1 = _orient2d(ix[1], iy[1], ix[2], iy[2], px, py)
    e2 = _orient2d(ix[2], iy[2], ix[0], iy[0], px, py)

    tl0 = _is_top_left(ix[0], iy[0], ix[1], iy[1])
    tl1 = _is_top_left(ix[1], iy[1], ix[2], iy[2])
    tl2 = _is_top_left(ix[2], iy[2], ix[0], iy[0])

    inside = (((e0 > 0) | ((e0 == 0) & tl0))
              & ((e1 > 0) | ((e1 == 0) & tl1))
              & ((e2 > 0) | ((e2 == 0) & tl2)))
    if not inside.any():
        return 0

    b0 = e1.astype(np.float64) / area
    b1 = e2.astype(np.float64) / area
    b2 = e0.astype(np.float64) / area

    # 1/w 与 属性/w 在屏幕空间线性插值（透视校正）
    inv_w = b0 / w[0] + b1 / w[1] + b2 / w[2]
    dep = fb.depth[miny:maxy + 1, minx:maxx + 1]
    keep = inside & (inv_w > dep)
    if not keep.any():
        return 0

    if tex is not None:
        u_w = b0 * attrs[0, 0] / w[0] + b1 * attrs[1, 0] / w[1] + b2 * attrs[2, 0] / w[2]
        v_w = b0 * attrs[0, 1] / w[0] + b1 * attrs[1, 1] / w[1] + b2 * attrs[2, 1] / w[2]
        safe = np.where(np.abs(inv_w) > 1e-12, inv_w, 1.0)
        rgb = _sample_texture(tex, u_w / safe, v_w / safe, wrap).astype(np.float64)
    else:
        rgb = np.broadcast_to(base, inv_w.shape + (3,)).copy()

    col = fb.color[miny:maxy + 1, minx:maxx + 1]
    col[keep] = (rgb[keep] * shade).astype(np.float32)
    dep[keep] = inv_w[keep].astype(np.float32)
    return int(np.count_nonzero(keep))
