# -*- coding: utf-8 -*-
"""3D 体素 A* 寻路 —— 扩展 ``core/pathing_core`` 的 2D A* 口径。

复用不重写
----------
- 启发式仍是``pathing_core`` 的“对角距离”思想的 3D 版（octile3d）；
- 代价、A* 主循环、came/g 表沿用同一结构；
- 新增 26 邻接与 **3D 防斜穿墙角**：轴向移动永远允许；对角/体对角移动要求
  所有“真子集”中间格都可走（面邻接 + 边邻接），不允许从两个实心块的缝里挤过去。

坐标：``passable(x, y, z) -> bool``；``start`` / ``goal`` 是整数格。
"""
from __future__ import annotations

import heapq
import math

__all__ = ['NEIGH', 'octile3d', 'allowed_step', 'astar3d', 'flood_fill3d',
           'from_occupancy']

SQRT2 = math.sqrt(2.0)
SQRT3 = math.sqrt(3.0)
NEIGH = tuple(
    (dx, dy, dz, math.sqrt(dx * dx + dy * dy + dz * dz))
    for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
    if (dx, dy, dz) != (0, 0, 0)
)


def octile3d(a, b):
    """3D 八分位距离：三轴排序后按 1 / √2 / √3 加权。"""
    d = sorted((abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2])),
               reverse=True)
    return d[0] + (SQRT2 - 1.0) * d[1] + (SQRT3 - SQRT2) * d[2]


def allowed_step(passable, x, y, z, dx, dy, dz):
    """3D 防斜穿墙角：所有真子集中间格都必须可走。"""
    axes = []
    if dx:
        axes.append((dx, 0, 0))
    if dy:
        axes.append((0, dy, 0))
    if dz:
        axes.append((0, 0, dz))
    k = len(axes)
    if k <= 1:
        return True
    for mask in range(1, (1 << k) - 1):
        nx = x + sum(axes[i][0] for i in range(k) if mask & (1 << i))
        ny = y + sum(axes[i][1] for i in range(k) if mask & (1 << i))
        nz = z + sum(axes[i][2] for i in range(k) if mask & (1 << i))
        if not passable(nx, ny, nz):
            return False
    return True


def astar3d(passable, start, goal, max_expansions=200000):
    """26 邻接 A*；返回 ``(path, cost, expansions)``，不可达返回 ``([], inf, n)``。"""
    start = tuple(int(v) for v in start)
    goal = tuple(int(v) for v in goal)
    if not passable(*start) or not passable(*goal):
        return [], float('inf'), 0
    if start == goal:
        return [start], 0.0, 1

    open_heap = [(octile3d(start, goal), 0.0, start)]
    g = {start: 0.0}
    came = {}
    expansions = 0
    while open_heap and expansions < max_expansions:
        _, gcur, cur = heapq.heappop(open_heap)
        if cur == goal:
            path = [cur]
            while cur in came:
                cur = came[cur]
                path.append(cur)
            path.reverse()
            return path, gcur, expansions
        if gcur > g.get(cur, float('inf')) + 1e-9:
            continue
        expansions += 1
        for dx, dy, dz, cost in NEIGH:
            nxt = (cur[0] + dx, cur[1] + dy, cur[2] + dz)
            if not passable(*nxt):
                continue
            if not allowed_step(passable, cur[0], cur[1], cur[2], dx, dy, dz):
                continue
            ng = gcur + cost
            if ng < g.get(nxt, float('inf')) - 1e-9:
                g[nxt] = ng
                came[nxt] = cur
                heapq.heappush(open_heap, (ng + octile3d(nxt, goal), ng, nxt))
    return [], float('inf'), expansions


def flood_fill3d(passable, start, limit=200000):
    """26 邻接可达集（同一套防斜穿规则），用于验收“A* 与洪水填充一致”。"""
    start = tuple(int(v) for v in start)
    if not passable(*start):
        return set()
    seen = {start}
    stack = [start]
    while stack and len(seen) < limit:
        x, y, z = stack.pop()
        for dx, dy, dz, _ in NEIGH:
            nxt = (x + dx, y + dy, z + dz)
            if nxt in seen or not passable(*nxt):
                continue
            if not allowed_step(passable, x, y, z, dx, dy, dz):
                continue
            seen.add(nxt)
            stack.append(nxt)
    return seen


def from_occupancy(occ, w, h, d):
    """把 ``logic.voxel.cave_occupancy`` 的扁平 bytearray 包成 passable 回调。"""
    def passable(x, y, z):
        if not (0 <= x < w and 0 <= y < h and 0 <= z < d):
            return False
        return not bool(occ[(y * d + z) * w + x])
    return passable
