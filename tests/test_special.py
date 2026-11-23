# -*- coding: utf-8 -*-
"""专用渲染节点测试 —— `engine/special.py` 的注册与分发契约。

运行::

    python -m tests.test_special

为什么钉这些
-----------
`special` 是"scene JSON 驱动专用 shader"的插槽，它的失败模式全是**静默**的：
注册没发生、kind 打错字、prepare 没被调用 —— 都不会报错，只会"画不出来"。
所以这里把三条契约钉死：

1. 未注册的 kind 必须让 `draw_special` / `prepare_special` 返回 **False**，
   调用方才有机会警告（Renderer 已据此打 RuntimeWarning）；
2. `ensure_kind` 必须能按"kind 名 = 模块名"的约定惰性 import；
3. `Special` 只存声明（name/kind/params/translation），GL 对象在 `impl` 里，
   构造时不碰 GL（否则纯 JSON 解析就没法在无窗口环境测试）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from world3d.engine.special import (Special, draw_special, ensure_kind,      # noqa: E402
                                    known_kinds, prepare_special, register,
                                    register_prepare)

_PASS = []


def check(name, fn):
    fn()
    _PASS.append(name)
    print(f'  ok: {name}')


def test_construct():
    """构造不碰 GL：params 复制、translation 转 tuple、impl 初始为 None。"""
    sp = Special('lake', 'water', {'size': 80}, (1.0, 2.0, 3.0))
    assert sp.name == 'lake' and sp.kind == 'water'
    assert sp.params == {'size': 80}
    assert sp.translation == (1.0, 2.0, 3.0)
    assert sp.impl is None, '构造时不应创建 GL 对象'
    params = {'a': 1}
    sp2 = Special('x', 'k', params)
    params['a'] = 99
    assert sp2.params['a'] == 1, 'params 必须是副本（外部改动不影响节点）'


def test_unknown_kind_returns_false():
    """未注册 kind：draw/prepare 都返回 False（调用方据此警告，而不是静默）。"""
    sp = Special('ghost', 'no_such_kind_xyz', {})
    assert prepare_special(sp) is False, '未知 kind 的 prepare 必须返回 False'
    assert draw_special(sp, None, 0.0) is False, '未知 kind 的 draw 必须返回 False'


def test_register_and_draw():
    """注册后：prepare 建 impl、draw 被调用且返回 True。"""
    calls = []

    @register_prepare('__test_kind__')
    def _prep(sp):
        sp.impl = {'made': True}

    @register('__test_kind__')
    def _draw(sp, camera, time, env):
        calls.append((sp.name, round(time, 2), env))

    sp = Special('t', '__test_kind__', {})
    assert prepare_special(sp) is True
    assert sp.impl == {'made': True}
    assert draw_special(sp, None, 3.5, env='E') is True
    assert calls == [('t', 3.5, 'E')], f'绘制参数不对: {calls}'


def test_ensure_kind_lazy_import():
    """约定 kind 名 = 模块名：ensure_kind('water') 应 import engine/water.py。"""
    assert ensure_kind('water') is True, 'water 未被惰性加载'
    assert 'water' in known_kinds(), f'注册表里没有 water: {known_kinds()}'


def test_renderer_warns_on_missing():
    """Renderer 的警告分支：prepare 返回 False 时必须能拿到 kind 名。"""
    sp = Special('bad', 'definitely_missing_kind', {})
    ok = prepare_special(sp)
    assert ok is False and sp.kind == 'definitely_missing_kind'


def main():
    print('test_special')
    check('构造不碰 GL、params 是副本', test_construct)
    check('未知 kind 返回 False', test_unknown_kind_returns_false)
    check('注册后 prepare/draw 生效', test_register_and_draw)
    check('kind 名 = 模块名的惰性加载', test_ensure_kind_lazy_import)
    check('缺失 kind 可被外层警告', test_renderer_warns_on_missing)
    print(f'ALL_SPECIAL_TESTS_PASSED ({len(_PASS)} 项)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
