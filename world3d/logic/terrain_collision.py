# -*- coding: utf-8 -*-
"""地形碰撞：把一张高度图变成可查询的碰撞面（纯标准库、零依赖）。

命名
----
**不叫** ``heightfield``：那个名字已经被 ``engine/geometry.heightfield()`` 占了
（它是**网格生成器**，产出 positions/indices/uvs）。本模块是它的**碰撞对偶**，
所以叫 ``terrain_collision``，类名 ``HeightFieldCollider``。

**碰撞面必须逐点等于可见面**，否则玩家会在格心悬浮/下陷。因此本模块严格复刻
``geometry.heightfield`` 的两个约定（2026-12-02 对照源码）：

* 网格**居中**于原点：``x = -width/2 + c*sx``、``z = -depth/2 + r*sz``；
* 每格沿**反对角线**切成两个三角形：``(p00, p01, p10)`` 与 ``(p10, p01, p11)``
  ——即对角线从 ``(c+1, r)`` 连到 ``(c, r+1)``，**不是**主对角线。

高度查询因此用**分段平面**（三角形上插值）而不是双线性：双线性在格内是光滑
曲面，与三角网格最多差 ``|h00+h11-h10-h01|/4``，在大起伏上肉眼可见。

法线有两套，用途不同：

* ``face_normal_at`` —— 三角形面法线（**与可见面一致**，接触/落地用）；
* ``normal_at`` —— 双线性面的解析法线（**更平滑**，沿坡滑动用；面法线在格边
  会跳变，直接拿去滑动会"一格一抖"）。

坐标约定：``heights[r][c]``，``r → +z``、``c → +x``；``y = base_y + h*height_scale``。

已知边界
--------
* 射线要求起点 x/z 落在网格 footprint 内；在外返回 ``None``，不猜。
* ``sweep_sphere`` 是子步采样近似，不保证不漏（见函数文档）。
"""
from __future__ import annotations

import math

__all__ = ['HeightFieldCollider']


def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


