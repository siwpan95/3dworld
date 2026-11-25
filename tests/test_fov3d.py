# -*- coding: utf-8 -*-
"""3D 体素 FOV 测试：上下左右 + 墙后不漏光 + DDA 一致性。

`python -m tests.test_fov3d` 直接跑。FOV3D 的射线本体复用
``logic.dda``（blockworld._raycast 同款 Amanatides & Woo DDA），
本测试只验证 3D 语义与缓存能力账。
"""
from __future__ import annotations

import sys

from world3d.logic.dda import line_of_sight3d, visible_through3d
from world3d.logic.fov3d import Fov3DCache, compute_fov3d


def _opaque(walls):
    return lambda x, y, z: (x, y, z) in walls


def test_open_field_sphere():
    vis = compute_fov3d(_opaque(set()), (0, 0, 0), 4)
    assert vis[(0, 0, 0)] == 0
    assert vis[(4, 0, 0)] == 16
    assert vis[(0, 4, 0)] == 16
    assert vis[(0, 0, 4)] == 16
    assert (4, 1, 0) not in vis, '17 > 16 超出半径'
    assert (5, 0, 0) not in vis
    print('  ok: 空球全可见（上/下/左/右/前/后）')


def test_wall_blocks_behind():
    wall = {(3, y, z) for y in range(-8, 9) for z in range(-8, 9)}
    vis = compute_fov3d(_opaque(wall), (0, 0, 0), 8)
    assert (3, 0, 0) in vis, '墙格本身可见'
    assert (4, 0, 0) not in vis, '墙后正后方不可见'
    assert (4, 0, 2) not in vis, '墙后偏移不可见'
    print('  ok: 整墙截断（墙可见、墙后不可见）')


def test_door_slit_3d():
    wall = {(3, y, z) for y in range(-8, 9) for z in range(-8, 9)}
    wall.discard((3, 0, 0))
    vis = compute_fov3d(_opaque(wall), (0, 0, 0), 8)
    assert (4, 0, 0) in vis, '门缝正后方可见'
    assert (5, 0, 0) in vis, '门缝深处可见'
    assert (4, 3, 0) not in vis, '门缝侧向大偏移被墙挡住'
    print('  ok: 门缝在 3D 中锥形展开、侧向仍遮挡')


def test_vertical_hole():
    # y=2 的整层地板，只留 (0,2,0) 一个洞；从上往下/从下往上都靠这个洞。
    floor = {(x, 2, z) for x in range(-6, 7) for z in range(-6, 7)}
    floor.discard((0, 2, 0))
    vis = compute_fov3d(_opaque(floor), (0, 0, 0), 6)
    assert (0, 4, 0) in vis, '隔着洞能看见上方'
    assert (2, 4, 0) not in vis, '被 y=2 实心层挡住'
    print('  ok: 垂直方向靠洞可见，实心层截断')


def test_dda_deterministic_and_los():
    walls = {(2, 0, 0), (2, 1, 0), (0, 2, 1)}
    op = _opaque(walls)
    a = line_of_sight3d(op, (0.5, 0.5, 0.5), (4.5, 0.5, 0.5), max_dist=6)
    b = line_of_sight3d(op, (0.5, 0.5, 0.5), (4.5, 0.5, 0.5), max_dist=6)
    assert a == b is False, 'x=2 的墙必须在到达 (4,0,0) 前截断'
    assert visible_through3d(op, (0.5, 0.5, 0.5), (2.5, 0.5, 0.5)) is True, '墙格本身可见'
    print('  ok: DDA LOS 确定、墙格可见、墙后不可见')


def test_cache_ledger():
    c = Fov3DCache(radius=3)
    cells = c.update(_opaque(set()), (0, 0, 0))
    assert c.visible(3, 0, 0) and not c.visible(4, 0, 0)
    st = c.stats()
    assert st['calls'] == 1 and st['radius'] == 3 and st['cells'] == len(cells)
    print('  ok: Fov3DCache 缓存/查询/能力账')


def test_wall_target_visible_even_if_opaque():
    wall = {(1, 0, 0)}
    vis = compute_fov3d(_opaque(wall), (0, 0, 0), 3)
    assert (1, 0, 0) in vis, '墙格本身必须进入可见集合'
    assert (2, 0, 0) not in vis
    print('  ok: opaque 目标格仍算“看见墙”')


def test_origin_always_visible():
    wall = {(0, 0, 0)}  # 视点自身在墙里也要返回自己
    vis = compute_fov3d(_opaque(wall), (0, 0, 0), 1)
    assert (0, 0, 0) in vis
    print('  ok: 视点自身始终可见')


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
    print('[test_fov3d] %d/%d passed' % (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_FOV3D_TESTS_FAILED')
        return 1
    print('ALL_FOV3D_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
