# -*- coding: utf-8 -*-
"""声明式成片剪辑（film.html）—— 纯数据、零 GL、可 headless 验证。

为什么放在引擎里
----------------
`record_all.py` 已经能把每个 demo 确定性录成 mp4（`dt=1/fps` 固定步进），
但它产出的是一堆彼此独立的片段。本模块补上「成片编排」这一层：

* ``film_from_plan(plan)`` 把 ``(名字, 文件, 时长)`` 列表变成有序剪辑轨道；
* ``Film.to_html()`` 输出 OpenFilm Protocol 0.1 风格的 ``film.html``；
* 人的手工修改只写进 ``overrides.json``（``load_overrides``），重新生成时按
  ``id`` 套回去——agent 重写剪辑，人的改动不丢。

约定借鉴自 OpenFilm 的两条思路（未复制其代码）：剪辑写在 ``film.html``；
人工修改写在 ``overrides``，与生成它的源码分离。帧与音频仍由本引擎产生，
本模块不碰渲染、不碰编码器，也不依赖 pyglet。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from html import escape
from pathlib import Path

_KINDS = ('video', 'img', 'iframe', 'audio')
_SLUG = re.compile(r'[^0-9A-Za-z_-]+')


def slug(text: str) -> str:
    """把名字收敛成稳定的 ASCII id 片段（中文名退化为 clip-NNNN）。"""
    return _SLUG.sub('-', str(text)).strip('-').lower()


@dataclass(frozen=True)
class Clip:
    """一个剪辑：``at`` / ``duration`` 均为秒，同一轨道内不许重叠。"""

    id: str
    src: str
    at: float
    duration: float
    kind: str = 'video'
    style: str = ''

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError('Clip.id 不能为空')
        if self.kind not in _KINDS:
            raise ValueError(f'未知剪辑类型 {self.kind!r}（可用: {_KINDS}）')
        if self.duration <= 0:
            raise ValueError(f'Clip {self.id}: duration 必须为正')
        if self.at < 0:
            raise ValueError(f'Clip {self.id}: at 不能为负')


@dataclass(frozen=True)
class Film:
    """一部片子：若干轨道，每轨是一串不重叠的剪辑。"""

    width: int = 1920
    height: int = 1080
    tracks: tuple[tuple[Clip, ...], ...] = ()
    title: str = 'film'

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError('stage 宽高必须为正')
        seen: set[str] = set()
        for track in self.tracks:
            ordered = sorted(track, key=lambda c: c.at)
            for prev, nxt in zip(ordered, ordered[1:]):
                if prev.at + prev.duration > nxt.at + 1e-9:
                    raise ValueError(f'轨道内剪辑重叠: {prev.id} / {nxt.id}')
            for clip in track:
                if clip.id in seen:
                    raise ValueError(f'重复剪辑 id: {clip.id}')
                seen.add(clip.id)

    @property
    def duration(self) -> float:
        """片长 = 所有剪辑的最晚结束时刻（空片为 0）。"""
        return max((c.at + c.duration for t in self.tracks for c in t), default=0.0)

    def to_html(self, overrides: dict[str, dict] | None = None) -> str:
        """渲染成确定性的 ``film.html``；同输入逐字节一致，无时间戳。"""
        ov = overrides or {}
        unknown = set(ov) - {c.id for t in self.tracks for c in t}
        if unknown:
            raise ValueError(f'overrides 指向不存在的剪辑: {", ".join(sorted(unknown))}')

        lines = [
            '<!-- 由 world3d.presentation.film 生成；人工修改请写 overrides.json，不要直接改本文件。 -->',
            '<!doctype html>',
            '<html>',
            '<head>',
            '<meta charset="utf-8">',
            f'  <meta name="viewport" content="width={self.width}, height={self.height}">',
            f'  <title>{escape(self.title, quote=True)}</title>',
            '  </head>',
            '  <body>',
            f'    <!-- {self.duration:.3f}s；轨道 {len(self.tracks)} 条 -->',
        ]
        for track in self.tracks:
            lines.append('    <section>')
            for c in sorted(track, key=lambda x: x.at):
                at = f'{c.at:.3f}'
                dur = f'{c.duration:.3f}'
                src = f'{escape(c.src, quote=True)}#t=0,{dur}' if c.kind in ('video', 'img') \
                    else escape(c.src, quote=True)
                style = escape(c.style or f'left: 0px; top: 0px; width: {self.width}px; '
                                           f'height: {self.height}px; object-fit: contain', quote=True)
                attrs = (f'      <{c.kind} id="{escape(c.id, quote=True)}" src="{src}" '
                         f'at="{at}" style="{style}"')
                edit = ov.get(c.id, {})
                payload = []
                if 'text' in edit:
                    payload.append({'at': '#text', 'text': edit['text']})
                if edit.get('style'):
                    payload.append({'at': '', 'style': edit['style']})
                if 't' in edit:
                    payload.append({'at': '', 't': edit['t']})
                if payload:
                    raw = json.dumps(payload, ensure_ascii=False, separators=(',', ':'))
                    attrs += f' overrides="{escape(raw, quote=True)}"'
                lines.append(attrs + '>')
            lines.append('    </section>')
        lines += ['  </body>', '</html>', '']
        return '\n'.join(lines)


def film_from_plan(plan, *, stage=(1920, 1080), title='film', kind='video',
                   style='') -> Film:
    """把录制计划变成一条顺序轨道。

    ``plan`` 每项形如 ``{"name": "main_48s", "file": "recordings/main_48s.mp4",
    "duration": 48.0}``；``at`` 由前一项累计得到，因而计划顺序就是成片顺序。
    """
    clips = []
    cursor = 0.0
    for i, item in enumerate(plan):
        name = str(item.get('name', f'clip-{i:04d}'))
        ident = f'clip-{i:04d}-{slug(name)}'.rstrip('-')
        clip = Clip(
            id=ident,
            src=str(item['file']),
            at=cursor,
            duration=float(item['duration']),
            kind=kind,
            style=style,
        )
        clips.append(clip)
        cursor += clip.duration
    return Film(width=int(stage[0]), height=int(stage[1]),
                tracks=(tuple(clips),), title=title)


def load_overrides(path: str | Path) -> dict[str, dict]:
    """读 ``{"version":1,"edits":[{"id":..., ...}, ...]}``，返回 id→edit 映射。"""
    data = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(data, dict) or data.get('version') != 1:
        raise ValueError('overrides 需要 {"version": 1, "edits": [...]}')
    edits = data.get('edits')
    if not isinstance(edits, list):
        raise ValueError('overrides.edits 必须是数组')
    out: dict[str, dict] = {}
    for e in edits:
        if not isinstance(e, dict) or not isinstance(e.get('id'), str) or not e['id']:
            raise ValueError('overrides.edits 每项都必须有非空字符串 id')
        if e['id'] in out:
            raise ValueError(f'overrides 出现重复 id: {e["id"]}')
        out[e['id']] = e
    return out


def write_film(film: Film, path: str | Path, overrides: dict[str, dict] | None = None) -> Path:
    """写 film.html；父目录不存在则创建。返回写入路径。"""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(film.to_html(overrides), encoding='utf-8')
    return p


__all__ = ['Clip', 'Film', 'film_from_plan', 'load_overrides', 'write_film', 'slug']
