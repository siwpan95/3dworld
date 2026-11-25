# -*- coding: utf-8 -*-
"""程序化纹理神经降噪的无窗口单测（弱依赖：无 torch 时仍全绿）。

`python -m tests.test_neural_denoise` 直接跑。验证共享弱依赖层复用、
合成噪声确定性、alpha 保护、能力账字段与错误提示；真实训练证据由
`scripts/train_neural_denoise.py` 在装了 torch 的 venv 里产出：默认配置 PSNR
含噪 20.5148 → 去噪 30.1387 dB（+9.6239 dB）。
"""
import sys

from world3d.engine import _weak_torch as wt
from world3d.engine import neural_denoise as nd


def test_available_is_bool():
    assert isinstance(nd.available(), bool)
    print('  ok: available() returns bool')


def test_shared_weak_layer_reused():
    assert nd.available is wt.available
    assert nd.require_torch is wt.require_torch
    assert nd.NeuralUnavailable is wt.NeuralUnavailable
    assert nd.default_cache_dir is wt.default_cache_dir
    print('  ok: neural denoise reuses shared weak-torch layer')


def test_pattern_registry():
    assert 'marble' in nd.PATTERNS and 'rock' in nd.PATTERNS
    print('  ok: %d procedural patterns registered' % len(nd.PATTERNS))


def test_add_noise_deterministic_and_alpha_safe():
    clean = nd.PATTERNS['marble'](size=32, seed=1)['base']
    a = nd.add_noise(clean, sigma=25.0, seed=7)
    b = nd.add_noise(clean, sigma=25.0, seed=7)
    assert a == b
    assert a != clean, '噪声必须真的改变像素'
    ca, na = nd._rgba_array(clean), nd._rgba_array(a)
    assert (ca[:, :, 3] == na[:, :, 3]).all(), 'alpha 通道不能被噪声污染'
    print('  ok: synthetic noise deterministic, alpha preserved')


def test_psnr_noisy_lower_than_clean():
    import numpy as np
    clean = nd.PATTERNS['rock'](size=32, seed=3)['base']
    noisy = nd.add_noise(clean, sigma=25.0, seed=7)
    c = nd._rgba_array(clean)[:, :, :3].astype(np.float32) / 255.0
    n = nd._rgba_array(noisy)[:, :, :3].astype(np.float32) / 255.0
    assert nd._psnr(n, c) < nd._psnr(c, c)
    print('  ok: noisy PSNR lower than identical baseline')


def test_require_torch_message():
    if nd.available():
        print('  SKIP: torch present, missing-dependency path not exercised')
        return
    try:
        nd.require_torch()
    except nd.NeuralUnavailable as exc:
        assert '3dworld[torch]' in str(exc)
    else:
        raise AssertionError('无 torch 时必须抛 NeuralUnavailable')
    print('  ok: missing torch raises actionable install hint')


def test_stats_copy_and_ledger_fields():
    s = nd.stats()
    for key in ('calls', 'last_ms', 'device', 'params', 'train_steps',
                'train_loss', 'psnr_noisy', 'psnr_denoised', 'sigma'):
        assert key in s
    s['calls'] = -1
    assert nd.stats()['calls'] != -1
    print('  ok: stats ledger fields present and copy-isolated')


def test_unknown_pattern_guard():
    try:
        nd._hr_bytes('no-such-pattern', 16, 1)
    except KeyError as exc:
        assert 'no-such-pattern' in str(exc)
    else:
        raise AssertionError('未知图案必须报错')
    print('  ok: unknown procedural pattern rejected')


def test_psnr_identical_is_capped():
    import numpy as np
    a = np.zeros((3, 4, 4), dtype=np.float32) + 0.5
    assert nd._psnr(a, a) == 99.0
    print('  ok: identical images report capped PSNR')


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
    print('[test_neural_denoise] %d/%d passed' %
          (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_NEURAL_DENOISE_TESTS_FAILED')
        return 1
    print('ALL_NEURAL_DENOISE_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
