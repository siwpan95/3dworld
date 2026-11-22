# -*- coding: utf-8 -*-
"""相机朝向测试 —— `FlyCamera.look_at` 与 Shot 的 `target` 通道。

运行::

    python -m tests.test_camera_look_at

为什么要专门钉这一条
------------------
``FlyCamera`` 的 view 矩阵**只由 yaw/pitch 现算**，``target`` 只是 ``update()`` 里
写出来的只读镜像。而基类 ``Camera.look_at`` / ``set_target`` 只写 ``self.target``
——对 FlyCamera 等于**什么都没发生**。

2026-11-22 实测症状：Shot 的 ``target`` 通道报 "5/5 已应用"，相机却仍是
``yaw=-90, pitch=0``，于是整幕画面里没有它该看的东西，而**通道计数是绿的**。
这类"写了但没生效"的 bug 最难查，所以这里除了测公式，还要测
**ShotPlayer 端到端**：apply 之后 ``forward()`` 必须真的指向 target。
"""
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.engine.camera import FlyCamera, OrbitCamera      # noqa: E402
from world3d.engine.shot import Shot, ShotPlayer               # noqa: E402

_PASS = []


def _close(a, b, tol=1e-6):
    return abs(a - b) <= tol


def _forward_close(cam, want_triple, tol=1e-6):
    f = cam.forward()
    d = math.sqrt(sum(v * v for v in want_triple)) or 1.0
    for got, want in zip(f, want_triple):
        if not _close(got, want / d, tol):
            return False
    return True


def check(name, fn):
    fn()
    _PASS.append(name)
    print(f'  ok: {name}')


def test_fly_look_at_axes():
    """四个正交方向的 yaw/pitch 反解。"""
    cam = FlyCamera(position=(0.0, 0.0, 0.0))
    cases = [
        ((0.0, 0.0, -10.0), -90.0, 0.0),     # 看向 -z（默认朝向）
        ((10.0, 0.0, 0.0), 0.0, 0.0),        # 看向 +x
        ((0.0, 0.0, 10.0), 90.0, 0.0),       # 看向 +z
        # 正上方：dx=dz=0 ⇒ yaw 是**退化**的（pitch=90 时朝向与 yaw 无关），
        # 只能钉 pitch 与 forward，不能钉 yaw 的具体值
        ((0.0, 10.0, 0.0), None, 90.0),
    ]
    for tgt, yaw, pitch in cases:
        cam.look_at(tgt)
        if yaw is not None:
            assert _close(cam.yaw, yaw, 1e-6), f'{tgt}: yaw={cam.yaw} 期望 {yaw}'
        assert _close(cam.pitch, pitch, 1e-6), f'{tgt}: pitch={cam.pitch} 期望 {pitch}'
        assert _forward_close(cam, tgt), f'{tgt}: forward() 未对准'


def test_fly_look_at_syncs_target_mirror():
    """look_at 之后 target 镜像也要更新（读 target 的代码不能拿到旧值）。"""
    cam = FlyCamera(position=(3.0, 4.0, 5.0))
    cam.look_at((0.0, 0.0, 0.0))
    px, py, pz = cam.position
    tx, ty, tz = cam.target
    # 镜像定义：target = position + forward
    assert _forward_close(cam, (tx - px, ty - py, tz - pz)), 'target 镜像与 forward 不一致'


def test_fly_look_at_off_axis():
    """斜方向（三个分量都非零）也要准 —— 只用轴对齐测会漏掉 atan2 象限错。"""
    cam = FlyCamera(position=(0.0, 0.0, 0.0))
    for tgt in [(-4.0, 3.0, -7.0), (6.0, -2.0, -1.0), (-1.0, -5.0, 9.0)]:
        cam.look_at(tgt)
        assert _forward_close(cam, tgt), f'{tgt}: forward()={cam.forward()}'


def test_orbit_set_target_unchanged():
    """OrbitCamera 没有 look_at（只有基类 set_target），不能被 FlyCamera 的改动带偏。

    注意 ``shot._apply_camera`` 的分支顺序：``hasattr(cam, 'look_at')`` 对
    OrbitCamera 为 False ⇒ 落到 ``hasattr(cam, 'target')`` ⇒ 设 target，行为不变。
    """
    cam = OrbitCamera(target=(0.0, 1.0, 0.0), yaw=30.0, pitch=20.0, dist=12.0)
    cam.set_target((2.0, 3.0, 4.0))
    assert tuple(cam.target) == (2.0, 3.0, 4.0), f'target={cam.target}'


def test_shot_target_channel_end_to_end():
    """**回归钉**：Shot 的 target 通道 apply 后，FlyCamera 的 forward 必须真的对准。

    这是 2026-11-22 那个 bug 的直接复现路径：通道计数会返回 1（"已应用"），
    但相机朝向不变。
    """
    cam = FlyCamera(position=(0.0, 0.0, 0.0))
    shot = Shot(name='aim', duration=1.0)
    shot.add_channel('$camera', 'position', [0.0], [(1.0, 8.0, 2.0)])
    shot.add_channel('$camera', 'target', [0.0], [(0.0, 6.0, -44.0)])
    player = ShotPlayer(shot, camera=cam)
    applied = player.apply(0.0)
    assert applied == 2, f'应写入 2 个通道，实际 {applied}'
    assert tuple(cam.position) == (1.0, 8.0, 2.0), f'position={cam.position}'
    want = (0.0 - 1.0, 6.0 - 8.0, -44.0 - 2.0)
    assert _forward_close(cam, want), f'forward()={cam.forward()} 未指向 target'


def main():
    print('test_camera_look_at')
    check('FlyCamera 四向反解', test_fly_look_at_axes)
    check('target 镜像同步', test_fly_look_at_syncs_target_mirror)
    check('斜方向反解', test_fly_look_at_off_axis)
    check('OrbitCamera 不受影响', test_orbit_set_target_unchanged)
    check('Shot target 通道端到端', test_shot_target_channel_end_to_end)
    print(f'ALL_CAMERA_TESTS_PASSED ({len(_PASS)} 项)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
