# -*- coding: utf-8 -*-
"""Jolt-lite：轻量 3D 刚体物理世界（真实求解，核心 headless 可测）。

按 3dworld engine 层「核心 headless 可验证（纯数学核心 + 可注入 GLSL）」约定实现——
求解核心是纯 numpy、零 GL、可在无 GPU 下跑断言；GL/渲染是消费方的事。
借鉴 **Jolt Physics**（MIT，算法档）的若干核心概念自研：

* 凸体支撑函数（support mapping）→ GJK 求最近距离 / 穿透判定；
* EPA（Expanding Polytope Algorithm）求穿透深度与法线（四面体种子严格含原点 + 有向边 horizon）；
* 解析接触流形（球-球 / 球-盒 / 盒-盒 AABB）+ **通用凸体 GJK/EPA 兜底**（胶囊 / 旋转盒 / 任意混合对）；
* 顺序冲量（sequential impulse）+ warm start（累积冲量）+ Baumgarte 位置修正
  **+ Coulomb 摩擦 + 回弹（restitution）**；
* 刚体休眠（sleeping）：低动能持续若干帧后跳过积分。

**不搬 Jolt 的 C++ 源码、不照搬命名/结构**，仅自研其公开算法思路。胶囊 / 旋转盒等此前走
AABB 近似或返回 None，现已由 GJK/EPA 兜底覆盖；完整物理后端（约束 / 车辆 / 软体等）仍属运行时层，
见 docs/借鉴记账.md。
"""
from __future__ import annotations

import numpy as np

_EPS = 1e-9


# ----------------------------------------------------------- 四元数工具 --
def _q_normalize(q):
    q = np.asarray(q, dtype=float)
    n = np.linalg.norm(q)
    return q / n if n > _EPS else np.array([1.0, 0.0, 0.0, 0.0])


def _q_mul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return np.array([
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ], dtype=float)


def _q_conj(q):
    w, x, y, z = q
    return np.array([w, -x, -y, -z], dtype=float)


def _q_rotate(q, v):
    """用单位四元数把向量 v 旋转。"""
    vq = np.array([0.0, v[0], v[1], v[2]], dtype=float)
    r = _q_mul(_q_mul(q, vq), _q_conj(q))
    return r[1:4]


def _q_from_axis_angle(axis, angle):
    axis = np.asarray(axis, dtype=float)
    axis = axis / (np.linalg.norm(axis) + _EPS)
    s = np.sin(angle / 2.0)
    c = np.cos(angle / 2.0)
    return np.array([c, axis[0] * s, axis[1] * s, axis[2] * s], dtype=float)


# --------------------------------------------------------------- 形状 --
class Shape:
    """凸体基类：提供世界支撑点 support(world_dir)。"""

    def local_support(self, d_local):
        raise NotImplementedError

    def support(self, xf, d_world):
        d_local = _q_rotate(_q_conj(xf.quat), d_world)
        p_local = self.local_support(d_local)
        return xf.apply(p_local)


class Sphere(Shape):
    def __init__(self, radius):
        self.radius = float(radius)

    def local_support(self, d_local):
        n = np.linalg.norm(d_local)
        if n < _EPS:
            return np.zeros(3)
        return d_local / n * self.radius


class Box(Shape):
    def __init__(self, half_extents):
        self.h = np.asarray(half_extents, dtype=float)

    def local_support(self, d_local):
        s = np.sign(d_local)
        s = np.where(np.abs(d_local) < _EPS, 0.0, s)
        return s * self.h


class Capsule(Shape):
    """沿局部 +Y 轴的胶囊（线段 ±half_height + 半径）。"""

    def __init__(self, radius, half_height):
        self.radius = float(radius)
        self.hh = float(half_height)

    def local_support(self, d_local):
        # 胶囊 = 线段 ⊕ 球：support = 线段端点(沿轴) + r·normalize(d)。
        # 线段沿局部 +Y，端点 y = ±hh；球部分贡献 r·normalize(d)（含 Y 分量）。
        d = np.asarray(d_local, dtype=float)
        n = np.linalg.norm(d)
        if n < _EPS:
            return np.zeros(3)
        u = d / n
        seg_y = self.hh if u[1] >= 0 else -self.hh
        return np.array([0.0, seg_y, 0.0]) + self.radius * u


# --------------------------------------------------------- 变换 / 刚体 --
class HeightFieldShape(Shape):
    """地形形状：包一张 ``logic.terrain_collision.HeightFieldCollider``。

    **它不进 GJK/EPA**：GJK 的支撑函数只对**凸**体有定义，高度场不是凸的——
    把高度场喂进去，GJK 实际解的是"它的凸包"，结果看着像碰上了，其实差得很远。
    所以 ``local_support`` 直接抛错，接触改走 ``manifold`` 里的专用分支
    （按支撑点采样 + 地形穿透查询，见 ``_heightfield_contacts``）。

    必须是**静态体**（``RigidBody(..., is_static=True)``）：地形不参与积分。
    """

    def __init__(self, collider, name='terrain'):
        from world3d.logic.terrain_collision import HeightFieldCollider
        if not isinstance(collider, HeightFieldCollider):
            raise TypeError(
                f'HeightFieldShape 需要 HeightFieldCollider，收到 {type(collider).__name__}')
        self.collider = collider
        self.name = name
        self.bounds = _hf_bounds(collider)

    def local_support(self, d_local):
        raise TypeError(
            'HeightFieldShape 不支持支撑函数（非凸体，GJK/EPA 对其无意义）；'
            '接触请走 jolt_lite.manifolds()')

    def __repr__(self):
        return f'HeightFieldShape({self.name}, {self.collider!r})'


