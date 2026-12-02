# -*- coding: utf-8 -*-
"""地形碰撞测试：与可见网格逐点一致 / 法线 / 球接触 / 射线 / 扫掠。

**最重要的那条**是 ``test_height_matches_rendered_mesh``：把 ``geometry.heightfield``
真建出来的三角网格当参照，逐三角形取重心采样点，断言碰撞面高度与之相等。
高度场碰撞最容易出的错就是"看起来很对、但格心差半个起伏"——那条测试专治这个。

零 GL、纯标准库。
"""
from __future__ import annotations

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.engine import geometry as G
from world3d.logic.terrain_collision import HeightFieldCollider


def _flat(n=4, h=0.0):
    return [[h] * n for _ in range(n)]


def _ramp(n=4, kx=0.0, kz=0.0):
    return [[kx * c + kz * r for c in range(n)] for r in range(n)]


def _hump(rows=5, cols=6):
    """有鞍点的地形：专门用来区分"分段平面"与"双线性"。"""
    return [[math.sin(c * 0.9) * 2.0 + (r % 2) * 1.5 for c in range(cols)]
            for r in range(rows)]


# ------------------------------------------------------- 与可见网格一致
def test_height_matches_rendered_mesh():
    """逐三角形重心采样：碰撞面高度必须等于 ``geometry.heightfield`` 的面。"""
    hm = _hump(5, 6)
    width, depth, height, y_base = 10.0, 8.0, 3.0, 0.5
    md = G.heightfield(hm, width=width, depth=depth, height=height, y_base=y_base)
    hf = HeightFieldCollider.from_extents(hm, width=width, depth=depth,
                                          height=height, y_base=y_base)

    pos = md.positions
    idx = md.indices
    assert len(idx) % 3 == 0
    worst = 0.0
    for k in range(0, len(idx), 3):
        a, b, c = idx[k], idx[k + 1], idx[k + 2]
        pa = pos[a * 3:a * 3 + 3]
        pb = pos[b * 3:b * 3 + 3]
        pc = pos[c * 3:c * 3 + 3]
        for bary in ((1 / 3, 1 / 3, 1 / 3), (0.6, 0.2, 0.2), (0.2, 0.6, 0.2),
                     (0.2, 0.2, 0.6), (0.45, 0.45, 0.1)):
            x = bary[0] * pa[0] + bary[1] * pb[0] + bary[2] * pc[0]
            y = bary[0] * pa[1] + bary[1] * pb[1] + bary[2] * pc[1]
            z = bary[0] * pa[2] + bary[1] * pb[2] + bary[2] * pc[2]
            got = hf.height_at(x, z)
            worst = max(worst, abs(got - y))
    assert worst < 1e-9, f'碰撞面与渲染面最大偏差 {worst:.3e}（应逐点相同）'


def test_face_normal_matches_mesh_triangle_normal():
    hm = _hump(4, 5)
    md = G.heightfield(hm, width=8.0, depth=6.0, height=2.0)
    hf = HeightFieldCollider.from_extents(hm, width=8.0, depth=6.0, height=2.0)
    pos, idx = md.positions, md.indices
    for k in range(0, len(idx), 3):
        a, b, c = idx[k], idx[k + 1], idx[k + 2]
        pa = pos[a * 3:a * 3 + 3]
        pb = pos[b * 3:b * 3 + 3]
        pc = pos[c * 3:c * 3 + 3]
        e1 = [pb[i] - pa[i] for i in range(3)]
        e2 = [pc[i] - pa[i] for i in range(3)]
        nx = e1[1] * e2[2] - e1[2] * e2[1]
        ny = e1[2] * e2[0] - e1[0] * e2[2]
        nz = e1[0] * e2[1] - e1[1] * e2[0]
        ln = math.sqrt(nx * nx + ny * ny + nz * nz)
        nx, ny, nz = nx / ln, ny / ln, nz / ln
        if ny < 0:
            nx, ny, nz = -nx, -ny, -nz
        x = (pa[0] + pb[0] + pc[0]) / 3.0
        z = (pa[2] + pb[2] + pc[2]) / 3.0
        n = hf.face_normal_at(x, z)
        for i in range(3):
            assert abs(n[i] - (nx, ny, nz)[i]) < 1e-9, (k, n, (nx, ny, nz))