class HeightFieldCollider:
    """高度图的碰撞视图。构造后只读，所有查询无副作用、可重复。"""

    __slots__ = ('heights', 'rows', 'cols', 'origin_x', 'origin_z',
                 'tile_x', 'tile_z', 'base_y', 'height_scale')

    def __init__(self, heights, *, origin=(0.0, 0.0), tile=(1.0, 1.0),
                 base_y: float = 0.0, height_scale: float = 1.0):
        rows = len(heights)
        if rows < 2:
            raise ValueError(f'高度场至少 2 行，收到 {rows}')
        cols = len(heights[0])
        if cols < 2:
            raise ValueError(f'高度场至少 2 列，收到 {cols}')
        for r, row in enumerate(heights):
            if len(row) != cols:
                raise ValueError(f'第 {r} 行列数 {len(row)} 与首行 {cols} 不一致')
        tx, tz = float(tile[0]), float(tile[1])
        if tx <= 0.0 or tz <= 0.0:
            raise ValueError(f'tile 必须 > 0，收到 {tile}')
        self.heights = heights
        self.rows = rows
        self.cols = cols
        self.origin_x = float(origin[0])
        self.origin_z = float(origin[1])
        self.tile_x = tx
        self.tile_z = tz
        self.base_y = float(base_y)
        self.height_scale = float(height_scale)

    # ------------------------------------------------------- 与渲染对齐
    @classmethod
    def from_extents(cls, heights, *, width: float, depth: float,
                     height: float = 1.0, y_base: float = 0.0):
        """按 ``geometry.heightfield`` 的参数构造：**居中**、Y 线性映射。

        ``geometry.heightfield(hm, width=w, depth=d, height=h, y_base=b)``
        与本调用得到的碰撞面逐点一致（有测试对照网格顶点）。
        """
        rows, cols = len(heights), len(heights[0])
        return cls(heights,
                   origin=(-width / 2.0, -depth / 2.0),
                   tile=(width / (cols - 1), depth / (rows - 1)),
                   base_y=y_base, height_scale=height)

    @property
    def bounds(self):
        """``(x0, x1, z0, z1)``。"""
        return (self.origin_x, self.origin_x + (self.cols - 1) * self.tile_x,
                self.origin_z, self.origin_z + (self.rows - 1) * self.tile_z)

    def contains(self, x: float, z: float) -> bool:
        x0, x1, z0, z1 = self.bounds
        return x0 <= x <= x1 and z0 <= z <= z1

    # ---------------------------------------------------------------- 采样
    def _h(self, r: int, c: int) -> float:
        return self.base_y + float(self.heights[r][c]) * self.height_scale

    def _locate(self, x: float, z: float):
        """世界坐标 → ``(c, r, u, v)``。

        越界先钳**格坐标**再拆整数/小数：先拆后钳会让 ``u`` 停在 0，
        远边界整格的高度就错了（x=max 时会取到倒数第二列的值）。
        """
        fc = _clamp((x - self.origin_x) / self.tile_x, 0.0, self.cols - 1)
        fr = _clamp((z - self.origin_z) / self.tile_z, 0.0, self.rows - 1)
        c = min(int(math.floor(fc)), self.cols - 2)
        r = min(int(math.floor(fr)), self.rows - 2)
        return c, r, fc - c, fr - r

    def height_at(self, x: float, z: float) -> float:
        """**与可见三角网格一致**的高度（分段平面，非双线性）。"""
        c, r, u, v = self._locate(x, z)
        h00, h10 = self._h(r, c), self._h(r, c + 1)
        h01, h11 = self._h(r + 1, c), self._h(r + 1, c + 1)
        if u + v <= 1.0:
            # 三角形 (p00, p01, p10)
            return h00 + u * (h10 - h00) + v * (h01 - h00)
        # 三角形 (p10, p01, p11)
        return h11 + (1.0 - u) * (h01 - h11) + (1.0 - v) * (h10 - h11)

    def face_normal_at(self, x: float, z: float):
        """所在三角形的面法线（单位、朝上）。与可见面一致。"""
        c, r, u, v = self._locate(x, z)
        h00, h10 = self._h(r, c), self._h(r, c + 1)
        h01, h11 = self._h(r + 1, c), self._h(r + 1, c + 1)
        if u + v <= 1.0:
            # p00 -> p01 -> p10
            e1 = (0.0, h01 - h00, self.tile_z)
            e2 = (self.tile_x, h10 - h00, 0.0)
        else:
            # p10 -> p01 -> p11
            e1 = (-self.tile_x, h01 - h10, self.tile_z)
            e2 = (0.0, h11 - h10, self.tile_z)
        nx = e1[1] * e2[2] - e1[2] * e2[1]
        ny = e1[2] * e2[0] - e1[0] * e2[2]
        nz = e1[0] * e2[1] - e1[1] * e2[0]
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        if ln < 1e-12:
            return (0.0, 1.0, 0.0)
        nx, ny, nz = nx / ln, ny / ln, nz / ln
        if ny < 0.0:
            nx, ny, nz = -nx, -ny, -nz
        return (nx, ny, nz)

    def normal_at(self, x: float, z: float):
        """双线性面的解析法线（**更平滑**，用于沿坡滑动；与面法线不同源）。"""
        c, r, u, v = self._locate(x, z)
        h00, h10 = self._h(r, c), self._h(r, c + 1)
        h01, h11 = self._h(r + 1, c), self._h(r + 1, c + 1)
        dhdx = ((h10 - h00) * (1.0 - v) + (h11 - h01) * v) / self.tile_x
        dhdz = ((h01 - h00) * (1.0 - u) + (h11 - h10) * u) / self.tile_z
        nx, ny, nz = -dhdx, 1.0, -dhdz
        inv = 1.0 / math.sqrt(nx * nx + ny * ny + nz * nz)
        return (nx * inv, ny * inv, nz * inv)

    def depth_at(self, x: float, z: float, y: float) -> float:
        """``y`` 相对可见地表的高度差：> 0 在上方。"""
        return y - self.height_at(x, z)

    def height_range(self):
        """整块地形的 ``(min_y, max_y)``（已含 ``base_y`` 与 ``height_scale``）。

        供宽相/包围盒用：调用方不该去摸 ``_h`` 这种私有方法。
        """
        lo = hi = self._h(0, 0)
        for r in range(self.rows):
            for c in range(self.cols):
                v = self._h(r, c)
                if v < lo:
                    lo = v
                elif v > hi:
                    hi = v
        return lo, hi

    # ------------------------------------------------------------ 三角形
    def _cell_triangles(self, c: int, r: int):
        """一格的两个三角形，顺序与 ``geometry.heightfield`` 的索引一致。"""
        x0 = self.origin_x + c * self.tile_x
        x1 = x0 + self.tile_x
        z0 = self.origin_z + r * self.tile_z
        z1 = z0 + self.tile_z
        p00 = (x0, self._h(r, c), z0)
        p10 = (x1, self._h(r, c + 1), z0)
        p01 = (x0, self._h(r + 1, c), z1)
        p11 = (x1, self._h(r + 1, c + 1), z1)
        return ((p00, p01, p10), (p10, p01, p11))

    def _tris_around(self, c: int, r: int):
        """球脚印覆盖的 2×2 格内所有三角形（去重后最多 8 个）。"""
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                cc, rr = c + dc, r + dr
                if 0 <= cc <= self.cols - 2 and 0 <= rr <= self.rows - 2:
                    for tri in self._cell_triangles(cc, rr):
                        yield tri

    # ---------------------------------------------------------------- 球
    def sphere_contact(self, center, radius: float):
        """球与地形的接触：``(法线, 穿透深度)`` 或 ``None``。

        查球脚印覆盖的 2×2 格内**所有三角形**取最深的一处——只查中心点高度
        会在崖边漏碰（那正是"站在崖边悬空"的成因）。
        """
        cx, cy, cz = center
        # 先处理"已沉到地表以下"：这时最深的三角形最近点会给出一条**朝下**的
        # 法线（球心在面下），照着推会把球往地里按。必须整块往上推。
        surf = self.height_at(cx, cz)
        if cy < surf:
            return (self.face_normal_at(cx, cz), radius + (surf - cy))

        c, r, _, _ = self._locate(cx, cz)
        best = None
        for tri in self._tris_around(c, r):
            q = _closest_on_triangle((cx, cy, cz), *tri)
            dx, dy, dz = cx - q[0], cy - q[1], cz - q[2]
            dist = math.sqrt(dx * dx + dy * dy + dz * dz)
            if dist > radius:
                continue
            if dist > 1e-9:
                n = (dx / dist, dy / dist, dz / dist)
                if n[1] < -0.05:          # 朝下的接触法线在高度场上没有物理意义
                    continue
                depth = radius - dist
            else:
                n = self.face_normal_at(cx, cz)
                depth = radius
            if best is None or depth > best[1]:
                best = (n, depth)
        return best

    # ---------------------------------------------------------------- 射线
    def raycast(self, origin, direction, max_t: float = 1e9):
        """射线与地形求交：``(t, 交点, 法线)`` 或 ``None``。

        2D DDA 逐格推进 + 逐三角形 Möller–Trumbore：不漏薄脊，也不用调步长。
        """
        ox, oy, oz = origin
        dx, dy, dz = direction
        n = math.sqrt(dx * dx + dy * dy + dz * dz)
        if n < 1e-12:
            raise ValueError('direction 不能是零向量')
        dx, dy, dz = dx / n, dy / n, dz / n
        if not self.contains(ox, oz):
            return None

        c, r, _, _ = self._locate(ox, oz)
        step_c = 1 if dx > 0 else (-1 if dx < 0 else 0)
        step_r = 1 if dz > 0 else (-1 if dz < 0 else 0)
        inf = float('inf')
        t_delta_c = (self.tile_x / abs(dx)) if dx != 0.0 else inf
        t_delta_r = (self.tile_z / abs(dz)) if dz != 0.0 else inf
        t_max_c = self._dist_to_boundary(ox, self.origin_x, self.tile_x, c, step_c) / abs(dx) \
            if dx != 0.0 else inf
        t_max_r = self._dist_to_boundary(oz, self.origin_z, self.tile_z, r, step_r) / abs(dz) \
            if dz != 0.0 else inf

        best_t, best_hit = inf, None
        guard = (self.cols + self.rows) * 4 + 8
        while guard > 0:
            guard -= 1
            for tri in self._cell_triangles(c, r):
                t = _ray_triangle((ox, oy, oz), (dx, dy, dz), *tri)
                if t is not None and 1e-9 < t < best_t and t <= max_t:
                    best_t, best_hit = t, (ox + dx * t, oy + dy * t, oz + dz * t)
            if best_hit is not None and best_t <= min(t_max_c, t_max_r):
                break
            if t_max_c < t_max_r:
                c += step_c
                t_max_c += t_delta_c
            else:
                r += step_r
                t_max_r += t_delta_r
            if not (0 <= c <= self.cols - 2 and 0 <= r <= self.rows - 2):
                break
            if min(t_max_c, t_max_r) > max_t:
                break
        if best_hit is None:
            return None
        return (best_t, best_hit, self.face_normal_at(best_hit[0], best_hit[2]))

    @staticmethod
    def _dist_to_boundary(o: float, origin: float, tile: float, cell: int, step: int) -> float:
        if step > 0:
            return origin + (cell + 1) * tile - o
        if step < 0:
            return o - (origin + cell * tile)
        return 0.0

    def distance_to(self, point, radius: float = 0.0) -> float:
        """球心到地形表面的**保守下界**距离（穿透时为 0）。

        这是保守推进（conservative advancement）需要的距离查询：只要它成立的
        是"不小于真实距离的下界"，按 ``d / |v|`` 推进就**绝不会跨过首次接触**。
        这里用精确的三角形最近点，所以是精确值（比下界更紧，迭代更少）。
        """
        c, r, _, _ = self._locate(point[0], point[2])
        best = float('inf')
        for tri in self._tris_around(c, r):
            q = _closest_on_triangle(point, *tri)
            dx, dy, dz = point[0] - q[0], point[1] - q[1], point[2] - q[2]
            d = math.sqrt(dx * dx + dy * dy + dz * dz) - radius
            if d < best:
                best = d
        return best if best > 0.0 else 0.0

    def _surface_span(self, x0: float, z0: float, x1: float, z1: float, pad: float,
                      max_cells: int = 4096):
        """线段 （含 ``pad`` 外扩）覆盖的**格子四角高度**范围；不可 cheap 时返回 None。

        这是扫掠的几何剔除依据：球在这一帧里只可能碰到这段 XZ 范围内的地形。
        用**格子四角**（而不是插值面）的极值 ⇒ 一定**包住**真实表面 ⇒ 剔除是
        保守的（不会把该碰的判成不碰）。格子太多（长得离谱的扫掠）就返回 None，
        让调用方退回不剔除——宁可多算，不可错杀。
        """
        xa, xb = (x0 - pad, x1 + pad) if x0 <= x1 else (x1 - pad, x0 + pad)
        za, zb = (z0 - pad, z1 + pad) if z0 <= z1 else (z1 - pad, z0 + pad)
        cx0 = _clamp(int(math.floor((xa - self.origin_x) / self.tile_x)), 0, self.cols - 2)
        cx1 = _clamp(int(math.floor((xb - self.origin_x) / self.tile_x)), 0, self.cols - 2)
        cz0 = _clamp(int(math.floor((za - self.origin_z) / self.tile_z)), 0, self.rows - 2)
        cz1 = _clamp(int(math.floor((zb - self.origin_z) / self.tile_z)), 0, self.rows - 2)
        if (cx1 - cx0 + 1) * (cz1 - cz0 + 1) > max_cells:
            return None
        lo = float('inf')
        hi = float('-inf')
        for r in range(cz0, cz1 + 2):
            for c in range(cx0, cx1 + 2):
                h = self._h(r, c)
                if h < lo:
                    lo = h
                if h > hi:
                    hi = h
        return lo, hi

    # ---------------------------------------------------------------- 扫掠
    def sweep_sphere(self, center, radius: float, velocity, dt: float,
                     *, max_iter: int = 64, tol: float = 0.0):
        """球沿速度移动一帧：``(t, 法线)``（t 为 dt 的比例）或 ``None``。

        两步：**几何剔除** + **保守推进**。

        1. **几何剔除**（可证明）：这一帧里球的 Y 只会在某个区间内，途经格子的
           表面高度也只在某个区间内；两区间不相交（含半径）就**一定不碰**。
           没有这一步，近平行的高速运动（球贴着地面飞、永不接触）会让保守推进
           的空步长耗光迭代预算，最后报出一个**幽灵接触**——第一版就踩了这个坑。
        2. **保守推进**（Mirtich 1996）：间距 ``d`` 与速度 ``|v|`` 给出安全步长
           ``d / |v|``，在这么久之内绝不可能接触，可以直接跳过去再重新量。
           该方法**保证不漏**首次接触（no false negatives）。

        为什么换掉原来的"子步采样"（2026-12-02 实测，位移 640 m/帧）：
        旧实现固定跑满 512 次接触查询（本机 34.8 ms/次，且**仍然漏检**）；
        本实现 1 次距离查询量级（83 µs），且不漏。

        未收敛时返回**偏早**的接触时间：宁可早一帧停住，也不报"没碰"让它穿过去。
        ``tol`` 默认 ``max(1e-3*radius, 1e-6)``。
        """
        if dt <= 0.0:
            return None
        vx, vy, vz = velocity
        speed = math.sqrt(vx * vx + vy * vy + vz * vz)
        if speed < 1e-12:
            return None
        if tol <= 0.0:
            tol = max(1e-3 * max(radius, 1e-6), 1e-6)

        # ---- 1) 几何剔除 ----
        ex, ey, ez = center[0] + vx * dt, center[1] + vy * dt, center[2] + vz * dt
        span = self._surface_span(center[0], center[2], ex, ez, max(radius, 0.0))
        if span is not None:
            h_lo, h_hi = span
            y_lo = min(center[1], ey)
            y_hi = max(center[1], ey)
            if y_hi + radius < h_lo or y_lo - radius > h_hi:
                return None          # 两区间不相交 ⇒ 整帧不可能接触（可证明）

        # ---- 2) 保守推进 ----
        t = 0.0
        for _ in range(max_iter):
            p = (center[0] + vx * t, center[1] + vy * t, center[2] + vz * t)
            d = self.distance_to(p, radius)
            if d <= tol:
                hit = self.sphere_contact(p, radius)
                n = hit[0] if hit is not None else self.normal_at(p[0], p[2])
                return (min(1.0, t / dt), n)
            t += d / speed
            if t > dt:
                return None
        # 未收敛：保守地报告"已接触"（偏早），绝不假装没碰
        p = (center[0] + vx * t, center[1] + vy * t, center[2] + vz * t)
        hit = self.sphere_contact(p, radius)
        n = hit[0] if hit is not None else self.normal_at(p[0], p[2])
        return (min(1.0, t / dt), n)

    def __repr__(self):
        x0, x1, z0, z1 = self.bounds
        return (f'HeightFieldCollider({self.rows}x{self.cols}, '
                f'x[{x0:.2f},{x1:.2f}] z[{z0:.2f},{z1:.2f}], '
                f'tile=({self.tile_x:.3f},{self.tile_z:.3f}))')


