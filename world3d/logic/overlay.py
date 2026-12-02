# -*- coding: utf-8 -*-
"""屏幕叠层的纯逻辑：谁在上、什么时候淡入淡出、这一刻该显示什么。

**不 import pyglet**，所以能 headless 断言——这是本模块存在的主要理由。
两个来自现场的教训：

1. **图层顺序不能靠插入序**。``engine/hud.py`` 原先依赖"底条先 add 进 Batch
   就先画"，于是文字压在底条之上。这是副作用不是契约：任何人调整构造顺序，
   字幕就会被底条盖住，而且**不报错**。现在顺序由显式的 ``order`` 决定。
2. **淡入淡出的核心是"时间 → 透明度"的纯函数**。它不该跟 GL 绑在一起，
   否则每次调曲线都得开窗口看。
"""
from __future__ import annotations

from typing import Dict, Iterable, List, Sequence

__all__ = ['Z_BAR', 'Z_TEXT', 'Z_CARD_BG', 'Z_CARD_TEXT',
           'smoothstep', 'Card', 'OverlayTimeline', 'acts_to_cards']

#: 叠层槽位（数值只表达相对顺序；跨模块共用一套，避免各写一个魔数）
Z_BAR = 0          # 底条/背景块
Z_TEXT = 10        # 常驻文字（标题/状态/帮助）
Z_CARD_BG = 20     # 限时卡片的背板
Z_CARD_TEXT = 30   # 限时卡片的文字


def smoothstep(t: float) -> float:
    """0..1 → 0..1 的 S 形过渡（两端导数为 0，肉眼看不出起停）。"""
    if t != t:      # NaN
        return 0.0
    if t <= 0.0:
        return 0.0
    if t >= 1.0:
        return 1.0
    return t * t * (3.0 - 2.0 * t)


class Card:
    """一条限时叠层（字幕 / 图卡）。

    ``start``/``end`` 是**演出时间轴**上的秒数，不是墙钟。``fade_in``/
    ``fade_out`` 为 0 表示硬切。透明度在两端为 0，所以卡片"看得见"的时长
    是 ``(end - start) - (fade_in + fade_out)``（若为正）。
    """

    __slots__ = ('text', 'start', 'end', 'fade_in', 'fade_out', 'order', 'name',
                 'seq')

    def __init__(self, text: str, start: float, end: float, *,
                 fade_in: float = 0.3, fade_out: float = 0.4,
                 order: int = Z_TEXT, name: str = ''):
        start, end = float(start), float(end)
        if end <= start:
            raise ValueError(f'卡片 end({end}) 必须大于 start({start})')
        if fade_in < 0 or fade_out < 0:
            raise ValueError(f'淡入/淡出时长不能为负：fade_in={fade_in} fade_out={fade_out}')
        self.text = str(text)
        self.start = start
        self.end = end
        self.fade_in = float(fade_in)
        self.fade_out = float(fade_out)
        self.order = int(order)
        self.name = name or ''
        self.seq = -1          # 由 OverlayTimeline.add 赋值，用于同 order 稳定排序

    def alpha_at(self, t: float) -> float:
        """``t`` 时刻的透明度（0..1，已过 smoothstep）。"""
        t = float(t)
        if t != t or t < self.start or t > self.end:
            return 0.0
        a = 1.0
        if self.fade_in > 0.0:
            a = min(a, (t - self.start) / self.fade_in)
        if self.fade_out > 0.0:
            a = min(a, (self.end - t) / self.fade_out)
        return smoothstep(a)

    def active_at(self, t: float) -> bool:
        return self.start <= float(t) <= self.end

    @property
    def duration(self) -> float:
        return self.end - self.start

    def __repr__(self) -> str:  # pragma: no cover - 调试用
        return (f'Card({self.text!r}, {self.start:.2f}..{self.end:.2f}, '
                f'order={self.order})')


class OverlayTimeline:
    """一组卡片的集合，按时间查询"此刻该显示哪些、各多少透明度"。

    同一时刻可以有多条（例如"标题 + 副标题"两行），它们靠 ``order`` 决定
    上下关系；``order`` 相同时按加入顺序（先加入的在下面）。
    """

    def __init__(self, cards: Iterable[Card] = ()):
        self._cards: List[Card] = []
        self._seq = 0
        for card in cards:
            self.add(card)

    # ------------------------------------------------------------------ 增删
    def add(self, card: Card) -> Card:
        if not isinstance(card, Card):
            raise TypeError(f'只能加入 Card，收到 {type(card).__name__}')
        card.seq = self._seq
        self._seq += 1
        self._cards.append(card)
        return card

    def clear(self) -> int:
        n = len(self._cards)
        self._cards.clear()
        self._seq = 0
        return n

    def __len__(self) -> int:
        return len(self._cards)

    @property
    def cards(self) -> Sequence[Card]:
        return tuple(self._cards)

    # ------------------------------------------------------------------ 查询
    @property
    def duration(self) -> float:
        """整条时间轴的长度（末卡结束时刻）；空时间轴为 0。"""
        return max((c.end for c in self._cards), default=0.0)

    def active_at(self, t: float) -> List[Card]:
        """``t`` 时刻处于时间区间内的卡片（不按 order 排序）。"""
        return [c for c in self._cards if c.active_at(t)]

    def sorted_active(self, t: float, *, min_alpha: float = 0.0) -> List[Card]:
        """按 ``(order, 加入序)`` 排好序、且透明度大于 ``min_alpha`` 的卡片。

        绘制顺序 = 返回顺序：先返回的在下。
        """
        visible = [c for c in self._cards
                   if c.active_at(t) and c.alpha_at(t) > min_alpha]
        visible.sort(key=lambda c: (c.order, c.seq))
        return visible

    def opacity_map(self, t: float, *, min_alpha: float = 0.0) -> Dict[int, float]:
        """``{卡片加入序: 透明度}``，方便渲染层按 seq 直接取。"""
        return {c.seq: c.alpha_at(t) for c in self._cards
                if c.active_at(t) and c.alpha_at(t) > min_alpha}


def acts_to_cards(acts: Iterable[Sequence], *,
                  fade_in: float = 0.6, hold: float = 3.4,
                  fade_out: float = 1.2) -> List[List[Card]]:
    """幕表 ``[(起始时刻, 标题, [副标题])]`` → 每幕一组卡片。

    返回值**与幕表一一对应**（``result[i]`` 是第 i 幕的 ``[标题卡, 副标题卡?]``），
    因为渲染侧要的正是"第 i 幕这一组"，而不是打平后的一大堆卡片。

    每幕的字幕语义是「淡入 ``fade_in`` → 停留 ``hold`` → 淡出 ``fade_out``」，
    也就是卡片区间 ``[t, t + fade_in + hold + fade_out]``。副标题与标题同区间，
    只靠 ``order`` 决定绘制先后（它们不重叠，所以只影响批次顺序）。
    """
    groups: List[List[Card]] = []
    for i, act in enumerate(acts):
        if len(act) < 2:
            raise ValueError(f'第 {i} 幕至少要 (起始时刻, 标题) 两个元素，收到 {act!r}')
        start = float(act[0])
        end = start + fade_in + hold + fade_out
        title = str(act[1] or '')
        cards = [Card(title, start, end, fade_in=fade_in, fade_out=fade_out,
                      order=Z_TEXT, name=f'act{i}:title')] if title else []
        if len(act) > 2 and act[2]:
            cards.append(Card(str(act[2]), start, end, fade_in=fade_in,
                              fade_out=fade_out, order=Z_TEXT + 1,
                              name=f'act{i}:subtitle'))
        groups.append(cards)
    return groups