# ---------------------------------------------------------------- 采样
def test_height_reproduces_linear_ramp_exactly():
    hf = HeightFieldCollider(_ramp(6, kx=1.5, kz=-0.75), tile=(1.0, 1.0))
    for x, z in ((0.0, 0.0), (1.3, 2.7), (3.9, 4.1), (5.0, 5.0)):
        want = 1.5 * x - 0.75 * z
        assert abs(hf.height_at(x, z) - want) < 1e-9, (x, z, hf.height_at(x, z), want)


def test_from_extents_centers_and_scales():
    hf = HeightFieldCollider.from_extents(_ramp(3, kx=1.0), width=8.0, depth=4.0,
                                          height=2.0, y_base=1.0)
    x0, x1, z0, z1 = hf.bounds
    assert (x0, x1, z0, z1) == (-4.0, 4.0, -2.0, 2.0), hf.bounds
    # 列 0 在 x=-4（高度 0），列 2 在 x=+4（高度 2*2=4 ... 见下）
    assert abs(hf.height_at(-4.0, 0.0) - 1.0) < 1e-9        # y_base + 0*2
    assert abs(hf.height_at(4.0, 0.0) - (1.0 + 2 * 2.0)) < 1e-9


def test_height_clamped_outside_footprint():
    hf = HeightFieldCollider(_ramp(4, kx=1.0), tile=(1.0, 1.0))
    assert abs(hf.height_at(-9.0, 0.0)) < 1e-9
    assert abs(hf.height_at(99.0, 0.0) - 3.0) < 1e-9


def test_non_square_cells_supported():
    hf = HeightFieldCollider(_ramp(3, kx=1.0), tile=(2.0, 0.5))
    assert abs(hf.height_at(2.0, 0.0) - 1.0) < 1e-9      # x=2 → 列 1
    assert abs(hf.height_at(0.0, 1.0) - 0.0) < 1e-9      # z=1 → 行 2


# ---------------------------------------------------------------- 法线
def test_flat_field_normals_are_up():
    hf = HeightFieldCollider(_flat(), tile=(1.0, 1.0))
    for fn in (hf.normal_at, hf.face_normal_at):
        nx, ny, nz = fn(1.5, 1.5)
        assert abs(nx) < 1e-12 and abs(nz) < 1e-12 and abs(ny - 1.0) < 1e-12


def test_smooth_normal_matches_analytic_gradient():
    hf = HeightFieldCollider(_ramp(6, kx=0.5), tile=(1.0, 1.0))
    nx, ny, nz = hf.normal_at(2.4, 1.7)
    inv = 1.0 / math.sqrt(1.25)
    assert abs(nx - (-0.5 * inv)) < 1e-9 and abs(ny - inv) < 1e-9 and abs(nz) < 1e-12


def test_smooth_normal_is_constant_on_linear_field():
    hf = HeightFieldCollider(_ramp(8, kx=0.8, kz=0.3), tile=(1.0, 1.0))
    ref = hf.normal_at(0.5, 0.5)
    for x, z in ((1.9, 2.1), (3.3, 4.7), (6.1, 6.9)):
        n = hf.normal_at(x, z)
        assert all(abs(n[i] - ref[i]) < 1e-9 for i in range(3)), (x, z, n)


# ---------------------------------------------------------------- 球接触
def test_sphere_contact_on_flat_ground():
    hf = HeightFieldCollider(_flat(), tile=(1.0, 1.0))
    hit = hf.sphere_contact((1.5, 0.9, 1.5), 1.0)
    assert hit is not None
    n, depth = hit
    assert abs(depth - 0.1) < 1e-6, depth
    assert n[1] > 0.99, n
    assert hf.sphere_contact((1.5, 1.01, 1.5), 1.0) is None


