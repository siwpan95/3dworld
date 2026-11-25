# -*- coding: utf-8 -*-
"""体素世界的球体碰撞/滑动 —— 复用 ``logic.physics3d.sphere_aabb``。

用途：3D 洞穴里的玩家胶囊（用球近似）与怪物移动。只做**离散碰撞 + 分轴滑动**，
连续扫掠（高速防穿透）用子步实现；不引第三方物理库。

坐标约定与 ``logic.voxel.cave_occupancy`` 一致：occ 扁平数组
``(y*d + z)*w + x``，1=实心。球心用世界坐标，格子 ``(x,y,z)`` 占
``[x,x+1] × [y,y+1] × [z,z+1]``。
"""
from __future__ import annotations

import math

from .physics3d import sphere_aabb

__all__ = ['solid_at', 'sphere_hits', 'move_sphere']


def solid_at(occ, w, h, d, x, y, z):
    if not (0 <= x < w and 0 <= y < h and 0 <= z < d):
        return True
    return bool(occ[(y * d + z) * w + x])


def sphere_hits(occ, w, h, d, center, radius):
    """球是否与任何实心体素相交；越界视为实心（封闭世界）。"""
    cx, cy, cz = center
    x0, x1 = math.floor(cx - radius), math.floor(cx + radius)
    y0, y1 = math.floor(cy - radius), math.floor(cy + radius)
    z0, z1 = math.floor(cz - radius), math.floor(cz + radius)
    for y in range(y0, y1 + 1):
        for z in range(z0, z1 + 1):
            for x in range(x0, x1 + 1):
                if not solid_at(occ, w, h, d, x, y, z):
                    continue
                if sphere_aabb(center, radius, (x, y, z), (x + 1, y + 1, z + 1)):
                    return True
    return False


def move_sphere(occ, w, h, d, center, radius, delta, substeps=2):
    """分轴滑动移动：返回 ``(new_center, hit_mask)``。

    ``hit_mask`` 是三位 tuple（x/y/z 是否被挡），用于上层判断“撞墙/落地”。
    每个子步先尝试 x，再 y，再 z；被挡的轴保持原位，其余轴继续，从而沿墙滑动。
    """
    cx, cy, cz = (float(v) for v in center)
    dx, dy, dz = (float(v) for v in delta)
    n = max(1, int(substeps))
    hit = [False, False, False]
    for _ in range(n):
        sx, sy, sz = dx / n, dy / n, dz / n
        for axis, step in ((0, sx), (1, sy), (2, sz)):
            if abs(step) < 1e-12:
                continue
            trial = [cx, cy, cz]
            trial[axis] += step
            if sphere_hits(occ, w, h, d, trial, radius):
                hit[axis] = True
                continue
            cx, cy, cz = trial
    return (cx, cy, cz), tuple(hit)
