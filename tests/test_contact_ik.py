# -*- coding: utf-8 -*-
"""contact_ik 的无窗口单测（纯 math / 无 GL / 无 numpy）。

`python -m tests.test_contact_ik` 直接跑。13 条断言全部可被反例打穿：
确定性、世界锚定、两段骨长、RAW 滑移存在、LOCK 滑移归零、正常步态不钳制、
越界钳制、钳制后骨长仍守恒、周期连续性与有限值。

来源：demos 仓 contactward 的 `--selfcheck` 原样上提（问题定义参考
FlowHMR/third_party，算法自研，零第三方代码）。
"""
import math
import sys

from world3d.anim.contact_ik import (
    GAIT, SIDES, gait_targets, solve_pose, two_bone_ik,
)


def test_gait_targets_deterministic():
    t = 1.37
    a = gait_targets(t)
    b = gait_targets(t)
    assert all(a[i] == b[i] for i in range(4)), '同 t 必须逐位一致'
    print('  ok: gait targets deterministic')


def _anchored_check(t, side_index, side_name):
    pose = solve_pose(t, lock=True)
    anchor = gait_targets(t)[3][side_index]
    ankle = pose['joints']['ankle' + side_name]
    assert pose['contacts'][side_index] > 0.5, '该侧应处于支撑相'
    assert abs(ankle[0] - anchor[0]) < 1e-9, '支撑脚踝必须落在世界锚点上'


def test_stance_anchor_left():
    _anchored_check(0.37, 0, 'L')
    print('  ok: left stance ankle anchored in world')


def test_stance_anchor_right():
    _anchored_check(1.37, 1, 'R')
    print('  ok: right stance ankle anchored in world')


def _bone_length(t, side, p, q, expected):
    j = solve_pose(t, lock=True)['joints']
    u, v = j[p + side], j[q + side]
    d = math.sqrt(sum((u[i] - v[i]) ** 2 for i in range(3)))
    assert abs(d - expected) < 1e-6, (p, side, d, expected)


def test_thigh_length_left():
    _bone_length(1.37, 'L', 'hip', 'knee', GAIT['thigh'])
    print('  ok: left thigh length conserved')


def test_shin_length_left():
    _bone_length(1.37, 'L', 'knee', 'ankle', GAIT['shin'])
    print('  ok: left shin length conserved')


def test_thigh_length_right():
    _bone_length(1.37, 'R', 'hip', 'knee', GAIT['thigh'])
    print('  ok: right thigh length conserved')


def test_shin_length_right():
    _bone_length(1.37, 'R', 'knee', 'ankle', GAIT['shin'])
    print('  ok: right shin length conserved')


def test_raw_slip_exists():
    stats = [solve_pose(i * 0.11, lock=False)['stats'] for i in range(60)]
    assert max(x['slip_before'] for x in stats) > 0.1, 'RAW 必须真的滑'
    print('  ok: raw foot slip exists (max > 0.1m)')


def test_locked_slip_zero():
    stats = [solve_pose(i * 0.11, lock=True)['stats'] for i in range(60)]
    assert max(x['slip_after'] for x in stats) < 1e-9, 'LOCK 滑移必须归零'
    print('  ok: locked foot slip is zero')


def test_normal_gait_no_clamp():
    assert solve_pose(1.37, lock=True)['stats']['clamps'] == 0
    print('  ok: normal gait needs no reach clamp')


def test_reach_clamp():
    knee, foot, clamped = two_bone_ik((0, 0, 0), (9, 0, 0), 0.5, 0.4)
    reach = math.sqrt(sum(foot[i] ** 2 for i in range(3)))
    assert clamped and abs(reach - 0.9) < 1e-9, '超界目标必须钳到 0.9'
    print('  ok: unreachable target clamped to max reach')


def test_clamped_shin_length():
    knee, foot, _clamped = two_bone_ik((0, 0, 0), (9, 0, 0), 0.5, 0.4)
    d = math.sqrt(sum((knee[i] - foot[i]) ** 2 for i in range(3)))
    assert abs(d - 0.4) < 1e-6, '钳制后小腿长度仍须守恒'
    print('  ok: shin length conserved after clamp')


def test_cycle_continuity_and_finite():
    p0 = solve_pose(0.0, lock=True)['joints']
    p1 = solve_pose(2 * GAIT['step'], lock=True)['joints']
    r0 = tuple(p0['head'][i] - p0['root'][i] for i in range(3))
    r1 = tuple(p1['head'][i] - p1['root'][i] for i in range(3))
    assert all(abs(r0[i] - r1[i]) < 1e-6 for i in range(3)), '周期端点须无缝'
    assert all(math.isfinite(v) for pt in p0.values() for v in pt)
    assert all(name in p0 for name in ('hipL', 'kneeR', 'ankleL', 'handR'))
    print('  ok: cycle continuity + finite joints + full joint set')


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
    print('[test_contact_ik] %d/%d passed' %
          (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_CONTACT_IK_TESTS_FAILED')
        return 1
    print('ALL_CONTACT_IK_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