def _check_terrain_body(shape, xf, is_static, *, where):
    """地形体的硬约束检查（构造期 / 装配期 / 每帧包围盒三处都过一遍）。

    为什么要检查而不是写文档：``HeightFieldShape`` 的接触查询与包围盒都是
    **世界坐标直读**（``collider.height_at(x, z)``、``bounds``），它不跟随刚体
    变换。一旦有人把地形挂到动态体上、或给它加了位移/旋转，碰撞会**静默**
    错位半个地图——这种错不会抛异常，只会表现为"人在地下走"。

    平移需求应写进 ``HeightFieldCollider(origin=(x, z))``，而不是移刚体。
    """
    if not isinstance(shape, HeightFieldShape):
        return
    if not is_static:
        raise TypeError(
            f'{where}: HeightFieldShape 只能挂在**静态**刚体上（当前 is_static=False）。'
            f'地形不参与积分；要移动地形请改 HeightFieldCollider 的 origin。')
    pos = np.asarray(xf.pos, dtype=float)
    quat = np.asarray(xf.quat, dtype=float)
    moved = bool(np.any(np.abs(pos) > 1e-9))
    rotated = not (abs(abs(quat[0]) - 1.0) < 1e-9 and np.linalg.norm(quat[1:]) < 1e-9)
    if moved or rotated:
        raise ValueError(
            f'{where}: HeightFieldShape 要求刚体在**单位变换**上（pos≈0、无旋转），'
            f'当前 pos={pos.tolist()} quat={quat.tolist()}。'
            f'它的接触与包围盒是世界坐标直读的，不跟随刚体变换——'
            f'要平移地形请用 HeightFieldCollider(origin=(x, z))。')


def _hf_bounds(collider):
    """地形整块的 ``(min_xyz, max_xyz)``（含高度范围，供宽相用）。"""
    x0, x1, z0, z1 = collider.bounds
    lo, hi = collider.height_range()
    return (np.array([x0, lo, z0]), np.array([x1, hi, z1]))


#: 采样支撑点用的 26 个方向。用它而不是 6 个面方向，是因为盒体的**角**在斜面
#: 接触里往往是最深的那个点，只取面中心会漏掉。
_SUPPORT_DIRS = [np.array((x, y, z), dtype=float)
                 for x in (-1, 0, 1) for y in (-1, 0, 1) for z in (-1, 0, 1)
                 if (x, y, z) != (0, 0, 0)]


def _support_points(body):
    """刚体在世界空间的一批支撑点（26 方向 + 中心）。"""
    xf = body.xf
    pts = [np.asarray(xf.apply(np.zeros(3)), dtype=float)]
    for d in _SUPPORT_DIRS:
        dl = d / np.linalg.norm(d)
        pts.append(np.asarray(xf.apply(body.shape.local_support(dl)), dtype=float))
    return pts


def _heightfield_contacts(hf_body, other, hf_is_a):
    """地形 vs 任意凸体：生成接触（最多 6 个），朝向契约为 b → a。

    为什么不能统一用"26 方向支撑采样"：角、边中点、面心在平地上的**穿透深度
    完全相同**，按深度排序 + 距离去重后可能只留下偏心的 4 个点——盒体就会绕着
    接触点自旋（实测 600 帧后绕竖轴转了 115°）。所以按形状给**规范采样点**：

    * 球 → 直接走 ``HeightFieldCollider.sphere_contact``（精确，含崖面）；
    * 胶囊 → 沿轴采样若干球（圆润体，逐点球查询足够）；
    * 盒 → **8 个角**（旋转后），四个底角自然构成稳定的支撑面；
    * 其他 → 26 方向支撑采样兜底（近似，文档已写明）。
    """
    hf = hf_body.shape.collider
    s = other.shape
    pos = np.asarray(other.xf.pos, dtype=float)
    raw = []          # [(depth, normal_up, point)]

    if isinstance(s, Sphere):
        hit = hf.sphere_contact((pos[0], pos[1], pos[2]), s.radius)
        if hit is not None:
            n, depth = hit
            n = np.asarray(n, dtype=float)
            raw.append((float(depth), n, pos - n * s.radius))
    elif isinstance(s, Capsule):
        axis = _q_rotate(other.xf.quat, np.array([0.0, 1.0, 0.0])) * s.half_height
        nseg = 4
        for i in range(nseg + 1):
            t = -1.0 + 2.0 * i / nseg
            p = pos + axis * t
            hit = hf.sphere_contact((p[0], p[1], p[2]), s.radius)
            if hit is not None:
                n, depth = hit
                n = np.asarray(n, dtype=float)
                raw.append((float(depth), n, p - n * s.radius))
    elif isinstance(s, Box):
        hx, hy, hz = s.h
        corners = np.array([[x, y, z] for x in (-hx, hx)
                            for y in (-hy, hy) for z in (-hz, hz)])
        R = _quat_to_matrix(other.xf.quat)
        for p in (R @ corners.T).T + pos:
            if not hf.contains(p[0], p[2]):
                continue
            pen_v = hf.height_at(p[0], p[2]) - p[1]
            if pen_v <= 0.0:
                continue
            n = np.asarray(hf.normal_at(p[0], p[2]), dtype=float)
            raw.append((pen_v * max(n[1], 1e-3), n,
                        np.array([p[0], p[1] + pen_v, p[2]])))
    else:
        for p in _support_points(other):
            if not hf.contains(p[0], p[2]):
                continue
            pen_v = hf.height_at(p[0], p[2]) - p[1]
            if pen_v <= 0.0:
                continue
            n = np.asarray(hf.normal_at(p[0], p[2]), dtype=float)
            raw.append((pen_v * max(n[1], 1e-3), n,
                        np.array([p[0], p[1] + pen_v, p[2]])))

    if not raw:
        return []
    raw.sort(key=lambda t: -t[0])
    keep_gap = 0.5 * min(hf.tile_x, hf.tile_z)
    kept = []
    for depth, n, point in raw:
        if any(np.linalg.norm(point - k[2]) < keep_gap for k in kept):
            continue
        kept.append((depth, n, point))
        if len(kept) >= 6:
            break
    return [((-n if hf_is_a else n), point, depth) for depth, n, point in kept]


