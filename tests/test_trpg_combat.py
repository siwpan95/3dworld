# -*- coding: utf-8 -*-
"""TRPG 战斗适配器测试：d20/AC/暴击/HP 钳制/掉落确定性。"""
from __future__ import annotations

import sys

from world3d.logic.trpg_combat import (Combatant, LootRoller, make_boss, make_monster,
                                       resolve_attack, roll_dice,
                                       roll_weapon_damage)


class _Seq:
    def __init__(self, vals):
        self.vals = list(vals)

    def randint(self, a, b):
        v = self.vals.pop(0)
        assert a <= v <= b, (a, b, v)
        return v


def test_weapon_damage():
    rolls, desc = roll_weapon_damage('长剑', _Seq([3]))
    assert rolls == [3] and desc == '1d8'
    assert sum(rolls) == 3
    print('  ok: 武器骰 1d8')


def test_hit_and_damage():
    a = Combatant('player', 30, 14, 10, '长剑')
    d = Combatant('orc', 18, 13, 4, '战斧')
    out = resolve_attack(a, d, _Seq([10, 5]))
    assert out['hit'] and not out['crit']
    assert out['damage'] == 5 and d.hp == 13
    print('  ok: d20+加值命中，伤害落到 HP')


def test_miss():
    a = Combatant('player', 30, 14, -100, '长剑')
    d = Combatant('orc', 18, 13, 4, '战斧')
    out = resolve_attack(a, d, _Seq([10]))
    assert not out['hit'] and d.hp == 18
    print('  ok: 未命中不扣血')


def test_crit_double_dice():
    a = Combatant('player', 30, 14, 0, '匕首')
    d = Combatant('orc', 18, 30, 4, '战斧')     # AC 很高，只有自然 20 命中
    out = resolve_attack(a, d, _Seq([20, 2, 3]))  # d20=20，暴击 2d4=2+3
    assert out['crit'] and out['damage'] == 5 and d.hp == 13
    print('  ok: 自然 20 暴击双骰')


def test_hp_clamp():
    d = Combatant('orc', 5, 10, 1)
    d.take_damage(99)
    assert d.hp == 0 and not d.alive
    print('  ok: HP 钳制到 0')


def test_roll_dice():
    assert roll_dice(3, 6, _Seq([1, 2, 3])) == 6
    assert roll_dice(0, 6, _Seq([])) == 0
    print('  ok: NdS 伤害骰')


def test_affix_bonus():
    a = Combatant('player', 30, 14, 10, '长剑')
    a.equip({'attack': 2, 'damage': 3})
    assert a.attack_bonus == 12 and a.damage_bonus == 3
    d = Combatant('orc', 18, 13, 4, '战斧')
    out = resolve_attack(a, d, _Seq([10, 5]))   # 命中，5+3=8
    assert out['hit'] and out['damage'] == 8 and d.hp == 10
    print('  ok: 词缀加成进入攻击/伤害')


def test_nested_affix_bonus():
    a = Combatant('player', 30, 14, 5, '长剑')
    a.equip({'swift': {'attack': 1}, 'heavy': {'damage': 2}})
    assert a.attack_bonus == 6 and a.damage_bonus == 2
    print('  ok: loot_core 嵌套词缀正确入账')


def test_skill_points():
    a = Combatant('player', 30, 14, 5, '长剑')
    a.gain_skill_point(2)
    assert a.spend_skill('power') and a.attack_bonus == 6
    assert a.spend_skill('precision') and a.damage_bonus == 1
    assert not a.spend_skill('power') and a.skill_points == 0
    print('  ok: 技能点花费与加成')


def test_boss_stats():
    b = make_boss()
    assert b.name == 'Orc Warchief' and b.hp == 120 and b.ac == 17
    print('  ok: 精英 Boss 数值')


def test_wave_scaling():
    a = make_monster('orc_legionary', wave=1)
    b = make_monster('orc_legionary', wave=3)
    assert (a.hp, a.ac, a.attack_bonus) == (18, 13, 4)
    assert (b.hp, b.ac, b.attack_bonus) == (26, 15, 6)
    print('  ok: 波次数值缩放')


def test_monster_factory():
    m = make_monster('orc_champion')
    assert m.name == 'Orc Warband Champion' and m.hp == 30 and m.ac == 15
    print('  ok: 怪物数值工厂')


def test_loot_deterministic():
    a = LootRoller(seed=7).drop(4)
    b = LootRoller(seed=7).drop(4)
    assert a == b and len(a) == 4
    for item, n, rarity, affixes in a:
        assert n >= 1 and rarity in ('common', 'rare') and isinstance(affixes, dict)
    print('  ok: 掉落同 seed 同结果（%d 件）' % len(a))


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
    print('[test_trpg_combat] %d/%d passed' % (len(tests) - len(failed), len(tests)))
    if failed:
        for name, exc in failed:
            print('  - %s: %s' % (name, exc))
        print('ALL_TRPG_COMBAT_TESTS_FAILED')
        return 1
    print('ALL_TRPG_COMBAT_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
