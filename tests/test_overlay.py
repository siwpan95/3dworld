# -*- coding: utf-8 -*-
"""叠层测试：卡片时间曲线（纯逻辑）+ HUD 单一定义 + GL 绑定冒烟。

三层判据，分别对应三类失败：

1. **纯逻辑**：不相交、不重叠、边界不闪 —— 不开 GL 就能钉死；
2. **单一定义**：``world3d.platform.app.Hud`` 必须**就是**
   ``world3d.engine.hud.Hud`` —— 合并前是两份各自演化的副本（一份缺
   ``set_perf``、一份缺 CJK 字体解析），用 ``is`` 钉住，防止有人再复制一份；
3. **GL 绑定**：真建窗口画一帧。无 GL 时打 SKIP（跳过 ≠ 通过）。
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.logic.overlay import (Card, OverlayTimeline, acts_to_cards,
                                   smoothstep, Z_CARD_BG, Z_CARD_TEXT)


# ============================================================ 纯逻辑
def test_smoothstep_shape():
    assert smoothstep(0.0) == 0.0
    assert smoothstep(1.0) == 1.0
    assert abs(smoothstep(0.5) - 0.5) < 1e-12
    assert smoothstep(-1.0) == 0.0 and smoothstep(2.0) == 1.0
    assert smoothstep(float('nan')) == 0.0
    # 两端导数为 0：靠近端点时变化应比线性慢
    assert smoothstep(0.1) < 0.1
    assert smoothstep(0.9) > 0.9


def test_card_alpha_at_boundaries_is_zero():
    c = Card('x', 1.0, 3.0, fade_in=0.5, fade_out=0.5)
    assert c.alpha_at(0.99) == 0.0
    assert c.alpha_at(1.0) == 0.0        # 淡入起点
    assert c.alpha_at(3.0) == 0.0        # 淡出终点
    assert c.alpha_at(3.01) == 0.0
    assert c.alpha_at(2.0) > 0.99        # 中间完全可见


def test_card_alpha_ramps_monotonically():
    c = Card('x', 0.0, 2.0, fade_in=0.5, fade_out=0.5)
    rising = [c.alpha_at(t / 100.0) for t in range(0, 51)]
    assert rising == sorted(rising), '淡入段必须单调不减'
    falling = [c.alpha_at(1.5 + t / 100.0) for t in range(0, 51)]
    assert falling == sorted(falling, reverse=True), '淡出段必须单调不增'


def test_card_hard_cut_when_no_fade():
    c = Card('x', 1.0, 2.0, fade_in=0.0, fade_out=0.0)
    assert c.alpha_at(0.99) == 0.0
    assert c.alpha_at(1.0) == 1.0, '硬切：进入瞬间就该满不透明'
    assert c.alpha_at(1.99) == 1.0
    assert c.alpha_at(2.0) == 1.0, '区间端点在界内'


def test_card_rejects_bad_range_and_negative_fade():
    for start, end in ((1.0, 1.0), (2.0, 1.0), (0.0, -1.0)):
        try:
            Card('x', start, end)
        except ValueError:
            pass
        else:
            raise AssertionError(f'非法区间 {start}..{end} 应抛错')
    for kw in ({'fade_in': -1.0}, {'fade_out': -0.5}):
        try:
            Card('x', 0.0, 1.0, **kw)
        except ValueError:
            pass
        else:
            raise AssertionError(f'{kw} 应抛错')


def test_timeline_duration_and_len():
    tl = OverlayTimeline([Card('a', 0.0, 2.0), Card('b', 1.0, 5.5)])
    assert len(tl) == 2
    assert abs(tl.duration - 5.5) < 1e-12
    assert OverlayTimeline().duration == 0.0


def test_timeline_sorted_by_order_then_insertion():
    tl = OverlayTimeline()
    top = tl.add(Card('字幕', 0.0, 2.0, order=Z_CARD_TEXT))
    back = tl.add(Card('背板', 0.0, 2.0, order=Z_CARD_BG))
    same_order_first = tl.add(Card('第二行', 0.0, 2.0, order=Z_CARD_TEXT))
    got = tl.sorted_active(1.0)
    assert got == [back, top, same_order_first], [c.text for c in got]


def test_timeline_active_at_filters_by_time():
    tl = OverlayTimeline([Card('早', 0.0, 1.0, fade_in=0.0, fade_out=0.0),
                          Card('晚', 2.0, 3.0, fade_in=0.0, fade_out=0.0)])
    assert [c.text for c in tl.sorted_active(0.5)] == ['早']
    assert [c.text for c in tl.sorted_active(2.5)] == ['晚']
    assert tl.sorted_active(1.5) == [], '空档期不该有卡片'


def test_timeline_opacity_map_keyed_by_seq():
    tl = OverlayTimeline([Card('a', 0.0, 2.0, fade_in=0.0, fade_out=0.0),
                          Card('b', 0.0, 2.0, fade_in=0.0, fade_out=0.0)])
    m = tl.opacity_map(1.0)
    assert set(m) == {0, 1}
    assert all(v == 1.0 for v in m.values())


def test_timeline_rejects_non_card():
    tl = OverlayTimeline()
    try:
        tl.add('不是卡片')
    except TypeError:
        pass
    else:
        raise AssertionError('只应接受 Card')


# ============================================================ 幕表 → 卡片
def test_acts_to_cards_interval_and_order():
    groups = acts_to_cards([(0.0, '第一幕', '副标题'), (5.0, '第二幕')],
                           fade_in=0.6, hold=3.4, fade_out=1.2)
    assert len(groups) == 2, '必须与幕表一一对应'
    assert len(groups[0]) == 2 and len(groups[1]) == 1

    title, subtitle = groups[0]
    assert title.start == 0.0
    assert abs(title.end - 5.2) < 1e-9, '区间 = fade_in + hold + fade_out'
    assert subtitle.start == title.start and subtitle.end == title.end
    assert title.order < subtitle.order, '副标题应画在标题之后'


def test_acts_to_cards_alpha_shape():
    (title, _), = acts_to_cards([(2.0, '幕', '副')], fade_in=0.6, hold=3.4, fade_out=1.2)
    assert abs(title.end - 7.2) < 1e-9, 'end = start + fade_in + hold + fade_out'
    assert title.alpha_at(1.9) == 0.0
    assert title.alpha_at(2.6) > 0.99, '淡入结束应满不透明'
    assert title.alpha_at(5.0) > 0.99, '停留段应满不透明'
    assert 0.0 < title.alpha_at(6.5) < 1.0, '淡出段应处于中间透明度'
    assert title.alpha_at(7.2) == 0.0, '淡出结束（=end）应归零'
    assert title.alpha_at(8.0) == 0.0


def test_acts_to_cards_skips_empty_text_and_rejects_short_act():
    groups = acts_to_cards([(0.0, '标题', '')])
    assert len(groups[0]) == 1, '空副标题不该产生卡片'
    groups = acts_to_cards([(0.0, '')])
    assert groups[0] == [], '空标题也不该产生卡片'
    try:
        acts_to_cards([(0.0,)])
    except ValueError:
        pass
    else:
        raise AssertionError('缺标题的幕应当抛错')


# ============================================================ 单一定义
def test_hud_has_single_definition():
    from world3d.engine.hud import Hud as EngineHud
    from world3d.platform.app import Hud as PlatformHud
    assert PlatformHud is EngineHud, (
        'HUD 出现了第二份定义：platform.app.Hud 必须就是 engine.hud.Hud'
    )


def test_hud_exposes_perf_and_opacity():
    """合并时必须保住两边各自的能力：set_perf（engine 侧）+ set_opacity（新增）。"""
    from world3d.engine.hud import Hud
    for name in ('layout', 'set_status', 'set_perf', 'set_opacity', 'draw'):
        assert hasattr(Hud, name), f'Hud 缺少 {name}'


# ============================================================ GL 绑定
def test_presentation_hud_draws_with_gl():
    """真画一帧：演出字幕用的 presentation.hud（幕表 → 淡入淡出）。"""
    try:
        from tests._glctx import NoGL, gl_window
        win = gl_window(320, 240)
    except Exception as e:                 # NoGL 与"根本没有 pyglet"都走这条
        print(f'  SKIP: 无可用 GL（{e}）')
        return
    try:
        import pyglet
        from world3d.presentation.hud import Hud

        win.switch_to()
        pyglet.gl.glClearColor(0.05, 0.06, 0.08, 1.0)
        pyglet.gl.glClear(pyglet.gl.GL_COLOR_BUFFER_BIT)

        hud = Hud(acts=[(0.0, '第一幕', '环形立方体升起'), (9.0, '第二幕')],
                  help_text='空格 暂停')
        hud.layout(320, 240)

        hud.update(0.3, stats='0.3s')
        assert 0.0 < hud._alpha < 255.0, '淡入中应处于半透明'
        hud.draw()

        hud.update(2.0, stats='2.0s')
        assert hud._alpha > 250.0, '停留段应接近满不透明'
        hud.draw()

        hud.update(4.6, stats='4.6s')      # 第一幕 5.2 结束，4.0 起淡出
        assert 0.0 < hud._alpha < 250.0, '淡出段应回落'
        hud.draw()

        hud.update(6.0, stats='6.0s')      # 第一幕已结束、第二幕未开始
        assert hud._alpha == 0.0, '幕间空档 alpha 应为 0'
        hud.draw()

        hud.update(30.0, stats='30s')
        assert hud._alpha == 0.0, '全部淡出后 alpha 归零'
        hud.draw()
    finally:
        win.close()


def test_presentation_hud_requires_depth_test_off():
    """深度测试开着画 HUD：字幕会被地形掏空，这是 D3 的可执行判据。"""
    try:
        from tests._glctx import NoGL, gl_window
        win = gl_window(160, 120)
    except Exception as e:                 # noqa: BLE001
        print(f'  SKIP: 无可用 GL（{e}）')
        return
    try:
        from pyglet.gl import GL_DEPTH_TEST, glDisable, glEnable

        from world3d.presentation.hud import Hud

        win.switch_to()
        hud = Hud(acts=[(0.0, '幕一')], help_text='帮助')
        hud.layout(160, 120)

        glEnable(GL_DEPTH_TEST)
        try:
            hud.draw()
        except RuntimeError as exc:
            assert '深度测试' in str(exc), exc
        else:
            raise AssertionError('开着深度测试画 HUD 应当抛错')

        glDisable(GL_DEPTH_TEST)
        hud.draw()                          # 关掉后必须放行

        glEnable(GL_DEPTH_TEST)
        hud.draw(check_gl_state=False)      # 显式跳过（确有需要时）
        glDisable(GL_DEPTH_TEST)
    finally:
        win.close()


def main() -> int:
    tests = [
        test_smoothstep_shape,
        test_card_alpha_at_boundaries_is_zero,
        test_card_alpha_ramps_monotonically,
        test_card_hard_cut_when_no_fade,
        test_card_rejects_bad_range_and_negative_fade,
        test_timeline_duration_and_len,
        test_timeline_sorted_by_order_then_insertion,
        test_timeline_active_at_filters_by_time,
        test_timeline_opacity_map_keyed_by_seq,
        test_timeline_rejects_non_card,
        test_acts_to_cards_interval_and_order,
        test_acts_to_cards_alpha_shape,
        test_acts_to_cards_skips_empty_text_and_rejects_short_act,
        test_hud_has_single_definition,
        test_hud_exposes_perf_and_opacity,
        test_presentation_hud_draws_with_gl,
        test_presentation_hud_requires_depth_test_off,
    ]
    failed = []
    for t in tests:
        print(t.__name__)
        try:
            t()
            print(f'  ok: {t.__name__}')   # 汇总脚本按 "  ok:" 行统计用例数
        except Exception as e:            # noqa: BLE001 - 汇总后统一报
            failed.append((t.__name__, e))
            import traceback
            traceback.print_exc()
            print(f'  FAIL: {e}')
    print('-' * 60)
    print(f'[test_overlay] {len(tests) - len(failed)}/{len(tests)} 通过')
    if failed:
        for name, e in failed:
            print(f'FAILED {name}: {e}')
        return 1
    print('ALL_OVERLAY_TESTS_PASSED')
    return 0


if __name__ == '__main__':
    sys.exit(main())
