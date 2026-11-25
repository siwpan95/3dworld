# -*- coding: utf-8 -*-
"""怪物 3v3 内战的 headless 模拟器 —— 给平衡调参用的确定性批量跑。

和 demo 的关系
--------------
``experiments/monster_civil_war.py`` 是可视化版；本模块是它的纯逻辑版：
同一套 ``Combatant`` / ``resolve_attack`` / 目标选择 / 攻击 CD / 分离力，
不碰 GL，可在 CI 里固定 seed 跑 100 场，输出胜率、平均 TTK、残血。

口径
----
- A/B 两队各 3 只，位置沿 X 排开；最近活敌为目标；
- 距离 > 2.2 走近（2.4 单位/秒），进入范围每 0.9s 攻击；
- 击杀 +1 技能点并自动加攻击；
- 60s 未分出胜负记 ``draw``（避免死循环）。
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from .trpg_combat import make_boss, make_monster, resolve_attack

__all__ = ['TEAM_A', 'TEAM_B', 'TEAM_BOSS', 'TEAM_ALL', 'HOME', 'Fighter', 'MatchResult',
           'simulate_match', 'batch']

TEAM_A = ('orc_legionary', 'orc_archer', 'orc_shaman')
TEAM_B = ('orc_champion', 'tomb_mummy', 'werewolf_captain')
TEAM_ALL = TEAM_A + TEAM_B
TEAM_BOSS = ('orc_warchief',)
HOME = {
    'orc_legionary': (-7.5, 0.0, 0.0),
    'orc_archer': (-4.5, 0.0, 0.0),
    'orc_shaman': (-1.5, 0.0, 0.0),
    'orc_champion': (1.5, 0.0, 0.0),
    'tomb_mummy': (4.5, 0.0, 0.0),
    'werewolf_captain': (7.5, 0.0, 0.0),
    'orc_warchief': (0.0, 0.0, 1.8),
}
ATTACK_RANGE = 2.2
MOVE_SPEED = 2.4
ATTACK_CD = 0.9
SEPARATION = 1.25


@dataclass
class Fighter:
    mid: str
    team: str
    combat: object
    x: float
    z: float
    cd: float = 0.0
    kills: int = 0

    @property
    def alive(self):
        return self.combat.alive


@dataclass
class MatchResult:
    seed: int
    winner: str                       # 'A' / 'B' / 'draw'
    seconds: float
    a_alive: int
    b_alive: int
    a_hp: int
    b_hp: int
    a_hp0: int
    b_hp0: int
    kill_times: list = field(default_factory=list)
    kills: int = 0


def _spawn(team_a, team_b, gear_a=None, gear_b=None):
    out = []
    for team, ids, gear in (('A', team_a, gear_a), ('B', team_b, gear_b)):
        for mid in ids:
            c = make_boss() if mid == 'orc_warchief' else make_monster(mid)
            if gear and mid in gear:
                c.equip(gear[mid])
            x, _, z = HOME.get(mid, (0.0, 0.0, 0.0))
            out.append(Fighter(mid=mid, team=team, combat=c, x=x, z=z))
    return out


def _nearest(f, fighters):
    enemies = [e for e in fighters if e.team != f.team and e.alive]
    if not enemies:
        return None
    return min(enemies, key=lambda e: (e.x - f.x) ** 2 + (e.z - f.z) ** 2)


def simulate_match(team_a=TEAM_A, team_b=TEAM_B, seed=0,
                   gear_a=None, gear_b=None, max_time=60.0, dt=0.05):
    """跑一场；返回 ``MatchResult``（确定性：同 seed 同结果）。"""
    rng = random.Random(seed)
    fighters = _spawn(team_a, team_b, gear_a, gear_b)
    a0 = sum(f.combat.hp for f in fighters if f.team == 'A')
    b0 = sum(f.combat.hp for f in fighters if f.team == 'B')
    t = 0.0
    kill_times = []
    while t < max_time:
        for f in fighters:
            if not f.alive:
                continue
            target = _nearest(f, fighters)
            if target is None:
                break
            dx, dz = target.x - f.x, target.z - f.z
            dist = math.hypot(dx, dz)
            if dist > ATTACK_RANGE:
                step = min(MOVE_SPEED * dt, dist - ATTACK_RANGE)
                if dist > 1e-9:
                    f.x += dx / dist * step
                    f.z += dz / dist * step
                continue
            f.cd -= dt
            if f.cd > 0.0:
                continue
            f.cd = ATTACK_CD
            for _ in range(max(1, int(getattr(f.combat, 'attacks_per_turn', 1)))):
                target = _nearest(f, fighters)
                if target is None:
                    break
                out = resolve_attack(f.combat, target.combat, rng)
                if out['hit'] and not target.alive:
                    kill_times.append(t)
                    f.kills += 1
                    f.combat.gain_skill_point(1)
                    f.combat.spend_skill('power')
        # 分离力（与可视化版同口径）
        alive = [f for f in fighters if f.alive]
        for i, a in enumerate(alive):
            for b in alive[i + 1:]:
                dx, dz = b.x - a.x, b.z - a.z
                d = math.hypot(dx, dz)
                if 1e-9 < d < SEPARATION:
                    push = (SEPARATION - d) * 0.5
                    ux, uz = dx / d * push, dz / d * push
                    a.x -= ux
                    a.z -= uz
                    b.x += ux
                    b.z += uz
        t += dt
        a_alive = sum(1 for f in fighters if f.team == 'A' and f.alive)
        b_alive = sum(1 for f in fighters if f.team == 'B' and f.alive)
        if a_alive == 0 or b_alive == 0:
            winner = 'A' if b_alive == 0 and a_alive > 0 else (
                'B' if a_alive == 0 and b_alive > 0 else 'draw')
            return MatchResult(
                seed=seed, winner=winner, seconds=t,
                a_alive=a_alive, b_alive=b_alive,
                a_hp=sum(f.combat.hp for f in fighters if f.team == 'A'),
                b_hp=sum(f.combat.hp for f in fighters if f.team == 'B'),
                a_hp0=a0, b_hp0=b0, kill_times=kill_times,
                kills=len(kill_times))
    return MatchResult(
        seed=seed, winner='draw', seconds=max_time,
        a_alive=sum(1 for f in fighters if f.team == 'A' and f.alive),
        b_alive=sum(1 for f in fighters if f.team == 'B' and f.alive),
        a_hp=sum(f.combat.hp for f in fighters if f.team == 'A'),
        b_hp=sum(f.combat.hp for f in fighters if f.team == 'B'),
        a_hp0=a0, b_hp0=b0, kill_times=kill_times,
        kills=len(kill_times))


def batch(matches=100, seed0=20261125, team_a=TEAM_A, team_b=TEAM_B,
          gear_a=None, gear_b=None):
    """固定 seed 连跑 ``matches`` 场，返回聚合统计。"""
    results = [simulate_match(team_a, team_b, seed0 + i, gear_a, gear_b)
               for i in range(int(matches))]
    n = len(results)
    a_wins = sum(r.winner == 'A' for r in results)
    b_wins = sum(r.winner == 'B' for r in results)
    draws = n - a_wins - b_wins
    kill_times = [x for r in results for x in r.kill_times]
    return {
        'matches': n,
        'a_wins': a_wins,
        'b_wins': b_wins,
        'draws': draws,
        'a_win_rate': a_wins / n if n else 0.0,
        'b_win_rate': b_wins / n if n else 0.0,
        'avg_seconds': sum(r.seconds for r in results) / n if n else 0.0,
        'avg_kill_time': (sum(kill_times) / len(kill_times)) if kill_times else 0.0,
        'avg_a_hp': sum(r.a_hp for r in results) / n if n else 0.0,
        'avg_b_hp': sum(r.b_hp for r in results) / n if n else 0.0,
        'avg_a_survivors': sum(r.a_alive for r in results) / n if n else 0.0,
        'avg_b_survivors': sum(r.b_alive for r in results) / n if n else 0.0,
        'avg_kills': sum(r.kills for r in results) / n if n else 0.0,
    }
