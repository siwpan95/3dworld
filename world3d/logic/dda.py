# -*- coding: utf-8 -*-
"""3D 体素 DDA（Amanatides & Woo）—— FOV/视线/拾取共用底座。

来源与复用
----------
算法出自 Amanatides & Woo, *A Fast Voxel Traversal Algorithm for Ray Tracing*
(1987)，公共知识级方法。实现参考本仓 demo ``examples/blockworld.py:477
_raycast`` 的 3D DDA（同一算法、同一法线返回语义），抽成无 demo 依赖的
``logic`` 层函数，供 ``fov3d`` / 战斗 LOS / 拾取复用；**没有引入第三方库**。

坐标约定
--------
- 体素 ``(x, y, z)`` 是整数格；射线起点/终点用**浮点世界坐标**。
- ``opaque(x, y, z) -> bool`` 由调用方提供；墙格本身可见（与 ``logic/fov``
  的 2D 语义一致），所以 LOS 到达目标格即返回 True，不再检查目标格 opaque。
"""
from __future__ import annotations

import math

__all__ = ['iter_cells', 'line_of_sight3d', 'visible_through3d']


def iter_cells(origin, target, max_steps=4096):
    """沿 3D DDA 逐格产出 ``(x, y, z)``（含起点与终点格）。"""
    ox, oy, oz = float(origin[0]), float(origin[1]), float(origin[2])
    tx, ty, tz = float(target[0]), float(target[1]), float(target[2])
    ix, iy, iz = math.floor(ox), math.floor(oy), math.floor(oz)
    gx, gy, gz = math.floor(tx), math.floor(ty), math.floor(tz)
    dx, dy, dz = tx - ox, ty - oy, tz - oz
    sx = 1 if dx > 0 else (-1 if dx < 0 else 0)
    sy = 1 if dy > 0 else (-1 if dy < 0 else 0)
    sz = 1 if dz > 0 else (-1 if dz < 0 else 0)
    inf = float('inf')
    tdx = abs(1.0 / dx) if dx else inf
    tdy = abs(1.0 / dy) if dy else inf
    tdz = abs(1.0 / dz) if dz else inf
    tmx = ((ix + 1 - ox) / dx if dx > 0 else
           ((ix - ox) / dx if dx < 0 else inf))
    tmy = ((iy + 1 - oy) / dy if dy > 0 else
           ((iy - oy) / dy if dy < 0 else inf))
    tmz = ((iz + 1 - oz) / dz if dz > 0 else
           ((iz - oz) / dz if dz < 0 else inf))
    x, y, z = int(ix), int(iy), int(iz)
    for _ in range(max_steps):
        yield (x, y, z)
        if (x, y, z) == (int(gx), int(gy), int(gz)):
            return
        if tmx <= tmy and tmx <= tmz:
            x += sx
            tmx += tdx
        elif tmy <= tmz:
            y += sy
            tmy += tdy
        else:
            z += sz
            tmz += tdz
    raise RuntimeError('DDA 超过 max_steps；起点/终点是否退化？')


def line_of_sight3d(opaque, origin, target, max_dist=None):
    """起点到目标格是否通视；目标格本身可见（墙也算“看见”）。"""
    ox, oy, oz = float(origin[0]), float(origin[1]), float(origin[2])
    tx, ty, tz = float(target[0]), float(target[1]), float(target[2])
    gx, gy, gz = math.floor(tx), math.floor(ty), math.floor(tz)
    dx, dy, dz = tx - ox, ty - oy, tz - oz
    total = math.sqrt(dx * dx + dy * dy + dz * dz)
    if max_dist is not None and total > float(max_dist) + 1e-9:
        return False
    if (math.floor(ox), math.floor(oy), math.floor(oz)) == (gx, gy, gz):
        return True
    it = iter_cells(origin, target)
    next(it)                                  # 起点格是视点自身，不参与遮挡
    for cell in it:
        if cell == (gx, gy, gz):
            return True
        if opaque(*cell):
            return False
    return False


def visible_through3d(opaque, origin, target, max_dist=None):
    """``line_of_sight3d`` 的语义别名（与 2D ``visible_through`` 对齐）。"""
    return line_of_sight3d(opaque, origin, target, max_dist=max_dist)
