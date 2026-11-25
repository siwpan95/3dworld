# -*- coding: utf-8 -*-
"""神经阴影降噪的无窗口单测（弱依赖：无 torch 时仍全绿）。

`python -m tests.test_neural_shadow` 直接跑。验证程序化高度场/软硬阴影对
确定性、范围、采样正确性、能力账字段与共享弱依赖层复用；真实训练证据
由 `scripts/train_neural_shadow.py` 在独立 venv 中产出（留出验证集）。
"""
import sys

import numpy as np

from world3d.core import _weak_torch as wt
from world3d.engine import neural_shadow as ns


def test_available_is_bool():
    assert isinstance(ns.available(), bool)
    print('  ok: available() returns bool')


def test_shared_weak_layer_reused():
    assert ns.available is wt.available
    assert ns.require_torch is wt.require_torch
    assert ns.NeuralUnavailable is wt.NeuralUnavailable
    print('  ok: shadow denoise reuses shared weak-torch layer')


def test_height_grid_deterministic():
    a = ns.height_grid(size=16, seed=7)
    b = ns.height_grid(size=16, seed=7)
    assert a.shape == (16, 16)
    assert np.array_equal(a, b)
    print('  ok: procedural height grid deterministic (%dx%d)' % a.shape)


def test_bilinear_sample_at_grid_points():
    hs = np.arange(25, dtype=np.float32).reshape(5, 5)
    for y in range(5):
        for x in range(5):
            assert abs(float(ns._sample(hs, x, y)) - hs[y, x]) < 1e-6
    print('  ok: bilinear sampler exact at integer grid points')


def test_shadow_pair_ranges_and_difference():
    clean, noisy = ns.shadow_pair(size=16, seed=7, rays=4, steps=12)
    assert clean.shape == noisy.shape == (16, 16)
    assert 0.0 <= float(clean.min()) and float(clean.max()) <= 1.0
    assert 0.0 <= float(noisy.min()) and float(noisy.max()) <= 1.0
    assert not np.array_equal(clean, noisy), '软/硬阴影不应完全相同'
    print('  ok: soft/hard shadow pair in [0,1] and non-identical')


def test_make_pairs_shape():
    x, y = ns.make_pairs(maps=3, size=16, seed=7, rays=3, steps=10)
    assert x.shape == y.shape == (3, 1, 16, 16)
    print('  ok: paired dataset shape (3,1,16,16)')


def test_psnr_and_iou_contract():
    a = np.zeros((4, 4), dtype=np.float32)
    b = np.zeros((4, 4), dtype=np.float32)
    assert ns._psnr(a, b) == 99.0
    assert ns._iou(a, b) == 1.0
    c = np.ones((4, 4), dtype=np.float32)
    assert ns._iou(a, c) == 0.0
    print('  ok: PSNR/IoU identical/degenerate cases')


def test_stats_copy_and_fields():
    s = ns.stats()
    for key in ('calls', 'last_ms', 'device', 'params', 'train_steps',
                'train_loss', 'psnr_noisy', 'psnr_denoised', 'iou_noisy',
                'iou_denoised', 'maps'):
        assert key in s
    s['calls'] = -1
    assert ns.stats()['calls'] != -1
    print('  ok: stats ledger fields present and copy-isolated')


def test_require_torch_message():
    if ns.available():
        print('  SKIP: torch present, missing-dependency path not exercised')
        return
    try:
        ns.require_torch()
    except ns.NeuralUnavailable as exc:
        assert '3dworld[torch]' in str(exc)
    else:
        raise AssertionError('无 torch 时必须抛 NeuralUnavailable')
    print('  ok: missing torch raises actionable install hint')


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
    print('[test_neural_shadow] %d/%d passed' %
          (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_NEURAL_SHADOW_TESTS_FAILED')
        return 1
    print('ALL_NEURAL_SHADOW_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