class Transform:
    __slots__ = ('pos', 'quat')

    def __init__(self, pos=(0.0, 0.0, 0.0), quat=(1.0, 0.0, 0.0, 0.0)):
        self.pos = np.asarray(pos, dtype=float)
        self.quat = _q_normalize(quat)

    def apply(self, p_local):
        return self.pos + _q_rotate(self.quat, np.asarray(p_local, dtype=float))


class RigidBody:
    _next_id = 0

    def __init__(self, shape, mass=1.0, pos=(0.0, 0.0, 0.0), quat=(1.0, 0.0, 0.0, 0.0),
                 vel=(0.0, 0.0, 0.0), ang_vel=(0.0, 0.0, 0.0), is_static=False,
                 friction=0.5, restitution=0.0):
        self.id = RigidBody._next_id
        RigidBody._next_id += 1
        self.shape = shape
        self.is_static = is_static
        self.xf = Transform(pos, quat)
        _check_terrain_body(shape, self.xf, is_static, where='RigidBody.__init__')
        self.vel = np.asarray(vel, dtype=float).copy()
        self.ang_vel = np.asarray(ang_vel, dtype=float).copy()
        self.force = np.zeros(3)
        self.torque = np.zeros(3)
        self.sleeping = False
        self._sleep_frames = 0
        if is_static or mass <= 0:
            self.inv_mass = 0.0
            self.inv_inertia_local = np.zeros((3, 3))
        else:
            self.inv_mass = 1.0 / mass
            self.inv_inertia_local = self._inertia_inv(mass)
        self._mass = mass
        self.friction = float(friction)
        self.restitution = float(restitution)

    def _inertia_inv(self, mass):
        s = self.shape
        if isinstance(s, Sphere):
            i = 0.4 * mass * s.radius ** 2
            return np.diag([1 / i, 1 / i, 1 / i])
        if isinstance(s, Box):
            h = s.h
            ix = (1 / 12) * mass * (4 * h[1] ** 2 + 4 * h[2] ** 2)
            iy = (1 / 12) * mass * (4 * h[0] ** 2 + 4 * h[2] ** 2)
            iz = (1 / 12) * mass * (4 * h[0] ** 2 + 4 * h[1] ** 2)
            return np.diag([1 / ix, 1 / iy, 1 / iz])
        if isinstance(s, Capsule):
            # 近似：圆柱惯性（沿轴 + 径向）
            r, hh = s.radius, s.hh
            i_axial = 0.5 * mass * r ** 2
            i_radial = (1 / 12) * mass * (6 * r ** 2 + 4 * hh ** 2)
            return np.diag([i_radial, i_axial, i_radial])
        return np.diag([1.0, 1.0, 1.0])

    def inv_inertia_world(self):
        q = self.xf.quat
        R = _quat_to_matrix(q)
        return R @ self.inv_inertia_local @ R.T

    def aabb(self):
        # 用 8 个角 + 支撑估计；这里用支撑采样 6 轴 + 原点半径近似
        c = self.xf.pos
        if isinstance(self.shape, Sphere):
            r = self.shape.radius
            return c - r, c + r
        if isinstance(self.shape, HeightFieldShape):
            # 地形是静态锚，必须在单位变换上（见 HeightFieldShape 文档）。
            # 整块 AABB 直接给出：宽相里它天然与所有上方物体重叠，剪枝交给动态体之间做。
            # 每次取包围盒都查一遍：构造之后被改 xf 的情况也拦得住（代价几个浮点比较）。
            _check_terrain_body(self.shape, self.xf, self.is_static,
                                where='RigidBody.aabb')
            lo, hi = self.shape.bounds
            return lo.copy(), hi.copy()
        # 取局部 8 角变换后的范围
        h = self.shape.h if isinstance(self.shape, Box) else np.array([self.shape.radius] * 3)
        corners = np.array([[x, y, z] for x in (-h[0], h[0])
                            for y in (-h[1], h[1]) for z in (-h[2], h[2])])
        R = _quat_to_matrix(self.xf.quat)
        ws = (R @ corners.T).T + c
        return ws.min(axis=0), ws.max(axis=0)


def _quat_to_matrix(q):
    w, x, y, z = q
    return np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ], dtype=float)


# ----------------------------------------------------------------- GJK --
def _minkowski_support(shape_a, shape_b, xf_a, xf_b, d):
    """A⊖B 的支撑点：A 在 d 方向的支撑减去 B 在 -d 方向的支撑。"""
    return shape_a.support(xf_a, d) - shape_b.support(xf_b, -d)


def _tri_closest(p, a, b, c):
    """原点 p 到三角形 (a,b,c) 的最近点，并返回含该点的约简子集。

    借鉴 Ericson《Real-Time Collision Detection》§5.1.5 的三角 Voronoi
    区域判定：逐边判原点落于顶点 / 边 / 面内，返回对应子集 [a]|[b]|[c]/
    [a,b]|[a,c]|[b,c]|[a,b,c]。
    """
    ab = b - a
    ac = c - a
    ap = p - a
    d1 = np.dot(ab, ap)
    d2 = np.dot(ac, ap)
    if d1 <= 0 and d2 <= 0:
        return a, [a]
    bp = p - b
    d3 = np.dot(ab, bp)
    d4 = np.dot(ac, bp)
    if d3 >= 0 and d4 <= d3:
        return b, [b]
    vc = d1 * d4 - d3 * d2
    if vc <= 0 and d1 >= 0 and d3 <= 0:
        denom_13 = d1 - d3
        t = 0.5 if abs(denom_13) < _EPS else d1 / denom_13
        return a + t * (b - a), [a, b]
    cp = p - c
    d5 = np.dot(ab, cp)
    d6 = np.dot(ac, cp)
    if d6 >= 0 and d5 <= d6:
        return c, [c]
    vb = d5 * d2 - d1 * d6
    if vb <= 0 and d2 >= 0 and d6 <= 0:
        t = d2 / (d2 - d6)
        return a + t * (c - a), [a, c]
    va = d3 * d6 - d5 * d4
    if va <= 0 and (d4 - d3) >= 0 and (d5 - d6) >= 0:
        t = (d4 - d3) / ((d4 - d3) + (d5 - d6))
        return b + t * (c - b), [b, c]
    denom = va + vb + vc
    if abs(denom) < _EPS:
        return a, [a, b, c]
    cp = a + (vb + vc) / denom * (b - a) + (va + vc) / denom * (c - a)
    return cp, [a, b, c]


