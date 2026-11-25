# -*- coding: utf-8 -*-
"""3D 体素 A* 测试：26 邻接 / 防斜穿墙角 / 可达性一致 / 确定性。"""
from __future__ import annotations

import math
import sys

from world3d.logic.pathing3d import (NEIGH, allowed_step, astar3d,
                                     flood_fill3d, from_occupancy, octile3d)


def _open(walls, bounds=(-10, 10)):
    lo, hi = bounds
    def p(x, y, z):
        if not (lo <= x <= hi and lo <= y <= hi and lo <= z <= hi):
            return False
        return (x, y, z) not in walls
    return p


def test_open_3d_path():
    p = _open(set())
    path, cost, exp = astar3d(p, (0, 0, 0), (3, 3, 3))
    assert path[0] == (0, 0, 0) and path[-1] == (3, 3, 3)
    assert abs(cost - 3 * math.sqrt(3.0)) < 1e-6, cost
    assert exp > 0
    print('  ok: 空 3D 空间走体对角，cost=3√3')


def test_wall_with_door():
    walls = {(2, y, z) for y in range(-6, 7) for z in range(-6, 7)}
    walls.discard((2, 0, 0))
    p = _open(walls, bounds=(-4, 4))
    path, cost, _ = astar3d(p, (0, 0, 0), (4, 0, 0))
    assert path and (2, 0, 0) in path, '必须经过门洞'
    walls.add((2, 0, 0))
    path2, cost2, _ = astar3d(p, (0, 0, 0), (4, 0, 0))
    assert path2 == [] and cost2 == float('inf')
    print('  ok: 3D 墙/门洞：有洞可达、封死不可达')


def test_vertical_path():
    p = _open(set())
    path, cost, _ = astar3d(p, (0, 0, 0), (0, 5, 0))
    assert path[-1] == (0, 5, 0) and abs(cost - 5.0) < 1e-9
    print('  ok: 垂直上下寻路')


def test_corner_cut_guard():
    walls = {(1, 0, 0), (0, 1, 0)}

    def p(x, y, z):
        if z != 0 or not (0 <= x <= 1 and 0 <= y <= 1):
            return False
        return (x, y, z) not in walls

    assert not allowed_step(p, 0, 0, 0, 1, 1, 0), '两实心块夹缝不能斜穿'
    path, cost, _ = astar3d(p, (0, 0, 0), (1, 1, 0))
    assert path == [], '2x2 封闭盒内被两块墙夹住时无路'
    print('  ok: 3D 防斜穿墙角（面/边中间格检查）')


def test_flood_fill_matches_open_cells():
    p = _open(set(), bounds=(0, 2))
    cells = flood_fill3d(p, (0, 0, 0))
    assert len(cells) == 27, len(cells)
    print('  ok: 3x3x3 空地洪水填充 27 格')


def test_octile3d():
    assert abs(octile3d((0, 0, 0), (1, 0, 0)) - 1.0) < 1e-9
    assert abs(octile3d((0, 0, 0), (1, 1, 0)) - math.sqrt(2.0)) < 1e-9
    assert abs(octile3d((0, 0, 0), (1, 1, 1)) - math.sqrt(3.0)) < 1e-9
    print('  ok: octile3d 轴/面对角/体对角')


def test_from_occupancy():
    # 3x3x3：x=1 整层实心（occ=1），其余空
    w = h = d = 3
    occ = bytearray(w * h * d)
    for y in range(h):
        for z in range(d):
            occ[(y * d + z) * w + 1] = 1
    p = from_occupancy(occ, w, h, d)
    assert not p(1, 1, 1) and p(0, 1, 1) and not p(-1, 1, 1)
    assert astar3d(p, (0, 1, 1), (2, 1, 1))[0] == []
    print('  ok: cave_occupancy 扁平编码 → passable 回调')


def test_deterministic_path():
    walls = {(1, 1, 0), (2, 1, 0)}
    p = _open(walls)
    a = astar3d(p, (0, 0, 0), (3, 2, 1))
    b = astar3d(p, (0, 0, 0), (3, 2, 1))
    assert a[0] == b[0] and a[1] == b[1]
    print('  ok: 同输入同路径/同代价')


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
    print('[test_pathing3d] %d/%d passed' % (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_PATHING3D_TESTS_FAILED')
        return 1
    print('ALL_PATHING3D_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
