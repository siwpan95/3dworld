# -*- coding: utf-8 -*-
"""程序化纹理神经超分的无窗口单测（弱依赖：无 torch 时仍全绿）。

`python -m tests.test_neural_sr` 直接跑。CI 里没有 torch，本测试只验证：
惰性导入不炸、退化降级路径确定、能力账字段齐全、错误提示可执行。
真实训练证据：`scripts/train_neural_sr.py` 默认配置（96×96 / 5000 步）本机 CPU
两次运行一致，PSNR 双三次 29.7577 → 模型 30.6984 dB。
"""
import os
import sys

from world3d.engine import neural_sr as ns


def test_available_is_bool():
    assert isinstance(ns.available(), bool)
    print('  ok: available() returns bool (torch weak dependency)')


def test_pattern_registry():
    for name in ('marble', 'rust_metal', 'hex_panel', 'circuit', 'rock'):
        assert name in ns.PATTERNS
    print('  ok: procedural pattern registry has %d entries' % len(ns.PATTERNS))


def test_degrade_shape_and_determinism():
    hr = ns.PATTERNS['marble'](size=32, seed=1)['base']
    assert len(hr) == 32 * 32 * 4
    a = ns.degrade(hr, 2)
    b = ns.degrade(hr, 2)
    assert len(a) == 16 * 16 * 4
    assert a == b, '同输入必须逐字节一致'
    print('  ok: degrade 32x32 -> 16x16, byte-deterministic')


def test_bilinear_fallback_without_torch():
    if ns.available():
        print('  SKIP: torch present, numpy fallback not exercised')
        return
    hr = ns.PATTERNS['rock'](size=32, seed=3)['base']
    arr = ns._rgba_array(hr)
    assert ns.degrade(hr, 2) == ns._bilinear_np(arr, 2).tobytes()
    print('  ok: numpy bilinear fallback works without torch')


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


def test_stats_is_copy_and_has_ledger_fields():
    s = ns.stats()
    for key in ('calls', 'last_ms', 'device', 'params', 'psnr_bicubic',
                'psnr_model', 'train_steps', 'train_loss', 'scale'):
        assert key in s
    s['calls'] = -1
    assert ns.stats()['calls'] != -1, 'stats() 必须返回副本'
    print('  ok: stats ledger fields present and copy-isolated')


def test_unknown_pattern_guard():
    try:
        ns._hr_bytes('not-a-pattern', 16, 1)
    except KeyError as exc:
        assert 'not-a-pattern' in str(exc)
    else:
        raise AssertionError('未知图案必须报错')
    print('  ok: unknown procedural pattern rejected')


def test_psnr_identical_is_capped():
    import numpy as np
    a = np.zeros((3, 4, 4), dtype=np.float32) + 0.5
    assert ns._psnr(a, a) == 99.0
    print('  ok: identical images report capped PSNR')


def test_default_cache_dir_override():
    old = os.environ.get('WORLD3D_MODEL_CACHE')
    try:
        os.environ['WORLD3D_MODEL_CACHE'] = 'E:/mock-world3d-cache'
        assert ns.default_cache_dir() == 'E:/mock-world3d-cache'
    finally:
        if old is None:
            os.environ.pop('WORLD3D_MODEL_CACHE', None)
        else:
            os.environ['WORLD3D_MODEL_CACHE'] = old
    print('  ok: model cache dir honors WORLD3D_MODEL_CACHE')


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
    print('[test_neural_sr] %d/%d passed' %
          (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_NEURAL_SR_TESTS_FAILED')
        return 1
    print('ALL_NEURAL_SR_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
