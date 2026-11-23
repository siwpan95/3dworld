# -*- coding: utf-8 -*-
"""点光源测试 —— `Scene.point_lights` 与 `Renderer.set_point_lights` 的契约。

运行::

    python -m tests.test_lights

为什么钉这些
-----------
0.9.2 之前，引擎**有** 4 盏点光的 shader 通道（`uPointPos0..3`），但
`scene JSON` **无法声明** —— 用 scene JSON 的项目（worldwright、film）一律用不上。
这条链路的失败模式全是静默的：属性不存在、被截断、半径没传。

三条契约：
1. 新建 `Scene` 必须有 `point_lights`（空列表）；
2. `set_point_lights` 最多保留 `MAX_POINT_LIGHTS` 盏；
3. 三元组 `(pos, col, radius)` 与二元组 `(pos, col)` 都要能吃（向后兼容）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.engine.scene import Scene                       # noqa: E402

_PASS = []


def check(name, fn):
    fn()
    _PASS.append(name)
    print(f'  ok: {name}')


def test_scene_has_point_lights():
    s = Scene()
    assert hasattr(s, 'point_lights'), 'Scene 缺少 point_lights 属性'
    assert s.point_lights == [], '新建场景的点光源应为空'


def test_append_keeps_value():
    s = Scene()
    s.point_lights.append(((1.0, 2.0, 3.0), (1.0, 0.5, 0.2), 12.0))
    assert len(s.point_lights) == 1
    pos, col, rad = s.point_lights[0]
    assert pos == (1.0, 2.0, 3.0) and rad == 12.0


def test_renderer_truncates():
    """Renderer 只保留前 MAX_POINT_LIGHTS 盏（shader 里是具名 uniform）。"""
    from world3d.engine.renderer import Renderer
    r = Renderer.__new__(Renderer)          # 不建 GL 上下文，只测纯逻辑
    r.point_lights = []
    lights = [((float(i), 0, 0), (1, 1, 1), 10.0) for i in range(9)]
    r.set_point_lights(lights)
    assert len(r.point_lights) == Renderer.MAX_POINT_LIGHTS, \
        f'应截断到 {Renderer.MAX_POINT_LIGHTS}，实际 {len(r.point_lights)}'


def test_two_and_three_tuple():
    """二元组（无半径）与三元组（带半径）都要能吃。"""
    from world3d.engine.renderer import Renderer
    r = Renderer.__new__(Renderer)
    r.point_lights = []
    r.set_point_lights([((0, 1, 0), (1, 1, 1)), ((1, 1, 1), (1, 0, 0), 8.0)])
    assert len(r.point_lights) == 2
    assert len(r.point_lights[0]) == 2, '二元组应原样保留'
    assert len(r.point_lights[1]) == 3, '三元组应原样保留'


def test_default_radius_exists():
    from world3d.engine.renderer import Renderer
    assert hasattr(Renderer, 'DEFAULT_POINT_RADIUS')
    assert Renderer.DEFAULT_POINT_RADIUS > 0


def main():
    print('test_lights')
    check('Scene 有 point_lights 且为空', test_scene_has_point_lights)
    check('append 保留三元组', test_append_keeps_value)
    check('Renderer 截断到 4 盏', test_renderer_truncates)
    check('二元组与三元组都吃', test_two_and_three_tuple)
    check('默认半径存在', test_default_radius_exists)
    print(f'ALL_LIGHTS_TESTS_PASSED ({len(_PASS)} 项)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