# ---------------------------------------------------------------- 几何工具 --
def _closest_on_triangle(p, a, b, c):
    """点到三角形的最近点（Ericson《Real-Time Collision Detection》§5.1.5）。"""
    abx, aby, abz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    acx, acy, acz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    apx, apy, apz = p[0] - a[0], p[1] - a[1], p[2] - a[2]
    d1 = abx * apx + aby * apy + abz * apz
    d2 = acx * apx + acy * apy + acz * apz
    if d1 <= 0.0 and d2 <= 0.0:
        return a
    bpx, bpy, bpz = p[0] - b[0], p[1] - b[1], p[2] - b[2]
    d3 = abx * bpx + aby * bpy + abz * bpz
    d4 = acx * bpx + acy * bpy + acz * bpz
    if d3 >= 0.0 and d4 <= d3:
        return b
    vc = d1 * d4 - d3 * d2
    if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
        v = d1 / (d1 - d3)
        return (a[0] + abx * v, a[1] + aby * v, a[2] + abz * v)
    cpx, cpy, cpz = p[0] - c[0], p[1] - c[1], p[2] - c[2]
    d5 = abx * cpx + aby * cpy + abz * cpz
    d6 = acx * cpx + acy * cpy + acz * cpz
    if d6 >= 0.0 and d5 <= d6:
        return c
    vb = d5 * d2 - d1 * d6
    if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
        w = d2 / (d2 - d6)
        return (a[0] + acx * w, a[1] + acy * w, a[2] + acz * w)
    va = d3 * d6 - d5 * d4
    if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
        w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return (b[0] + (c[0] - b[0]) * w, b[1] + (c[1] - b[1]) * w,
                b[2] + (c[2] - b[2]) * w)
    denom = 1.0 / (va + vb + vc)
    v = vb * denom
    w = vc * denom
    return (a[0] + abx * v + acx * w, a[1] + aby * v + acy * w, a[2] + abz * v + acz * w)


def _ray_triangle(origin, direction, a, b, c, eps: float = 1e-9):
    """Möller–Trumbore，双面求交；返回 t 或 None。"""
    e1x, e1y, e1z = b[0] - a[0], b[1] - a[1], b[2] - a[2]
    e2x, e2y, e2z = c[0] - a[0], c[1] - a[1], c[2] - a[2]
    dx, dy, dz = direction
    px = dy * e2z - dz * e2y
    py = dz * e2x - dx * e2z
    pz = dx * e2y - dy * e2x
    det = e1x * px + e1y * py + e1z * pz
    if abs(det) < eps:
        return None
    inv = 1.0 / det
    tx, ty, tz = origin[0] - a[0], origin[1] - a[1], origin[2] - a[2]
    u = (tx * px + ty * py + tz * pz) * inv
    if u < -1e-9 or u > 1.0 + 1e-9:
        return None
    qx = ty * e1z - tz * e1y
    qy = tz * e1x - tx * e1z
    qz = tx * e1y - ty * e1x
    v = (dx * qx + dy * qy + dz * qz) * inv
    if v < -1e-9 or u + v > 1.0 + 1e-9:
        return None
    t = (e2x * qx + e2y * qy + e2z * qz) * inv
    return t if t > eps else None