def test_sphere_contact_sees_cliff_face():
    """球心在低侧、半径够到高侧墙面：只查中心高度会判成"没碰"。"""
    heights = [[0.0, 0.0, 5.0]] * 3
    hf = HeightFieldCollider(heights, tile=(1.0, 1.0))
    center = (1.55, 4.5, 1.0)
    assert hf.depth_at(center[0], center[2], center[1]) > 1.0, '前提：球心远高于本地表'
    hit = hf.sphere_contact(center, 1.0)
    assert hit is not None, '应当碰到崖面'
    n, depth = hit
    assert n[0] < -0.3, f'法线应把球推离崖面（-x），实际 {n}'
    assert depth > 0.0


def test_sphere_below_surface_pushed_up():
    hf = HeightFieldCollider(_flat(h=2.0), tile=(1.0, 1.0))
    hit = hf.sphere_contact((1.5, 1.5, 1.5), 0.5)
    assert hit is not None
    n, depth = hit
    assert n[1] > 0.9 and depth > 0.5, (n, depth)


# ---------------------------------------------------------------- 射线
def test_raycast_down_returns_exact_height():
    hf = HeightFieldCollider(_ramp(6, kx=0.5), tile=(1.0, 1.0))
    res = hf.raycast((2.4, 10.0, 1.2), (0.0, -1.0, 0.0))
    assert res is not None
    t, p, n = res
    assert abs(p[1] - 0.5 * 2.4) < 1e-6, p
    assert abs(t - (10.0 - 0.5 * 2.4)) < 1e-6


def test_raycast_upward_and_outside_miss():
    hf = HeightFieldCollider(_flat(), tile=(1.0, 1.0))
    assert hf.raycast((1.5, 0.5, 1.5), (0.0, 1.0, 0.0)) is None
    assert hf.raycast((-1.0, 10.0, 1.0), (0.0, -1.0, 0.0)) is None


def test_raycast_across_cells_returns_first_hit():
    """沿 +z 飞过 2 格：命中点必须是解析解的 z，不能是"某格边界"。

    DDA 的价值就在这里——固定步长采样会在格边界上取近似值。
    """
    heights = [[0.5 * r for _ in range(4)] for r in range(5)]   # h = 0.5*z
    hf = HeightFieldCollider(heights, tile=(1.0, 1.0))
    res = hf.raycast((1.5, 1.0, 0.1), (0.0, 0.0, 1.0), max_t=20.0)
    assert res is not None, '水平射线应命中上升的斜坡'
    t, p, n = res
    assert abs(p[2] - 2.0) < 1e-6, f'命中 z 应为 2.0（0.5*z=1.0），实际 {p}'
    assert abs(t - 1.9) < 1e-6, t
    assert n[1] > 0.5 and n[2] < 0.0, n


def test_raycast_zero_direction_raises():
    hf = HeightFieldCollider(_flat(), tile=(1.0, 1.0))
    try:
        hf.raycast((1.0, 1.0, 1.0), (0.0, 0.0, 0.0))
    except ValueError:
        pass
    else:
        raise AssertionError('零方向应抛 ValueError')


# ---------------------------------------------------------------- 扫掠
def test_sweep_sphere_detects_falling_hit():
    hf = HeightFieldCollider(_flat(), tile=(1.0, 1.0))
    res = hf.sweep_sphere((1.5, 1.0, 1.5), 0.5, (0.0, -20.0, 0.0), dt=0.1)
    assert res is not None
    f, n = res
    assert 0.0 < f <= 1.0 and n[1] > 0.9, (f, n)


def test_sweep_returns_none_when_far_or_still():
    hf = HeightFieldCollider(_flat(), tile=(1.0, 1.0))
    assert hf.sweep_sphere((1.5, 50.0, 1.5), 0.5, (0.0, -1.0, 0.0), dt=0.1) is None
    assert hf.sweep_sphere((1.5, 0.2, 1.5), 0.5, (0.0, 0.0, 0.0), dt=0.1) is None


