# -*- coding: utf-8 -*-
"""专用渲染节点 —— 让 scene JSON 能声明"这块不走 pbr"。

为什么需要它
-----------
`scene_build` 的 builder 只产出 `(顶点, 法线, uv, 颜色)`，然后一律走 `pbr`。
但 demo 的关键效果全在**专用 shader** 里：Gerstner 水、SDF 晶体、体积光。
把它们硬压进 pbr 只能得到"近似物"（水变一块高反射平面、晶体变一堆凸多面体）。

本模块提供一个**插槽**：scene JSON 里写

    {"name": "lake", "render": "water", "params": {"size": 160, "y": -1.5}}

`scene_build` 把它解析成 `Special`（不建 Node、不进剔除队列），`Renderer`
在场景画完、后处理之前调用对应的 draw 函数 —— 正好复用 0.7.7 就有的
`pre_post` 时相。

设计约束
--------
* **惰性创建**：`Special.impl` 在第一次 draw 时才建（需要 GL 上下文）；
* **失败不静默**：未注册的 kind 会让 `draw_special` 返回 False，调用方决定
  是警告还是忽略——不会"以为画了其实没画"；
* **零改动兼容**：没有 `render` 字段的节点行为完全不变。
"""
from __future__ import annotations

import importlib

#: kind -> draw(special, camera, time, env)
_DRAWERS = {}
#: kind -> prepare(special)（只创建 GL 对象，不绘制）
_PREPARERS = {}


def register(kind):
    """把某个 kind 的绘制函数登记进分发表。"""
    def deco(fn):
        _DRAWERS[kind] = fn
        return fn
    return deco


def register_prepare(kind):
    """登记"只创建 GL 对象"的准备函数。

    为什么必须分开：pyglet 的 `vertex_list_indexed` 会建 VAO，而
    **在 FBO 绑定期间建 VAO 会抛 GL_INVALID_OPERATION**（实测：渲染到
    scene_target 时首次创建 WaterPlane，`glBindVertexArray` 直接 0x1282）。
    所以 Renderer 在 `target.bind()` **之前**调 prepare，绘制时才只 draw。
    """
    def deco(fn):
        _PREPARERS[kind] = fn
        return fn
    return deco


def ensure_kind(kind):
    """确保某个 kind 的实现模块已 import（注册发生在模块 import 时）。

    约定：**kind 名 = engine 下的模块名**（water → `engine/water.py`）。
    首版忘了这一步：`prepare_special` 返回 False 但调用方没检查，
    于是"以为准备了、其实注册表是空的"，渲染时才在别处炸。
    """
    if kind in _PREPARERS or kind in _DRAWERS:
        return True
    try:
        importlib.import_module(f'world3d.engine.{kind}')
    except Exception:
        return False
    return kind in _PREPARERS or kind in _DRAWERS


def prepare_special(special):
    """惰性创建（幂等）。返回是否已就绪。"""
    ensure_kind(special.kind)
    fn = _PREPARERS.get(special.kind)
    if fn is None:
        return False
    fn(special)
    return True


class Special:
    """一个"不走 pbr"的场景节点（只有位置与参数，没有 mesh）。

    ``impl`` 由各 kind 的 draw 函数惰性填充（那是真正的 GL 对象）。
    """

    __slots__ = ('name', 'kind', 'params', 'translation', 'impl')

    def __init__(self, name, kind, params=None, translation=(0.0, 0.0, 0.0)):
        self.name = name
        self.kind = kind
        self.params = dict(params or {})
        self.translation = tuple(translation)
        self.impl = None

    def __repr__(self):
        return f'Special({self.name}, kind={self.kind}, params={self.params})'


def draw_special(special, camera, time, env=None):
    """分发一次绘制；返回是否真的画了（未注册的 kind 返回 False）。"""
    ensure_kind(special.kind)
    fn = _DRAWERS.get(special.kind)
    if fn is None:
        return False
    fn(special, camera, time, env)
    return True


def known_kinds():
    return sorted(_DRAWERS)


__all__ = ['Special', 'draw_special', 'known_kinds', 'prepare_special',
           'register', 'register_prepare']
