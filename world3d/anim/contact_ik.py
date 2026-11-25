# -*- coding: utf-8 -*-
"""接触约束双足 IK —— 程序化步态 / 世界锚定 / 两连杆腿求解（纯 math，headless）。

定位
----
``world3d.anim`` 层的第三块能力（前两块：``ozz_lite`` 骨架采样与蒙皮）。
本模块只解决一件事：**让支撑脚长在世界坐标系里，而不是跟着骨盆滑**。
它不依赖 pyglet / GL / numpy，输入与输出都是普通元组与 dict，可在无窗口
环境里直接单测，也可被实时渲染层逐帧调用。

四个入口（也是 demos 仓 contactward 上提时保持的返回契约）::

    gait_targets(t, g=GAIT) -> (root, feet, contacts, anchors)
    contact_lock(feet, contacts, anchors) -> feet_locked
    two_bone_ik(hip, foot, l1, l2, pole=(1, 0, 0)) -> (knee, reachable_foot, clamped)
    solve_pose(t, lock=True, g=GAIT) -> {'joints', 'contacts', 'anchors', 'stats'}

坐标约定：x 前进、y 向上、z 左右（L=-z，R=+z）；角度均为弧度。
来源记账：问题定义参考 FlowHMR/third_party 的接触规划术语，**算法自研，
未复制任何第三方代码、权重或模型文件**。详见 demos 仓
``docs/contactward_能力反哺.md``。
"""
from __future__ import annotations

import math

__all__ = [
    'GAIT', 'SIDES',
    'gait_targets', 'contact_lock', 'two_bone_ik', 'solve_pose',
]

GAIT = {
    'step': 0.90,          # 单步时长（秒）；一个完整步态周期 = 2*step
    'stride': 0.65,        # 单步长度（米）
    'hip_h': 1.02,         # 骨盆高度
    'hip_half': 0.13,      # 左右髋到中线的距离
    'thigh': 0.52,
    'shin': 0.50,
    'ankle_h': 0.07,       # 踝关节离地高度
    'lift': 0.17,          # 摆动相抬脚峰值
}

SIDES = ('L', 'R')


def _smooth(u):
    return u * u * (3.0 - 2.0 * u)


def gait_targets(t, g=GAIT):
    """返回 ``(root, feet, contacts, anchors)``。

    ``root`` 是骨盆世界坐标；``feet[s]`` 是“正确”的足部世界目标；
    ``contacts[s]`` 为 1 表示支撑相；``anchors[s]`` 是当前支撑脚的世界锚点。
    偶数步左脚支撑、奇数步右脚支撑；摆动脚从上一锚点平滑摆到下一锚点。
    """
    step, stride = g['step'], g['stride']
    k = int(math.floor(t / step))
    f = (t - k * step) / step
    u = _smooth(f)
    speed = stride / step
    root = (speed * t, g['hip_h'], 0.0)
    stance_side = k % 2

    feet, contacts, anchors = [], [], []
    for s in (0, 1):
        z = (s * 2 - 1) * g['hip_half']
        anchor = (k * stride + 0.5 * stride, g['ankle_h'], z)
        anchors.append(anchor)
        if s == stance_side:
            feet.append(anchor)
            contacts.append(1.0)
        else:
            x0 = (k - 1) * stride + 0.5 * stride
            x1 = (k + 1) * stride + 0.5 * stride
            feet.append((x0 + (x1 - x0) * u,
                         g['ankle_h'] + g['lift'] * math.sin(math.pi * f), z))
            contacts.append(0.0)
    return root, feet, contacts, anchors


def contact_lock(feet, contacts, anchors):
    """支撑相把脚目标替换为世界锚点，摆动相原样放行。

    这一步是模块的核心：脚的参考系从“骨盆局部”切到“世界”。
    """
    out = []
    for s in (0, 1):
        out.append(anchors[s] if contacts[s] > 0.5 else feet[s])
    return out