def test_sweep_reports_exact_time_of_impact():
    """平地垂直下落：接触时刻有解析解，扫掠必须给出它（不是"帧末"）。"""
    hf = HeightFieldCollider(_flat(n=16), tile=(1.0, 1.0))
    r, vy, dt = 0.5, -20.0, 1.0 / 60.0
    y0 = 0.8                                   # 触地条件 y = r
    want_t = (y0 - r) / abs(vy) / dt           # = 0.9
    res = hf.sweep_sphere((3.5, y0, 3.5), r, (0.0, vy, 0.0), dt)
    assert res is not None
    assert abs(res[0] - want_t) < 0.02, f'期望 {want_t:.4f}，得到 {res[0]:.4f}'


def test_sweep_does_not_tunnel_through_thin_ridge():
    """1 格宽窄脊 + 625 m/帧：旧子步实现在这里**直接漏掉**（射线证明路径穿过）。

    这是换用保守推进的直接理由——不是"理论上更好"，是实测真漏。
    """
    heights = [[0.0] * 8 for _ in range(8)]
    for r in range(8):
        heights[r][4] = 1.0                    # x=4 一列抬到 1.0
    hf = HeightFieldCollider(heights, tile=(1.0, 1.0))
    center = (2.0, 1.0, 4.5)                   # 球心与脊顶同高，r=0.2 必碰
    speed, dt = 37500.0, 1.0 / 60.0            # 位移 625 m/帧
    ray = hf.raycast(center, (1.0, 0.0, 0.0), max_t=speed * dt)
    assert ray is not None, '前提：路径确实穿过窄脊'
    res = hf.sweep_sphere(center, 0.2, (speed, 0.0, 0.0), dt)
    assert res is not None, '高速穿过窄脊时漏检（这正是旧实现的缺陷）'
    assert 0.0 < res[0] < 0.1, res


def test_sweep_tangential_flight_has_no_phantom_contact():
    """贴地高速平行飞掠：永不接触，不许因为迭代耗尽而报"幽灵接触"。

    这是保守推进第一版的真实缺陷：只有 ``d/|v|`` 步长时，近平行运动的空步长
    会耗光迭代预算，最后吐出一个不存在的接触。修法是几何剔除（可证明的早退）。
    """
    hf = HeightFieldCollider(_flat(n=16), tile=(1.0, 1.0))
    for speed in (30.0, 3000.0, 300000.0):
        res = hf.sweep_sphere((-0.5, 0.6, 8.0), 0.5, (speed, 0.0, 0.0), 1.0 / 60.0)
        assert res is None, f'速度 {speed} 时报了幽灵接触：{res}'


def test_sweep_geometric_rejection_costs_zero_queries():
    """几何剔除生效时应当**一次**距离查询都不做（可证明不碰）。"""
    class Counting(HeightFieldCollider):
        n = 0

        def distance_to(self, *a, **k):
            type(self).n += 1
            return super().distance_to(*a, **k)

    hf = Counting(_flat(n=16), tile=(1.0, 1.0))
    type(hf).n = 0
    assert hf.sweep_sphere((0.0, 50.0, 8.0), 0.5, (3000.0, 0.0, 0.0), 1 / 60.0) is None
    assert type(hf).n == 0, f'本可剔除却做了 {type(hf).n} 次距离查询'


# ---------------------------------------------------------------- 健壮性
def test_invalid_inputs_rejected():
    for bad in ([[0.0]], [[0.0, 0.0], [0.0]], []):
        try:
            HeightFieldCollider(bad)
        except (ValueError, IndexError):
            pass
        else:
            raise AssertionError(f'非法高度场应抛错：{bad!r}')
    try:
        HeightFieldCollider(_flat(), tile=(0.0, 1.0))
    except ValueError:
        pass
    else:
        raise AssertionError('tile 为 0 应抛错')


