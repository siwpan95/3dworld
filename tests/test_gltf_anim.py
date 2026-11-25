# -*- coding: utf-8 -*-
"""glTF 每实例 clip 播放器测试：独立状态 / bind 恢复 / 大小写切换。

不依赖 GLB 文件：用最小 fake clip 验证“两个实例不共享 clip 状态”的
核心语义；真实 GLB 的加载与 skin 由 demo 的资产校验覆盖。
"""
from __future__ import annotations

import sys

from world3d.engine.gltf_anim import GLTFAnimator
from world3d.engine.scene import Node


class _Vec:
    def __init__(self, x, y, z):
        self.x, self.y, self.z = x, y, z


class _Quat:
    def __init__(self, w=1.0, x=0.0, y=0.0, z=0.0):
        self.w, self.x, self.y, self.z = w, x, y, z


class _Sampler:
    def __init__(self, kind, base):
        self.kind, self.base = kind, base

    def sample(self, t):
        if self.kind == 'translation':
            return _Vec(self.base + t, 0.0, 0.0)
        if self.kind == 'rotation':
            return _Quat()
        return _Vec(1.0, 1.0, 1.0)


class _FakeGLTF:
    def __init__(self, clips):
        self._clips = clips

    def animations(self):
        return self._clips


def _clip(name, base, duration=1.0):
    return {'name': name, 'duration': duration,
            'channels': [(0, 'translation', _Sampler('translation', base))]}


def test_independent_instances():
    gltf = _FakeGLTF([_clip('Idle', 0.0), _clip('Attack', 10.0)])
    n1, n2 = Node('a'), Node('b')
    a = GLTFAnimator(gltf, {0: n1})
    b = GLTFAnimator(gltf, {0: n2})
    assert a.set_clip('Idle') and b.set_clip('Attack')
    a.update(0.5)
    b.update(0.5)
    assert n1.translation[0] == 0.5
    assert n2.translation[0] == 10.5
    assert n1.translation != n2.translation, '两个实例不能共享 clip 状态'
    print('  ok: 两个实例独立 clip/时间，姿态不串')


def test_bind_restore():
    gltf = _FakeGLTF([_clip('Idle', 10.0)])
    n = Node('a', translation=(5.0, 0.0, 0.0))
    a = GLTFAnimator(gltf, {0: n}, clip=0)
    a.update(0.25)
    assert n.translation[0] == 10.25
    a.restore_bind()
    assert n.translation[0] == 5.0
    print('  ok: 切 clip/恢复 bind 不污染初始 TRS')


def test_case_insensitive_clip():
    gltf = _FakeGLTF([_clip('Attack', 10.0)])
    n = Node('a')
    a = GLTFAnimator(gltf, {0: n})
    assert a.set_clip('attack') is True
    assert a.set_clip('nope') is False
    print('  ok: clip 名大小写不敏感、未知 clip 返回 False')


def test_loop_and_speed():
    gltf = _FakeGLTF([_clip('Idle', 0.0, duration=1.0)])
    n = Node('a')
    a = GLTFAnimator(gltf, {0: n}, speed=2.0)
    a.update(0.75)          # 0.75*2 = 1.5 -> 0.5
    assert abs(n.translation[0] - 0.5) < 1e-9
    print('  ok: 循环 + 速度缩放正确')


def test_no_clips_safe():
    gltf = _FakeGLTF([])
    n = Node('a')
    a = GLTFAnimator(gltf, {0: n})
    a.update(1.0)           # 不应炸
    assert a.clip is None
    print('  ok: 静态 GLB（无 clip）安全')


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
    print('[test_gltf_anim] %d/%d passed' % (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_GLTF_ANIM_TESTS_FAILED')
        return 1
    print('ALL_GLTF_ANIM_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