def _tetra_inside(v0, v1, v2, v3, p):
    """原点 p 是否位于四面体 v0..v3 内部（与每个面对顶点同侧）。"""
    verts = (v0, v1, v2, v3)
    for i in range(4):
        a, b, c = (verts[j] for j in (0, 1, 2, 3) if j != i)
        n = np.cross(b - a, c - a)
        if np.dot(n, p - a) * np.dot(n, verts[i] - a) < 0:
            return False
    return True


def _simplex_closest(p, simplex):
    """原点 p 到单纯形凸包的最近点，并约简单纯形到含该点的最小子集。

    返回 (closest_point, reduced_simplex)。借鉴 Ericson§9.5 的最近点
    simplex 约简：点→自身；线段→投影顶点 / 边；三角形→_tri_closest；
    四面体→先判内外，否则取四张面最近点的极小值。
    """
    n = len(simplex)
    if n == 1:
        return simplex[0], [simplex[0]]
    if n == 2:
        a, b = simplex
        ab = b - a
        t = -np.dot(a, ab) / (np.dot(ab, ab) + _EPS)
        t = np.clip(t, 0.0, 1.0)
        cp = a + t * ab
        if t <= 0.0:
            return cp, [a]
        if t >= 1.0:
            return cp, [b]
        return cp, [a, b]
    if n == 3:
        return _tri_closest(p, simplex[0], simplex[1], simplex[2])
    a, b, c, d = simplex
    if _tetra_inside(a, b, c, d, p):
        return p, [a, b, c, d]
    best = None
    for face in ((a, b, c), (a, c, d), (a, d, b), (b, c, d)):
        cp, _ = _tri_closest(p, face[0], face[1], face[2])
        dd = np.linalg.norm(cp - p)
        if best is None or dd < best[0]:
            best = (dd, cp, [face[0], face[1], face[2]])
    return best[1], best[2]


def _gjk(shape_a, shape_b, xf_a, xf_b, max_iter=64):
    """返回 (colliding, simplex)。colliding=True 时 simplex 含原点（供 EPA 展开）。"""
    def sup(d):
        return _minkowski_support(shape_a, shape_b, xf_a, xf_b, d)

    init = xf_a.pos - xf_b.pos
    d = init if np.linalg.norm(init) > _EPS else np.array([1.0, 0.0, 0.0])
    simplex = [sup(d)]
    d = -simplex[0]
    for _ in range(max_iter):
        if np.linalg.norm(d) < 1e-12:
            return True, simplex
        a = sup(d)
        simplex.append(a)
        cp, reduced = _simplex_closest(np.zeros(3), simplex)
        if np.linalg.norm(cp) < 1e-9:
            # 原点落在当前单纯形上 ⇒ 原点在 A⊖B 内（碰撞）。退化低维单纯形
            # （如原点恰在直径线段上）由 epa() 用垂直双向支撑撑成四面体，
            # 此处直接判碰撞并交出当前单纯形。
            return True, reduced
        if np.dot(a, d) < 0:
            return False, reduced         # 支撑点未越过原点 → 分离；reduced 即最近特征
        simplex = reduced
        d = -cp
    return False, simplex


def _gjk_distance(shape_a, shape_b, xf_a, xf_b, max_iter=64):
    """返回 (colliding, distance, point_a, point_b, dir_a_to_b, simplex)。

    colliding=True 时 distance=0（需 epa() 求穿透深度与法线）；
    colliding=False 时 distance 为两凸体表面最近距离。
    """
    colliding, simplex = _gjk(shape_a, shape_b, xf_a, xf_b, max_iter)
    if colliding:
        return True, 0.0, simplex[-1], simplex[-1], simplex[-1] - simplex[0], list(simplex)
    cp = _simplex_closest(np.zeros(3), simplex)[0]
    dist = float(np.linalg.norm(cp))
    return False, dist, cp, cp, cp, list(simplex)


# ----------------------------------------------------------------- EPA --
def _polytope_normal(tri):
    n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
    nn = np.linalg.norm(n)
    return None if nn < _EPS else n / nn


def _polytope_centroid(verts):
    return np.mean(verts, axis=0)


def _face_outward(verts, face):
    """把三角面翻成外法线（法线背离凸包质心）。返回 (face, outward_normal)。"""
    tri = [verts[face[0]], verts[face[1]], verts[face[2]]]
    n = _polytope_normal(tri)
    if n is None:
        return face, None
    c = _polytope_centroid(verts)
    if np.dot(n, tri[0] - c) < 0:
        face = (face[0], face[2], face[1])
        n = -n
    return face, n


def _tetra_faces_outward(verts):
    faces = [(0, 1, 2), (0, 2, 3), (0, 3, 1), (1, 3, 2)]
    return [_face_outward(verts, f)[0] for f in faces]