def two_bone_ik(hip, foot, l1, l2, pole=(1.0, 0.0, 0.0)):
    """两连杆 IK：返回 ``(knee, reachable_foot, clamped)``。

    余弦定理求膝位置，``pole`` 决定膝盖朝哪边弯；超出可达半径时把目标
    钳到球面并返回 ``clamped=True``，不让求解器悄悄拉伸骨长。
    """
    dx, dy, dz = (foot[i] - hip[i] for i in range(3))
    dist = math.sqrt(dx * dx + dy * dy + dz * dz)
    max_reach = l1 + l2
    clamped = dist > max_reach
    if dist < 1e-9:
        direction = (1.0, 0.0, 0.0)
        dist = 1e-9
    else:
        direction = (dx / dist, dy / dist, dz / dist)
    if clamped:
        foot = tuple(hip[i] + direction[i] * max_reach for i in range(3))
        dist = max_reach
    a = (l1 * l1 - l2 * l2 + dist * dist) / (2.0 * dist)
    h = math.sqrt(max(0.0, l1 * l1 - a * a))
    pd = sum(pole[i] * direction[i] for i in range(3))
    perp = tuple(pole[i] - direction[i] * pd for i in range(3))
    pn = math.sqrt(sum(v * v for v in perp))
    if pn < 1e-9:                       # pole 与骨链共线时换备用方向
        perp = (0.0, 0.0, 1.0)
        pd = sum(perp[i] * direction[i] for i in range(3))
        perp = tuple(perp[i] - direction[i] * pd for i in range(3))
        pn = math.sqrt(sum(v * v for v in perp)) or 1.0
    perp = tuple(v / pn for v in perp)
    knee = tuple(hip[i] + direction[i] * a + perp[i] * h for i in range(3))
    return knee, foot, clamped


def solve_pose(t, lock=True, g=GAIT):
    """求一帧完整人形位姿 + 滑移统计。

    ``lock=False`` 时支撑脚绑在骨盆局部 +0.5*stride 处（故意错误的实现，
    用于对照）；``lock=True`` 时经 ``contact_lock`` 锚定到世界坐标。
    两条腿都用 ``two_bone_ik`` 求膝，膝朝 +x 弯。
    """
    root, feet, contacts, anchors = gait_targets(t, g)
    raw = []
    for s in (0, 1):
        z = (s * 2 - 1) * g['hip_half']
        if contacts[s] > 0.5:
            raw.append((root[0] + 0.5 * g['stride'], g['ankle_h'], z))
        else:
            raw.append(feet[s])

    targets = contact_lock(raw, contacts, anchors) if lock else list(raw)
    contact_idx = [s for s in (0, 1) if contacts[s] > 0.5]
    n = max(1, len(contact_idx))
    slip_before = sum(abs(raw[s][0] - anchors[s][0]) for s in contact_idx) / n
    slip_after = sum(abs(targets[s][0] - anchors[s][0]) for s in contact_idx) / n

    joints = {
        'root': root,
        'head': (root[0] + 0.03, root[1] + 0.95, root[2]),
    }
    clamps = 0
    for s, side in enumerate(SIDES):
        z = (s * 2 - 1) * g['hip_half']
        hip = (root[0], root[1] - 0.05, z)
        knee, ankle, clamped = two_bone_ik(
            hip, targets[s], g['thigh'], g['shin'], pole=(1.0, 0.0, 0.0))
        clamps += int(clamped)
        sh = (root[0], root[1] + 0.60, (s * 2 - 1) * 0.18)
        swing = 0.28 * math.sin(2.0 * math.pi * t / g['step'] + s * math.pi)
        elbow = (sh[0] + swing * 0.5, sh[1] - 0.30, sh[2])
        hand = (elbow[0] + swing * 0.5, elbow[1] - 0.28, elbow[2])
        joints.update({
            'hip' + side: hip,
            'knee' + side: knee,
            'ankle' + side: ankle,
            'shoulder' + side: sh,
            'elbow' + side: elbow,
            'hand' + side: hand,
        })
    return {
        'joints': joints,
        'contacts': contacts,
        'anchors': anchors,
        'stats': {
            'slip_before': slip_before,
            'slip_after': slip_after,
            'contact_frames': len(contact_idx),
            'clamps': clamps,
        },
    }
