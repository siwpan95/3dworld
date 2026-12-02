# -*- coding: utf-8 -*-
"""屏幕空间 HUD：标题 / 帮助 / 状态行 / 性能面板。

本模块是**唯一实现**。``world3d/platform/app.py`` 曾内联过一份几乎相同、
但缺 ``set_perf`` 与 CJK 字体解析的副本，两份各自演化（2026-12-02 合并回一
份，platform 侧改为导入本模块）。原副本注释里记的两个坑一并保留：

- **纯文字会被亮背景吃掉**：水面、雪地这类 demo，顶部帮助行糊在背景里
  看不清。所以顶部/底部各铺一条半透明暗底。
- **窄窗口下标题与状态行撞车**：窗口小于约 1000px 时两行会叠成一团。
  撞车时让标题让位（窗口标题栏里还有一份，信息不丢）。

第三个坑是**顺序**：原先靠"底条先入 Batch 就先画"保证文字压在底条上——
这是插入序副作用，不是契约。任何人调整构造顺序，文字就会被底条盖住且
不报错。现在用显式 ``Group(order=...)`` 固定层次；槽位常量取自
``world3d.logic.overlay``，与字幕叠层共用一套编号。
"""
from pyglet import graphics, shapes, text

from world3d.engine.fonts import resolve_cjk_font
from world3d.logic.overlay import Z_BAR, Z_TEXT

__all__ = ['Hud']

COL_TITLE = (245, 247, 250, 255)
COL_STATUS = (200, 210, 225, 255)
COL_HELP = (168, 176, 190, 255)
COL_PERF = (150, 220, 255, 255)


class Hud:
    """HUD 图层。``layout`` 在 resize 时调，``draw()`` 在每帧末尾调。"""

    BAR_H = 30
    BAR_COLOR = (8, 10, 14)
    BAR_OPACITY = 96
    LINE_H = 16

    def __init__(self, title='', help_text='', batch=None):
        self.batch = batch if batch is not None else graphics.Batch()
        self._g_bar = graphics.Group(order=Z_BAR)
        self._g_text = graphics.Group(order=Z_TEXT)
        self._g_perf = graphics.Group(order=Z_TEXT + 1)

        font_kw = {}
        cjk = resolve_cjk_font()          # 跨平台 CJK 兜底；见 engine/fonts.py
        if cjk:
            font_kw['font_name'] = cjk

        self.bar_top = shapes.Rectangle(0, 0, 10, self.BAR_H, color=self.BAR_COLOR,
                                        batch=self.batch, group=self._g_bar)
        self.bar_top.opacity = self.BAR_OPACITY
        self.bar_bottom = shapes.Rectangle(0, 0, 10, self.BAR_H, color=self.BAR_COLOR,
                                           batch=self.batch, group=self._g_bar)
        self.bar_bottom.opacity = self.BAR_OPACITY

        self.title = text.Label(title, font_size=15, weight='bold', **font_kw,
                                x=14, y=0, anchor_x='left', anchor_y='center',
                                color=COL_TITLE, batch=self.batch, group=self._g_text)
        self.status = text.Label('', font_size=12, **font_kw,
                                 x=0, y=0, anchor_x='right', anchor_y='center',
                                 color=COL_STATUS, batch=self.batch, group=self._g_text)
        self.help = text.Label(help_text, font_size=12, **font_kw,
                               x=14, y=0, anchor_x='left', anchor_y='center',
                               color=COL_HELP, batch=self.batch, group=self._g_text)

        self.perf_labels = []
        self.visible = True
        self._width = 9999
        self._height = 0
        self._perf_texts = []
        self._opacity = 255

    # ------------------------------------------------------------------ 布局
    def layout(self, width, height):
        """窗口尺寸变化时重排。"""
        self._width = width
        self._height = height
        self.bar_top.position = (0, height - self.BAR_H)
        self.bar_top.width, self.bar_top.height = width, self.BAR_H
        self.bar_bottom.position = (0, 0)
        self.bar_bottom.width, self.bar_bottom.height = width, self.BAR_H
        self.title.position = (14, height - 22, 0)
        self.status.position = (width - 14, height - 22, 0)
        self.help.position = (14, 16, 0)
        self._layout_perf(width, height)

    def _layout_perf(self, width, height):
        for lbl in self.perf_labels:
            lbl.delete()
        self.perf_labels = []
        # 性能面板放右上角，向下堆叠（顶部条之下）
        for i, _ in enumerate(self._perf_texts):
            lbl = text.Label('', font_size=11, x=width - 14,
                             y=height - 46 - i * self.LINE_H,
                             anchor_x='right', anchor_y='center',
                             color=COL_PERF, batch=self.batch, group=self._g_perf)
            self.perf_labels.append(lbl)

    # ------------------------------------------------------------------ 内容
    def set_status(self, text_):
        self.status.text = text_
        # 窄窗口下标题会和状态行撞在一起（实测 --size 1000x700 就糊成一团）
        self.title.visible = (self.title.content_width + self.status.content_width
                              <= self._width - 40)

    def set_perf(self, lines):
        """更新性能面板行（行数变化时重排一次）。"""
        if list(lines) != self._perf_texts:
            self._perf_texts = list(lines)
            self._layout_perf(self._width, self._height)
        for i, line in enumerate(self._perf_texts):
            if i < len(self.perf_labels):
                self.perf_labels[i].text = line

    def set_opacity(self, opacity):
        """整体透明度 0..255（演出里做「HUD 淡出」用）。底条按自身基准等比缩放。"""
        value = max(0, min(255, int(opacity)))
        if value == self._opacity:
            return
        self._opacity = value
        bar_alpha = int(self.BAR_OPACITY * value / 255)
        self.bar_top.opacity = bar_alpha
        self.bar_bottom.opacity = bar_alpha
        for widget in (self.title, self.status, self.help, *self.perf_labels):
            widget.opacity = value

    # ------------------------------------------------------------------ 绘制
    def draw(self):
        if self.visible:
            self.batch.draw()