def test_queries_are_pure_and_repeatable():
    hf = HeightFieldCollider(_ramp(5, kx=0.3, kz=0.2), tile=(1.5, 1.5))
    a = (hf.height_at(2.0, 3.0), hf.normal_at(2.0, 3.0), hf.face_normal_at(2.0, 3.0),
         hf.raycast((2.0, 9.0, 3.0), (0.0, -1.0, 0.0)))
    b = (hf.height_at(2.0, 3.0), hf.normal_at(2.0, 3.0), hf.face_normal_at(2.0, 3.0),
         hf.raycast((2.0, 9.0, 3.0), (0.0, -1.0, 0.0)))
    assert a == b, '同输入必须同输出（含浮点元组精确相等）'


# ---------------------------------------------------------------- 与 PhysicsWorld
def test_physicsworld_steps_body_onto_heightfield():
    from world3d.engine.physics import Body, PhysicsWorld

    hf = HeightFieldCollider.from_extents(_flat(8, h=0.0), width=7.0, depth=7.0,
                                          height=1.0)
    world = PhysicsWorld(gravity=-22.0)
    world.attach_heightfield(hf)
    body = world.add_body(Body(position=(0.0, 2.0, 0.0), half=(0.3, 0.4, 0.3)))
    for _ in range(180):
        world.step(1.0 / 60.0)
    assert body.on_ground, f'盒体没有落到地形上：{body}'
    assert abs(body.position[1] - 0.4) < 0.06, body.position


def test_ground_height_prefers_higher_surface():
    from world3d.engine.geometry import AABB
    from world3d.engine.physics import PhysicsWorld

    hf = HeightFieldCollider.from_extents(_flat(8, h=0.0), width=7.0, depth=7.0,
                                          height=1.0, y_base=-2.0)
    world = PhysicsWorld()
    world.attach_heightfield(hf)
    assert abs(world.ground_height(0.0, 0.0) - (-2.0)) < 1e-6
    world.add_static(AABB.from_center_half((0.0, 1.0, 0.0), (1.0, 0.1, 1.0)), 'platform')
    assert abs(world.ground_height(0.0, 0.0) - 1.1) < 1e-6


def main() -> int:
    tests = [
        test_height_matches_rendered_mesh,
        test_face_normal_matches_mesh_triangle_normal,
        test_height_reproduces_linear_ramp_exactly,
        test_from_extents_centers_and_scales,
        test_height_clamped_outside_footprint,
        test_non_square_cells_supported,
        test_flat_field_normals_are_up,
        test_smooth_normal_matches_analytic_gradient,
        test_smooth_normal_is_constant_on_linear_field,
        test_sphere_contact_on_flat_ground,
        test_sphere_contact_sees_cliff_face,
        test_sphere_below_surface_pushed_up,
        test_raycast_down_returns_exact_height,
        test_raycast_upward_and_outside_miss,
        test_raycast_across_cells_returns_first_hit,
        test_raycast_zero_direction_raises,
        test_sweep_sphere_detects_falling_hit,
        test_sweep_returns_none_when_far_or_still,
        test_sweep_reports_exact_time_of_impact,
        test_sweep_does_not_tunnel_through_thin_ridge,
        test_sweep_tangential_flight_has_no_phantom_contact,
        test_sweep_geometric_rejection_costs_zero_queries,
        test_invalid_inputs_rejected,
        test_queries_are_pure_and_repeatable,
        test_physicsworld_steps_body_onto_heightfield,
        test_ground_height_prefers_higher_surface,
    ]
    failed = []
    for t in tests:
        print(t.__name__)
        try:
            t()
            print(f'  ok: {t.__name__}')
        except Exception as e:            # noqa: BLE001
            failed.append((t.__name__, e))
            import traceback
            traceback.print_exc()
            print(f'  FAIL: {e}')
    print('-' * 60)
    print(f'[test_terrain_collision] {len(tests) - len(failed)}/{len(tests)} 通过')
    if failed:
        for n, e in failed:
            print(f'FAILED {n}: {e}')
        return 1
    print('ALL_TERRAIN_COLLISION_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