def _origin_strictly_inside(verts, faces, tol=1e-7):
    """原点是否严格位于凸包内部：每个面的外法线都满足 dot(n, v0) > tol。

    此前用「以原点为基准翻面」会误判（原点在包外时仍返回 True），这里改用
    「以凸包质心为基准确定外法线」，再要求原点在每个面的内侧（dot(n, v0) > tol）。
    """
    if len(verts) < 4:
        return False
    for f in faces:
        _, n = _face_outward(verts, f)
        if n is None:
            return False
        if np.dot(n, verts[f[0]]) <= tol:
            return False
    return True


def _epa_expand(verts, faces, pi):
    """一次 EPA 展开：丢弃能被 pi 看到的面，用有向边地平线把 pi 接入凸包。

    关键修正：用**有向边**收集地平线（同向边出现且仅出现一次才是轮廓边），
    不再用 frozenset 无序边——后者会丢失绕序、生成零面积退化面，使 EPA 在
    球-球等对称情形下原地振荡。退化（零面积）新面直接丢弃。
    """
    fc = [_face_outward(verts, f) for f in faces]
    visible = []
    for idx, (f, n) in enumerate(fc):
        if n is None:
            visible.append(idx)
            continue
        if np.dot(n, verts[pi] - verts[f[0]]) > 0:
            visible.append(idx)
    edge_count = {}
    for idx in visible:
        ef = faces[idx]
        for a, b in ((ef[0], ef[1]), (ef[1], ef[2]), (ef[2], ef[0])):
            edge_count[(a, b)] = edge_count.get((a, b), 0) + 1
    horizon = [(a, b) for (a, b), cnt in edge_count.items()
               if edge_count.get((b, a), 0) == 0]
    new_faces = [faces[idx] for idx in range(len(faces)) if idx not in visible]
    for (a, b) in horizon:
        nf = (a, b, pi)
        if _polytope_normal([verts[a], verts[b], verts[pi]]) is None:
            continue  # 丢弃零面积退化面
        new_faces.append(_face_outward(verts, nf)[0])
    return verts, new_faces


def _epa_build_seed(sup):
    """构建初始四面体（verts, faces），保证原点严格在内部。

    EPA 要求起点凸包包含原点。重叠球等对称情形 GJK 末态常是穿过原点的直径
    线段（退化 2 点），直接撑出的四面体并不能包住原点，故这里直接用若干组
    支撑方向尝试，挑出能严格包含原点的那组；都不行再迭代地把包「围向原点」。
    """
    dir_sets = [
        [(1, 0, 0), (0, 1, 0), (0, 0, 1), (-1, -1, -1)],
        [(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)],
        [(1, 1, 0), (1, -1, 0), (0, 1, 1), (0, -1, 1)],
        [(1, 1, 1), (1, 1, -1), (-1, 1, 1), (-1, -1, 1)],
        [(1, 0, 1), (-1, 0, 1), (0, 1, -1), (0, -1, -1)],
    ]
    for ds in dir_sets:
        v = [sup(np.array(d, float) / np.linalg.norm(d)) for d in ds]
        if _origin_strictly_inside(v, _tetra_faces_outward(v)):
            return v, _tetra_faces_outward(v)
    v = [sup(np.array(d, float) / np.linalg.norm(d)) for d in dir_sets[0]]
    faces = _tetra_faces_outward(v)
    for _ in range(64):
        if _origin_strictly_inside(v, faces):
            return v, faces
        worst = None
        for f in faces:
            _, n = _face_outward(v, f)
            if n is None:
                continue
            d = np.dot(n, v[f[0]])
            if worst is None or d < worst[0]:
                worst = (d, f, n)
        if worst is None:
            break
        p = sup(-_polytope_centroid(v))
        v.append(p)
        v, faces = _epa_expand(v, faces, len(v) - 1)
    return v, faces


def epa(shape_a, shape_b, xf_a, xf_b, simplex0=None, max_iter=64):
    """由凸包展开求最小穿透（外法线 + 深度）。

    借鉴 Jolt / dyn4j 的 EPA 思路自研：取离原点最近的面 → 沿其外法线取支撑点
    展开凸包 → 收敛时支撑点已落在该面所在支撑平面上，深度即原点到该面的距离。
    初始种子直接由支撑方向构造（不依赖 GJK 末态单纯形），以保证原点严格在包内。
    """
    def sup(d):
        return _minkowski_support(shape_a, shape_b, xf_a, xf_b, d)

    verts, faces = _epa_build_seed(sup)
    tol = 1e-4
    best_n = np.array([1.0, 0.0, 0.0])
    best_d = 0.0
    for _ in range(max_iter):
        best = None
        for f in faces:
            _, n = _face_outward(verts, f)
            if n is None:
                continue
            d = np.dot(n, verts[f[0]])  # 原点到该面支撑平面的距离（>=0）
            if best is None or d < best[0]:
                best = (d, n, f)
        if best is None:
            break
        best_d, best_n, f = best
        p = sup(best_n)
        if np.dot(best_n, p) - best_d < tol:
            return best_n, best_d
        verts.append(p)
        verts, faces = _epa_expand(verts, faces, len(verts) - 1)
        if len(faces) < 4:
            break
    return best_n, best_d


# ------------------------------------------------------- 世界 / 求解 --
def _is_axis_aligned(xf):
    """判定变换是否近似未旋转（轴对齐）。允许 w≈±1 且虚部≈0。"""
    q = np.asarray(xf.quat, dtype=float)
    return abs(abs(q[0]) - 1.0) < 1e-6 and np.linalg.norm(q[1:4]) < 1e-6


