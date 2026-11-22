# -*- coding: utf-8 -*-
"""Gerstner 水面测试 —— `engine/water.py` 的两个纯函数。

运行::

    python -m tests.test_water

为什么钉这两件
------------
水面着色器是 GPU 侧的，没法在 CI 里跑；但喂给它的**数据**可以：
``pack_waves`` 决定"哪 12 组波进入 uniform"，``build_grid`` 决定网格是否自洽。
上游 `logic/waves` 的数学已经有测试，这里只测**边界与契约**：

* 空列表 / 不足 12 / 超过 12 时，槽位必须正好 12 组且补零（着色器循环固定 12 次，
  少一组就会读越界或读到脏数据）；
* ``kd`` 的四个分量必须是 ``(dx·k, dz·k, k, ω)``，其中 ``k = 2π/λ``、``ω = √(gk)``；
* 网格顶点数 ``(segs+1)²``、索引数 ``segs²×6``，uv 落在 0..1。
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.engine.water import MAX_WAVES, build_grid, pack_waves   # noqa: E402
from world3d.logic.waves import GRAVITY, Wave                        # noqa: E402

_PASS = []


def check(name, fn):
    fn()
    _PASS.append(name)
    print(f'  ok: {name}')


def test_empty():
    """没有波时也要给满 12 组零值 —— 着色器不做 break，少一组就是读越界。"""
    kd, amps = pack_waves([])
    assert len(amps) == MAX_WAVES, f'amps 长度 {len(amps)}'
    assert len(kd) == MAX_WAVES, f'kd 应是 {MAX_WAVES} 个 vec4，实际 {len(kd)}'
    assert all(t == (0.0, 0.0, 0.0, 0.0) for t in kd), 'kd 应全零'
    assert all(v == 0.0 for v in amps), 'amps 应全零'


def test_partial_fill():
    """2 组波 → 前 2 槽有值、后 10 槽补零。"""
    waves = [Wave(0.5, 12.0, direction=(1.0, 0.0)),
             Wave(0.25, 6.0, direction=(0.0, 1.0))]
    kd, amps = pack_waves(waves)
    assert len(amps) == MAX_WAVES
    assert amps[0] == 0.5 and amps[1] == 0.25
    assert all(a == 0.0 for a in amps[2:]), '尾部槽位必须补零'
    assert all(t == (0.0, 0.0, 0.0, 0.0) for t in kd[2:]), '对应 kd 尾部也必须补零'


def test_kd_math():
    """kd = (dx·k, dz·k, k, ω)，k=2π/λ、ω=√(gk) —— 与 logic/waves 同式。"""
    lam = 12.0
    w = Wave(0.5, lam, direction=(1.0, 0.0))
    kd, _ = pack_waves([w])
    k = 2.0 * math.pi / lam
    omega = math.sqrt(GRAVITY * k)
    t = kd[0]
    assert abs(t[0] - k) < 1e-6, f'dx*k={t[0]} 期望 {k}'
    assert abs(t[1]) < 1e-6, f'dz*k={t[1]} 期望 0'
    assert abs(t[2] - k) < 1e-6, f'k={t[2]} 期望 {k}'
    assert abs(t[3] - omega) < 1e-9, f'ω={t[3]} 期望 {omega}'


def test_overflow_waves():
    """超过 12 组只取前 12 —— 多余的不能静默撑爆 uniform 数组。"""
    waves = [Wave(0.1 + i * 0.01, 10.0 + i) for i in range(20)]
    kd, amps = pack_waves(waves)
    assert len(amps) == MAX_WAVES
    assert len(kd) == MAX_WAVES
    assert abs(amps[0] - 0.1) < 1e-9
    assert abs(amps[MAX_WAVES - 1] - (0.1 + 11 * 0.01)) < 1e-9


def test_grid():
    """顶点 (n+1)²、索引 n²×6、uv 落在 0..1。"""
    for segs in (4, 8):
        verts, uvs, idx = build_grid(size=100.0, segs=segs, y=2.5)
        n = segs
        assert len(verts) == (n + 1) ** 2 * 3, f'verts={len(verts)}'
        assert len(uvs) == (n + 1) ** 2 * 2, f'uvs={len(uvs)}'
        assert len(idx) == n * n * 6, f'idx={len(idx)}'
        assert min(uvs) == 0.0 and max(uvs) == 1.0, 'uv 必须落在 0..1'
        ys = verts[1::3]
        assert all(abs(v - 2.5) < 1e-9 for v in ys), '平面必须齐平在 y'
        assert max(idx) < (n + 1) ** 2, '索引越界'


def main():
    print('test_water')
    check('空波列表补满 12 槽', test_empty)
    check('不足 12 组时补零', test_partial_fill)
    check('kd 数学（2π/λ, √gk）', test_kd_math)
    check('超过 12 组只取前 12', test_overflow_waves)
    check('网格顶点/索引/uv 自洽', test_grid)
    print(f'ALL_WATER_TESTS_PASSED ({len(_PASS)} 项)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
