# -*- coding: utf-8 -*-
"""headless 内战模拟器：确定性 / 批量计数 / 装备差距可量化。"""
from __future__ import annotations

import sys

from world3d.logic.civil_war import batch, simulate_match


def test_deterministic():
    a = simulate_match(seed=7)
    b = simulate_match(seed=7)
    assert (a.winner, a.seconds, a.a_hp, a.b_hp, a.kills) == (
        b.winner, b.seconds, b.a_hp, b.b_hp, b.kills)
    print('  ok: 同 seed 同结果')


def test_match_result_sane():
    r = simulate_match(seed=3)
    assert r.winner in ('A', 'B', 'draw')
    assert 0.0 < r.seconds <= 60.0
    assert r.a_hp >= 0 and r.b_hp >= 0
    print('  ok: 结果字段在合法范围（%s %.1fs）' % (r.winner, r.seconds))


def test_batch_counts():
    s = batch(matches=20, seed0=100)
    assert s['matches'] == 20
    assert s['a_wins'] + s['b_wins'] + s['draws'] == 20
    assert 0.0 <= s['a_win_rate'] <= 1.0
    print('  ok: 批量 20 场计数闭合')


def test_gear_shifts_win_rate():
    base = batch(matches=80, seed0=20261125)
    gear = {k: {'sharp': {'damage': 1}}
            for k in ('orc_legionary', 'orc_archer', 'orc_shaman')}
    buffed = batch(matches=80, seed0=20261125, gear_a=gear)
    assert buffed['a_win_rate'] > base['a_win_rate'], (
        base['a_win_rate'], buffed['a_win_rate'])
    print('  ok: A 队 +1 伤害装备提高胜率 %.2f -> %.2f' % (
        base['a_win_rate'], buffed['a_win_rate']))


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
    print('[test_civil_war] %d/%d passed' % (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_CIVIL_WAR_TESTS_FAILED')
        return 1
    print('ALL_CIVIL_WAR_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