def manifolds(a, b):
    """接触流形**列表**：``[(normal_b_to_a, point, depth), ...]``（空 = 未碰撞）。

    大多数形体对只产 1 个接触（与旧 ``manifold()`` 完全一致）；高度场是例外——
    单点撑不住盒体底面，会绕着接触点来回翻，所以按支撑点采样给最多 4 个。

    高度场分支放在**最前**：它是非凸体，绝不能落进后面的 GJK/EPA 兜底
    （那等于拿它的凸包去做碰撞，看起来能碰、实际差很远）。
    """
    if isinstance(a.shape, HeightFieldShape) or isinstance(b.shape, HeightFieldShape):
        if isinstance(a.shape, HeightFieldShape) and isinstance(b.shape, HeightFieldShape):
            return []                     # 地形 vs 地形：不做
        if isinstance(b.shape, HeightFieldShape):
            return _heightfield_contacts(b, a, hf_is_a=False)
        return _heightfield_contacts(a, b, hf_is_a=True)
    m = _manifold_single(a, b)
    return [] if m is None else [m]


def manifold(a, b):
    """返回**最深**的那一个接触（旧签名；高度场对也可能有多个点）。

    要全部接触点请用 ``manifolds()`` —— ``World.step`` 用的就是它。
    """
    if isinstance(a.shape, HeightFieldShape) or isinstance(b.shape, HeightFieldShape):
        ms = manifolds(a, b)
        return ms[0] if ms else None
    return _manifold_single(a, b)


def _manifold_single(a, b):
    """解析接触流形（不含高度场分支）：``(normal_b_to_a, point, depth)`` 或 None。

    支持：球-球、球-盒（盒取世界 AABB 近似）、盒-盒（AABB 近似）。
    法线方向由 b 指向 a；depth>0 表示穿透。盒的朝向目前假设轴对齐
    （AABB 近似）；带旋转盒的全 SAT 留待运行时层。
    """
    sa, sb = a.shape, b.shape
    ca, cb = a.xf.pos, b.xf.pos
    if isinstance(sa, Sphere) and isinstance(sb, Sphere):
        diff = ca - cb
        d = np.linalg.norm(diff)
        rsum = sa.radius + sb.radius
        if d >= rsum:
            return None
        n = diff / (d + _EPS)
        point = cb + n * sb.radius
        return n, point, rsum - d
    if isinstance(sa, Sphere) and isinstance(sb, Box):
        half = sb.h
        lo = cb - half
        hi = cb + half
        closest = np.clip(ca, lo, hi)
        diff = ca - closest
        d = np.linalg.norm(diff)
        if d >= sa.radius:
            if d < _EPS:  # 球心在盒内：沿最大轴推出
                overlap = half - np.abs(ca - cb)
                ax = int(np.argmax(overlap))
                n = np.zeros(3)
                n[ax] = 1.0 if ca[ax] >= cb[ax] else -1.0
                return n, ca, overlap[ax] + sa.radius
            return None
        n = diff / (d + _EPS)
        return n, closest, sa.radius - d
    if isinstance(sa, Box) and isinstance(sb, Sphere):
        m = manifold(b, a)
        if m is None:
            return None
        n, point, depth = m
        return -n, point, depth  # 翻转法线为 b->a
    if isinstance(sa, Box) and isinstance(sb, Box):
        # 轴对齐盒用解析 AABB 流形（稳健、单接触点）；任一方旋转则走
        # GJK/EPA 兜底以尊重真实朝向（旋转盒）。
        if _is_axis_aligned(a.xf) and _is_axis_aligned(b.xf):
            half_a, half_b = sa.h, sb.h
            lo_a, hi_a = ca - half_a, ca + half_a
            lo_b, hi_b = cb - half_b, cb + half_b
            if np.any(hi_a <= lo_b) or np.any(hi_b <= lo_a):
                return None
            # 沿各轴的穿透深度，取最小为分离轴
            pen = np.minimum(hi_a, hi_b) - np.maximum(lo_a, lo_b)
            ax = int(np.argmin(pen))
            n = np.zeros(3)
            mid_a, mid_b = (lo_a + hi_a) / 2, (lo_b + hi_b) / 2
            n[ax] = 1.0 if mid_a[ax] >= mid_b[ax] else -1.0
            point = (np.maximum(lo_a, lo_b) + np.minimum(hi_a, hi_b)) / 2
            return n, point, pen[ax]
    # 通用凸体兜底：GJK + EPA 求穿透法线/深度，覆盖胶囊 / 旋转盒 / 任意混合对。
    # 注：EPA 对「极扁/极大 AABB 地面盒」数值条件差（Minkowski 差过度拉长）；
    # 轴对齐巨地面盒本就走上方解析 AABB 路径，胶囊等圆润体走 EPA 仍稳健。
    colliding, simplex = _gjk(sa, sb, a.xf, b.xf)
    if not colliding:
        return None
    n, depth = epa(sa, sb, a.xf, b.xf, simplex)
    nn = np.linalg.norm(n)
    if nn < _EPS:
        return None
    n = n / nn
    if np.dot(n, ca - cb) < 0:
        n = -n            # 统一为 b → a
    point = ca - n * (depth * 0.5)
    return n, point, float(depth)


class Contact:
    __slots__ = ('a', 'b', 'point', 'normal', 'depth', 'pn',
                 'pt', 'tangent', 'friction', 'restitution', 'vn0', 'k')

    def __init__(self, a, b, point, normal, depth):
        self.a = a
        self.b = b
        self.point = np.asarray(point, dtype=float)
        self.normal = np.asarray(normal, dtype=float)  # 由 b 指向 a
        self.depth = float(depth)
        self.k = 0       # 同一对刚体的第几个接触（warm start 的键序）
        self.pn = 0.0    # 累积法向冲量（warm start）
        self.pt = 0.0    # 累积切向（摩擦）冲量
        self.tangent = None
        self.friction = 0.5
        self.restitution = 0.0
        self.vn0 = 0.0    # 接触前法向相对速度（回弹目标）


