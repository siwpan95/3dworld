# -*- coding: utf-8 -*-
"""TRPG 战斗适配器 —— 复用 an-engine 的骰子/武器伤害口径，接 3dworld 实时战斗。

来源与许可
----------
- 骰子函数（``roll_d20`` / ``roll_dice`` / ``roll_weapon_damage``）从
  ``D:/projects/repos/an-engine/allin_engine/trpg/dice.py`` 移植；
  an-engine 代码 MIT（Copyright (c) 2026 全哥），本文件保留同一许可精神。
- ``WEAPON_DICE`` 的武器骰来自 SRD 5.1（CC-BY-4.0）；本文件只取常用子集。
- 没有复制 an-engine 的 Service/Character 体系；只取纯函数，避免把 3dworld
  绑到另一个引擎的 Context 上。

不做什么
--------
- 不做完整角色卡/技能树/法术位；这里是“实时战斗最小闭环”：
  d20 + 攻击加值 vs AC，命中后掷武器伤害，暴击双骰。
- 掉落走本仓 ``core/loot_core.LootService``，不重写权重表/保底/词缀。
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field

from world3d.core._cordis import Context
from world3d.core.loot_core import LootService

__all__ = [
    'WEAPON_DICE', 'roll_d20', 'roll_dice', 'roll_weapon_damage',
    'Combatant', 'resolve_attack', 'MONSTER_STATS', 'make_monster',
    'make_boss', 'LootRoller',
]

#: 常用武器伤害骰（SRD 5.1 / an-engine `data.py` 子集）
WEAPON_DICE = {
    '匕首': (1, 4), '短剑': (1, 6), '长剑': (1, 8), '战斧': (1, 8),
    '短弓': (1, 6), '长弓': (1, 8), '战锤': (1, 8), '徒手': (1, 3),
}


def roll_d20(rng=random):
    return rng.randint(1, 20)


def roll_dice(count, size, rng=random):
    count = max(0, int(count))
    size = max(1, int(size))
    return sum(rng.randint(1, size) for _ in range(count))


def roll_weapon_damage(weapon_name, rng=random):
    num, die = WEAPON_DICE.get(weapon_name, (1, 4))
    rolls = [rng.randint(1, die) for _ in range(num)]
    return rolls, f'{num}d{die}'


@dataclass
class Combatant:
    name: str
    hp: int
    ac: int
    attack_bonus: int
    weapon: str = '长剑'
    damage_bonus: int = 0
    skill_points: int = 0
    attacks_per_turn: int = 1
    max_hp: int = field(init=False)

    def __post_init__(self):
        self.max_hp = int(self.hp)

    @property
    def alive(self):
        return self.hp > 0

    def take_damage(self, amount):
        self.hp = max(0, int(self.hp) - max(0, int(amount)))
        return self.hp

    def gain_skill_point(self, n=1):
        self.skill_points += max(0, int(n))
        return self.skill_points

    def spend_skill(self, kind='power'):
        """最小技能点：power=+1 攻击，precision=+1 伤害。"""
        if self.skill_points <= 0:
            return False
        if kind == 'power':
            self.attack_bonus += 1
        elif kind == 'precision':
            self.damage_bonus += 1
        else:
            return False
        self.skill_points -= 1
        return True

    def equip(self, affixes):
        """把 loot_core 词缀写进战斗数值（demo 口径：永久叠加）。

        loot_core 的 ``drop_from`` 返回 ``{词缀名: {效果: 值}}``；也兼容
        测试/调用方直接传平铺 ``{'attack': 1}``。
        """
        for _name, fx in affixes.items():
            if isinstance(fx, dict):
                self.attack_bonus += int(fx.get('attack', 0))
                self.damage_bonus += int(fx.get('damage', 0))
            elif _name == 'attack':
                self.attack_bonus += int(fx)
            elif _name == 'damage':
                self.damage_bonus += int(fx)
        return self


def resolve_attack(attacker, defender, rng=random):
    """d20 + 攻击加值 vs AC；命中掷武器伤害，自然 20 双骰。"""
    roll = roll_d20(rng)
    crit = roll == 20
    total = roll + int(attacker.attack_bonus)
    hit = crit or (roll != 1 and total >= int(defender.ac))
    out = {'roll': roll, 'total': total, 'hit': False, 'crit': False,
           'damage': 0, 'hp': defender.hp, 'target': defender.name}
    if not hit:
        return out
    num, die = WEAPON_DICE.get(attacker.weapon, (1, 4))
    dmg = roll_dice(num * (2 if crit else 1), die, rng)
    dmg = max(0, dmg + int(getattr(attacker, 'damage_bonus', 0)))
    defender.take_damage(dmg)
    out.update(hit=True, crit=crit, damage=dmg, hp=defender.hp)
    return out


#: 6 只 Gobkit 怪的最小战斗数值（演示用；不是 SRD 怪物数据）
MONSTER_STATS = {
    'minion_a01': ('Minion A-1', 8, 10, 2, '匕首'),
    'orc_legionary': ('Orc Legionary', 26, 14, 5, '长剑'),
    'orc_archer': ('Orc Legion Archer', 22, 13, 5, '短弓'),
    'orc_shaman': ('Orc War Shaman', 20, 12, 4, '短剑'),
    'orc_champion': ('Orc Warband Champion', 30, 15, 5, '战斧'),
    'tomb_mummy': ('Tomb Mummy', 20, 12, 3, '战锤'),
    'werewolf_captain': ('Werewolf Captain', 22, 13, 4, '匕首'),
    'night_witch': ('Night Witch', 16, 12, 3, '短剑'),
}


def make_boss(hp=160, ac=17, attack=9, attacks=1):
    """第 3 波精英 Boss（演示数值，不是 SRD 怪物）。"""
    c = Combatant('Orc Warchief', hp, ac, attack, '战斧')
    c.attacks_per_turn = max(1, int(attacks))
    return c


def make_monster(mid, wave=1):
    """按波次缩放数值：每波 +4 HP / +1 AC / +1 攻击。"""
    name, hp, ac, atk, weapon = MONSTER_STATS[mid]
    extra = max(0, int(wave) - 1)
    return Combatant(name=name, hp=hp + 4 * extra, ac=ac + extra,
                     attack_bonus=atk + extra, weapon=weapon)


class LootRoller:
    """用 ``LootService`` 抽装备；表/词缀是内容数据，抽取逻辑不重写。"""

    def __init__(self, seed=20261125):
        self.svc = LootService(Context(), {'seed': seed, 'pity_every': 5})
        self.svc.table('monster_loot', [
            ('rusty_sword', 50, 1, 1, 'common'),
            ('iron_axe', 25, 1, 1, 'common'),
            ('shadow_dagger', 15, 1, 1, 'rare'),
            ('warden_hammer', 10, 1, 1, 'rare'),
        ])
        self.svc.affix_table('monster_loot', [
            ('sharp', 1.0, {'damage': 1}),
            ('heavy', 1.0, {'damage': 2}),
            ('swift', 1.0, {'attack': 1}),
        ])

    def drop(self, count=1):
        return self.svc.drop_from('monster_loot', 'monster_loot', count=count)
