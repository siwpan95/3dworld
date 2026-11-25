# -*- coding: utf-8 -*-
"""3D 体素视野（上下左右全方向）—— 复用 ``logic.dda`` 的射线，不另写 raycaster。

与 2D ``logic/fov.py`` 的关系
-----------------------------
2D 版用 recursive shadowcasting；3D 版用 **逐格 DDA 射线**（``dda.iter_cells``），
因为 3D shadowcasting 的象限/斜率扩张实现复杂，而本项目已经有
``blockworld._raycast`` 同款 DDA。这里只做“多射线扇面 + 距离账 + 缓存”，
射线本体在 ``logic/dda.py``，避免第三套 raycaster。

语义
----
- ``opaque(x, y, z) -> bool``；墙格本身可见（能“看见墙”），墙后不可见。
- 返回 ``{(x,y,z): dist2}``，距离为整数格平方欧氏距离，``<= radius^2``。
- 目标格本身 opaque 时仍算可见；起点格始终可见。
"""
from __future__ import annotations

import time

from .dda import line_of_sight3d, visible_through3d

__all__ = ['compute_fov3d', 'visible_through3d', 'Fov3DCache']


def compute_fov3d(opaque, origin, radius):
    """以 ``origin=(x,y,z)`` 格为中心，返回 3D 可见格 dict。

    ``origin`` 用整数格坐标；射线起点取格中心 ``(x+0.5, y+0.5, z+0.5)``。
    """
    ox, oy, oz = int(origin[0]), int(origin[1]), int(origin[2])
    r = int(radius)
    r2 = r * r
    eye = (ox + 0.5, oy + 0.5, oz + 0.5)
    vis = {}
    for dz in range(-r, r + 1):
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                d2 = dx * dx + dy * dy + dz * dz
                if d2 > r2:
                    continue
                cell = (ox + dx, oy + dy, oz + dz)
                target = (cell[0] + 0.5, cell[1] + 0.5, cell[2] + 0.5)
                if line_of_sight3d(opaque, eye, target, max_dist=r + 0.5):
                    vis[cell] = d2
    return vis


class Fov3DCache:
    """移动时刷新、每帧只查表的 3D FOV 缓存（给实时 demo 用）。"""

    def __init__(self, radius=12):
        self.radius = int(radius)
        self.cells = {}
        self.origin = None
        self.calls = 0
        self.last_ms = 0.0

    def update(self, opaque, origin):
        t0 = time.perf_counter()
        self.cells = compute_fov3d(opaque, origin, self.radius)
        self.origin = tuple(int(v) for v in origin)
        self.calls += 1
        self.last_ms = (time.perf_counter() - t0) * 1000.0
        return self.cells

    def visible(self, x, y=None, z=None):
        if y is None:
            cell = tuple(x)
        else:
            cell = (int(x), int(y), int(z))
        return cell in self.cells

    def stats(self):
        return {'calls': self.calls, 'last_ms': self.last_ms,
                'radius': self.radius, 'cells': len(self.cells),
                'origin': self.origin}