class World:
    def __init__(self, gravity=(0.0, -9.8, 0.0), baumgarte=0.2, slop=0.01,
                 sleep_lin=0.05, sleep_ang=0.05, sleep_frames=60):
        self.bodies = []
        self.gravity = np.asarray(gravity, dtype=float)
        self.baumgarte = baumgarte
        self.slop = slop
        self.sleep_lin = sleep_lin
        self.sleep_ang = sleep_ang
        self.sleep_frames = sleep_frames
        self._contacts = {}
        #: 上一次 `step()` 的账本（宽相候选数 / 接触数 / 岛数），用于断言与调参
        self.last_stats = {}

    def add(self, body):
        # 装配期再查一次：有人可能先构造再改 is_static / xf 才 add
        _check_terrain_body(body.shape, body.xf, body.is_static, where='World.add')
        self.bodies.append(body)
        return body

    def step(self, dt, iterations=10):
        # 1) 宽相：**sweep-and-prune**（扫掠剪枝），取代原来的 O(n²) 全对比较。
        #    AABB 每帧只算一次，按 (min[轴], body.id) 排序后单遍扫掠；
        #    轴取"跨度最大"的那根（剪枝效果最好），平手时取轴号小的 ⇒ 确定性。
        aabbs = {b.id: b.aabb() for b in self.bodies}
        pairs, candidates = self._broadphase_sap(aabbs)
        # 2) 窄相：解析流形（球-球 / 球-盒 / 盒-盒AABB）。
        #    GJK + EPA（通用凸体算法）已在 epa()/gjk 中独立验证；此处对受支持
        #    形体对用解析法生成接触以保证求解稳健，把 EPA 推广到所有形体对留待运行时层。
        new_contacts = {}
        for bi, bj in pairs:
            ms = manifolds(bi, bj)
            if not ms:
                continue
            for k, (n, point, depth) in enumerate(ms):
                key = (bi.id, bj.id, k)
                c = Contact(bi, bj, point, n, depth)
                c.k = k
                c.friction = (bi.friction * bj.friction) ** 0.5
                c.restitution = max(bi.restitution, bj.restitution)
                ra = point - bi.xf.pos
                rb = point - bj.xf.pos
                rv0 = (bi.vel + np.cross(bi.ang_vel, ra)) - (bj.vel + np.cross(bj.ang_vel, rb))
                c.vn0 = float(np.dot(rv0, n))
                prev = self._contacts.get(key)
                if prev is not None:
                    c.pn = prev.pn  # warm start
                new_contacts[key] = c
        self._contacts = new_contacts
        # 2.5) **岛管理**：按接触关系把刚体并成连通块，逐岛求解。
        #      岛序 = 岛内最小 body id，岛内接触按 (id_a, id_b) 排序 —— 遍历序
        #      由 id 决定而非容器顺序 ⇒ 打乱 world.bodies 结果仍然逐位相同。
        islands = self._build_islands(new_contacts)
        self.last_stats = {
            'bodies': len(self.bodies),
            'broadphase_candidates': candidates,
            'narrow_pairs': len(pairs),
            'contacts': len(new_contacts),
            'islands': len(islands),
        }
        # 3) 积分速度（重力）
        for b in self.bodies:
            if b.is_static or b.sleeping:
                continue
            b.vel += self.gravity * dt
        # 4) 求解速度约束（顺序冲量 + warm start），逐个岛、岛内定序
        for island in islands:
            for c in island:
                self._apply_impulse(c, c.pn)  # warm start：预施加上一帧累积冲量
        for _ in range(iterations):
            for island in islands:
                for c in island:
                    self._solve_velocity(c, dt)
        # 5) 积分位置 + 休眠
        for b in self.bodies:
            if b.is_static or b.sleeping:
                continue
            b.xf.pos += b.vel * dt
            w = np.linalg.norm(b.ang_vel)
            if w > _EPS:
                dq = _q_from_axis_angle(b.ang_vel / w, w * dt)
                b.xf.quat = _q_normalize(_q_mul(dq, b.xf.quat))
            speed = np.linalg.norm(b.vel)
            aspd = np.linalg.norm(b.ang_vel)
            if speed < self.sleep_lin and aspd < self.sleep_ang:
                b._sleep_frames += 1
                if b._sleep_frames >= self.sleep_frames:
                    b.sleeping = True
                    b.vel = np.zeros(3)
                    b.ang_vel = np.zeros(3)
            else:
                b._sleep_frames = 0

    # ------------------------------------------------------ 宽相（SAP）--
    def _broadphase_sap(self, aabbs):
        """sweep-and-prune 宽相：返回 `(pairs, compared)`。

        `pairs`：真正 AABB 重叠的刚体对，按 `(id_a, id_b)` 升序（id_a < id_b）；
        `compared`：实际做过 AABB 比较的次数（用于证明"不是 O(n²)"）。

        扫掠轴取跨度最大的一根 ⇒ 剪枝最强；跨度平手取轴号小的 ⇒ 确定性。
        纯 Python 实现，无哈希/集合参与遍历序，结果与容器顺序无关。
        """
        bodies = [b for b in self.bodies if not b.is_static]
        statics = [b for b in self.bodies if b.is_static]
        if not bodies:
            return [], 0
        # 参与扫掠的 = 动态体 + 静态体（静态之间不配对）
        items = [(b, aabbs[b.id]) for b in (bodies + statics)]

        # 扫掠轴：取所有 AABB 合并后跨度最大的轴
        lo_all = np.min([lo for _b, (lo, _hi) in items], axis=0)
        hi_all = np.max([hi for _b, (_lo, hi) in items], axis=0)
        axis = int(np.argmax(hi_all - lo_all))

        items.sort(key=lambda it: (it[1][0][axis], it[0].id))
        pairs = []
        compared = 0
        active = []      # [(body, aabb)]：hi 仍可能与后续相交的
        for b, (lo, hi) in items:
            # 剔除所有 hi < 当前 lo 的（它们在扫掠轴上不可能再相交）
            active = [it for it in active if not (it[1][1][axis] < lo[axis])]
            for ob, (olo, ohi) in active:
                compared += 1
                if np.any(hi < olo) or np.any(ohi < lo):
                    continue
                if b.is_static and ob.is_static:
                    continue
                a, bb = (b, ob) if b.id < ob.id else (ob, b)
                pairs.append((a, bb))
            active.append((b, (lo, hi)))
        pairs.sort(key=lambda p: (p[0].id, p[1].id))
        return pairs, compared

    # -------------------------------------------------------- 岛管理 ----
    def _build_islands(self, contacts):
        """按接触关系把刚体并成连通块（岛）。

        返回 `[[Contact, ...], ...]`：岛与岛之间按"岛内最小 body id"升序，
        岛内接触按 `(id_a, id_b)` 升序。静态体不入岛（它是"锚"，不传递岛序）。

        作用：① 逐岛求解让互不相连的堆叠互不干扰（迭代次数不再被最大岛绑架）；
        ② 岛序 + 岛内序都由 **body id** 决定 ⇒ 容器顺序无关 ⇒ 可确定性断言。
        """
        parent = {}

        def find(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]      # 路径压缩
                x = parent[x]
            return x

        def union(x, y):
            rx, ry = find(x), find(y)
            if rx == ry:
                return
            if rx < ry:
                parent[ry] = rx
            else:
                parent[rx] = ry

        # **静态体不入岛**：它是"锚"，不传导连通性 —— 否则两摞互不相连的球
        # 会因为共用同一块地面被并成一个岛，岛就失去隔离意义了。
        for c in contacts.values():
            for b in (c.a, c.b):
                if not b.is_static:
                    parent.setdefault(b.id, b.id)
        for c in contacts.values():
            dyn = [b.id for b in (c.a, c.b) if not b.is_static]
            if len(dyn) == 2:
                union(dyn[0], dyn[1])

        groups = {}
        for key in sorted(contacts.keys()):
            c = contacts[key]
            dyn = [b.id for b in (c.a, c.b) if not b.is_static]
            if not dyn:
                continue                     # 静态-静态：不参与求解，也不成岛
            # 岛的代表元取岛内最小 id（并查集始终挂到更小的根上）
            root = min(find(i) for i in dyn)
            groups.setdefault(root, []).append(c)
        # 岛序：岛内最小 body id；岛内接触已按 key 升序
        ordered = []
        for root in sorted(groups.keys()):
            ordered.append(groups[root])
        return ordered

    def _apply_impulse(self, c, mag):
        if mag <= 0.0:
            return
        a, b = c.a, c.b
        n = c.normal
        ra = c.point - a.xf.pos
        rb = c.point - b.xf.pos
        imp = mag * n
        a.vel += a.inv_mass * imp
        a.ang_vel += a.inv_inertia_world() @ np.cross(ra, imp)
        b.vel -= b.inv_mass * imp
        b.ang_vel -= b.inv_inertia_world() @ np.cross(rb, imp)

    def _solve_velocity(self, c, dt):
        a, b = c.a, c.b
        n = c.normal
        ra = c.point - a.xf.pos
        rb = c.point - b.xf.pos
        inv_a = a.inv_inertia_world()
        inv_b = b.inv_inertia_world()
        # ---- 法向（含回弹 + Baumgarte 位置偏置）----
        va = a.vel + np.cross(a.ang_vel, ra)
        vb = b.vel + np.cross(b.ang_vel, rb)
        rv = va - vb
        vn = np.dot(rv, n)
        rn_a = np.cross(ra, n)
        rn_b = np.cross(rb, n)
        denom_n = a.inv_mass + b.inv_mass \
            + np.dot(rn_a, inv_a @ rn_a) + np.dot(rn_b, inv_b @ rn_b)
        if denom_n < _EPS:
            return
        rest_target = -c.restitution * min(c.vn0, 0.0)
        bias = (self.baumgarte / dt) * max(0.0, c.depth - self.slop)
        target = rest_target + bias
        j = (target - vn) / denom_n
        j_old = c.pn
        c.pn = max(j_old + j, 0.0)
        dj = c.pn - j_old
        imp = dj * n
        a.vel += a.inv_mass * imp
        a.ang_vel += inv_a @ np.cross(ra, imp)
        b.vel -= b.inv_mass * imp
        b.ang_vel -= inv_b @ np.cross(rb, imp)
        # ---- 摩擦（Coulomb：切向冲量夹紧到 ±μ·pn）----
        if c.friction <= 0.0:
            return
        va = a.vel + np.cross(a.ang_vel, ra)
        vb = b.vel + np.cross(b.ang_vel, rb)
        rv = va - vb
        vn = np.dot(rv, n)
        t = rv - vn * n
        tl = np.linalg.norm(t)
        if tl < _EPS:
            return
        t = t / tl
        rt_a = np.cross(ra, t)
        rt_b = np.cross(rb, t)
        denom_t = a.inv_mass + b.inv_mass \
            + np.dot(rt_a, inv_a @ rt_a) + np.dot(rt_b, inv_b @ rt_b)
        if denom_t < _EPS:
            return
        vt = np.dot(rv, t)
        jt = -vt / denom_t
        max_f = c.friction * c.pn
        pt_old = c.pt
        c.pt = np.clip(pt_old + jt, -max_f, max_f)
        djt = c.pt - pt_old
        imt = djt * t
        a.vel += a.inv_mass * imt
        a.ang_vel += inv_a @ np.cross(ra, imt)
        b.vel -= b.inv_mass * imt
        b.ang_vel -= inv_b @ np.cross(rb, imt)

    def wake(self, body):
        body.sleeping = False
        body._sleep_frames = 0
