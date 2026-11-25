# -*- coding: utf-8 -*-
"""体素球体碰撞/滑动测试：墙阻挡、沿墙滑动、落地、边界、防穿透。"""
from __future__ import annotations

import sys

from world3d.logic.voxel_collision import move_sphere, solid_at, sphere_hits


def _world(n=8):
    return bytearray(n * n * n), n, n, n


def _set(occ, w, h, d, x, y, z, v=1):
    occ[(y * d + z) * w + x] = v


def test_empty_move():
    occ, w, h, d = _world()
    c, hit = move_sphere(occ, w, h, d, (2.5, 2.5, 2.5), 0.3, (1.0, 0.0, 0.0))
    assert abs(c[0] - 3.5) < 1e-9 and not any(hit)
    print('  ok: 空世界完整移动')


def test_wall_blocks_x():
    occ, w, h, d = _world()
    for y in range(h):
        for z in range(d):
            _set(occ, w, h, d, 4, y, z)
    c, hit = move_sphere(occ, w, h, d, (2.5, 2.5, 2.5), 0.3,
                         (3.0, 0.0, 0.0), substeps=8)
    assert c[0] < 4.0 and hit[0], (c, hit)
    print('  ok: 整墙阻挡 X 轴')


def test_slide_along_wall():
    occ, w, h, d = _world()
    for y in range(h):
        for z in range(d):
            _set(occ, w, h, d, 4, y, z)
    c, hit = move_sphere(occ, w, h, d, (2.5, 2.5, 2.5), 0.3,
                         (3.0, 1.2, 0.0), substeps=8)
    assert hit[0] and not hit[1]
    assert abs(c[1] - 3.7) < 1e-9, c
    print('  ok: 撞墙后沿 Y 轴滑动')


def test_ground_support():
    occ, w, h, d = _world()
    for x in range(w):
        for z in range(d):
            _set(occ, w, h, d, x, 0, z)
    c, hit = move_sphere(occ, w, h, d, (2.5, 1.1, 2.5), 0.3,
                         (0.0, -1.0, 0.0), substeps=10)
    assert hit[1] and c[1] > 0.29, (c, hit)
    print('  ok: 地面支撑（下落被挡）')


def test_bounds_solid():
    occ, w, h, d = _world()
    assert solid_at(occ, w, h, d, -1, 2, 2)
    assert solid_at(occ, w, h, d, 2, 2, d)
    c, hit = move_sphere(occ, w, h, d, (1.5, 2.5, 2.5), 0.3,
                         (-2.0, 0.0, 0.0), substeps=8)
    assert hit[0] and c[0] >= 0.3, c
    print('  ok: 越界视为实心，不能穿出世界')


def test_no_tunneling_with_substeps():
    occ, w, h, d = _world()
    for y in range(h):
        for z in range(d):
            _set(occ, w, h, d, 4, y, z)
    c, hit = move_sphere(occ, w, h, d, (2.5, 2.5, 2.5), 0.3,
                         (5.0, 0.0, 0.0), substeps=20)
    assert hit[0] and c[0] < 4.0, c
    print('  ok: 子步防高速穿透')


def test_deterministic():
    occ, w, h, d = _world()
    _set(occ, w, h, d, 3, 3, 3)
    a = move_sphere(occ, w, h, d, (2.5, 2.5, 2.5), 0.3, (2.0, 0.7, 0.2))
    b = move_sphere(occ, w, h, d, (2.5, 2.5, 2.5), 0.3, (2.0, 0.7, 0.2))
    assert a == b
    print('  ok: 同输入同结果')


def main():
    tests = [(name, fn) for name, fn in sorted(globals().items())
             if name.startswith('test_') and callable(fn)]
    failed = []
    for name, fn in tests:
        try:
            fn()
        except AssertionError as exc:
            failed.append((name, exc))
            print('  FAIL: %s: %s' % (name, exc))
        except Exception as exc:                            # noqa: BLE001
            failed.append((name, exc))
            print('  ERROR: %s: %s' % (type(exc).__name__, exc))
    print('=' * 60)
    print('[test_voxel_collision] %d/%d passed' % (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_VOXEL_COLLISION_TESTS_FAILED')
        return 1
    print('ALL_VOXEL_COLLISION_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
